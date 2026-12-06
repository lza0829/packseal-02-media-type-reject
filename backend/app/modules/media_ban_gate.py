"""media_ban_gate —— 02-media-type-reject：介质白名单闸。

权威轴（本袋自选，且只选一条）
--------------------------------
拒推决策**只**由「解包阶推进」路径上的本闸做出，即「跟解包阶侧介质闸拒推」。

- ``媒拒证`` 不是第二决策轴：它是本闸在拒推同一事务里写下的回执
  （包号 / 介质码 / 证号 / 闸世代），供事后核证与装核对列示。
- 不存在「独立媒拒簿按包号持证拒推」的旁路，也不做决策双写。
- 因而 ``解包阶.阶态``、``解包阶.介质码``、``媒拒证`` 三者同事务、同成败，
  不会出现阶态与介质码对不上。

不变量（由测试与脚本钉死）
--------------------------
1. 非白名单介质（含错码介质）推进解包必失败；败方错码钉死在 ``错码_*``。
2. 每次拒推同刻落一张可核媒拒证，三元组 (包号, 介质码, 证号) 可核。
3. 无证却阶态前进（齐阶 / 半阶残留）即链异常，``核链`` 必红，再推必失败闭。
4. 邻包媒拒票禁串：核证严格按三元组，包号不同即不命中。
5. 真双线程推进同包对撞：进程内按包锁串行 + 库内部分唯一索引兜底，
   败方拿 ``错码_对撞``，落库只许一个在推阶。

介质码形制（前缀媒阈）
----------------------
``<前缀>-<四位序号>-<一位校验>``，例 ``USB-0001-5``。
- 前缀是第一个 ``-`` 之前的**完整词元**，必须精确命中当前闸世代的前缀白名单；
  故 ``USBX-...`` 不会被 ``USB`` 前缀串误放（防 startswith 渗漏）。
- 校验位 = (序号四位数字之和 + 前缀各字符 ord 之和) mod 10，错一位即 ``错码介质``。
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

from app.db import connect, rows

# ---------------------------------------------------------------------------
# 钉死的败方错码（对外契约，字符串勿改；测试/脚本/前端都按此断言）
# ---------------------------------------------------------------------------
错码_介质错码 = "错码介质"      # 介质码形制或校验位错误
错码_非白名单 = "非白名单介质"  # 码本身合法，但前缀不在当前闸世代白名单
错码_无媒拒证 = "无媒拒证"      # 阶态已前进却没有对应媒拒证
错码_半写 = "媒拒半写"          # 半阶 / 半证残留：拉起即禁假推进
错码_对撞 = "介质推进对撞"      # 同包真并发或重复推进对撞
错码_阶媒不符 = "阶媒不符"      # 齐阶与拒证并存 / 阶上介质码与包册对不上

证号前缀 = "媒拒"
世代前缀 = "媒阈"
半进度 = 50  # 解包阶半程检查点：进度 50 / 态 '解'

_码规 = re.compile(r"^([A-Z]{2,8})-(\d{4})-(\d)$")

# 同包推进串行锁（真双线程对撞的第一道闸）
_包锁表: dict[str, threading.Lock] = {}
_包锁总闸 = threading.Lock()

# 故障注入开关（仅测试 / scripts 使用）：None | "cert_half"
_故障模式: str | None = None


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ---------------------------------------------------------------------------
# 异常
# ---------------------------------------------------------------------------
class 媒拒Error(Exception):
    """介质闸拒推：携带钉死错码与已落库的媒拒证回执。"""

    def __init__(
        self,
        错码: str,
        *,
        包号: str = "",
        介质码: str = "",
        闸世代: str = "",
        证: dict[str, Any] | None = None,
        缘由: str = "",
    ) -> None:
        super().__init__(f"{错码}：{缘由}" if 缘由 else 错码)
        self.错码 = 错码
        self.码 = 错码  # 机器可读别名
        self.包号 = 包号
        self.介质码 = 介质码
        self.闸世代 = 闸世代
        self.证 = 证
        self.缘由 = 缘由


class 半写中断(RuntimeError):
    """故障注入：模拟媒拒证 / 砍半事务落盘前进程中断。"""


# ---------------------------------------------------------------------------
# 序号与包册
# ---------------------------------------------------------------------------
def _next号(con, 前缀: str) -> str:
    """与 service._next 共用 元.序号 计数器（所有前缀统一零填充）。"""
    row = con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()
    n = int(row["值"]) + 1 if row is not None else 1
    con.execute("UPDATE 元 SET 值=? WHERE 键='序号'", (str(n),))
    return f"{前缀}-{n:04d}"


def 读包册(con) -> dict[str, dict]:
    """元.预置包 -> {包号: 包定义}。seed 已把基础包与 media_ban/media_leak 夹具合并。"""
    row = con.execute("SELECT 值 FROM 元 WHERE 键='预置包'").fetchone()
    if not row:
        return {}
    try:
        packs = json.loads(row["值"])
    except (ValueError, TypeError):
        return {}
    return {p["包号"]: p for p in packs if isinstance(p, dict) and "包号" in p}


def 写包册(con, packs: list[dict]) -> None:
    con.execute(
        "INSERT INTO 元(键,值) VALUES('预置包',?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (json.dumps(packs, ensure_ascii=False),),
    )


def 合并包册(con, 新包: list[dict]) -> dict[str, int]:
    """把注入的包定义按包号合并进包册（介质码随包注入，非白名单可注入）。"""
    册 = 读包册(con)
    加入 = 0
    for p in 新包:
        if not isinstance(p, dict) or not p.get("包号"):
            continue
        号 = p["包号"]
        if 号 not in 册:
            加入 += 1
        旧 = 册.get(号, {})
        合并 = {**旧, **p}
        合并.setdefault("版本", p.get("版本", "1.0.0"))
        合并.setdefault("依赖", p.get("依赖", []))
        册[号] = 合并
    写包册(con, list(册.values()))
    return {"包册总数": len(册), "新加入": 加入}


# ---------------------------------------------------------------------------
# 介质码形制 / 前缀媒阈
# ---------------------------------------------------------------------------
def 校验位(前缀: str, 序号: int) -> int:
    体 = f"{int(序号):04d}"
    return (sum(int(c) for c in 体) + sum(ord(c) for c in 前缀)) % 10


def 编介质码(前缀: str, 序号: int) -> str:
    """按形制生成一个校验正确的介质码（测试/脚本造白名单正例与合法违禁码用）。"""
    return f"{前缀.upper()}-{int(序号):04d}-{校验位(前缀.upper(), 序号)}"


def 解析介质码(码: str) -> tuple[str, int, int]:
    """严格解析；形制或校验错抛 媒拒Error(错码_介质错码)。"""
    if not isinstance(码, str):
        raise 媒拒Error(错码_介质错码, 介质码=str(码), 缘由="介质码缺失")
    m = _码规.match(码.strip())
    if not m:
        raise 媒拒Error(错码_介质错码, 介质码=码, 缘由="码形须为 前缀-四位序号-一位校验")
    前缀, 体, 校 = m.group(1), m.group(2), int(m.group(3))
    序号 = int(体)
    if 校验位(前缀, 序号) != 校:
        raise 媒拒Error(错码_介质错码, 介质码=码, 缘由=f"校验位应为 {校验位(前缀, 序号)}")
    return 前缀, 序号, 校


# ---------------------------------------------------------------------------
# 闸世代（介质闸世代 / 媒阈号）
# ---------------------------------------------------------------------------
def 当前世代(con) -> dict[str, Any]:
    ptr = con.execute("SELECT 值 FROM 元 WHERE 键='当前闸世代'").fetchone()
    号 = ptr["值"] if ptr is not None else ""
    row = None
    if 号:
        row = con.execute("SELECT * FROM 介质闸世代 WHERE 闸世代号=?", (号,)).fetchone()
    if row is None:
        row = con.execute("SELECT * FROM 介质闸世代 ORDER BY rowid DESC LIMIT 1").fetchone()
    if row is None:
        return {"闸世代号": "", "前缀白名单": [], "全码白名单": [], "注": ""}
    d = dict(row)
    d["前缀白名单"] = json.loads(d.get("前缀白名单") or "[]")
    d["全码白名单"] = json.loads(d.get("全码白名单") or "[]")
    return d


def 建闸世代(con, 前缀白名单: list[str], 注: str = "") -> dict[str, Any]:
    """追加一个闸世代并拨为当前（世代只增不改，导出可见整条世代轴）。调用方负责 commit。"""
    行 = con.execute("SELECT 值 FROM 元 WHERE 键='闸序号'").fetchone()
    n = int(行["值"]) + 1 if 行 is not None else 1
    con.execute(
        "INSERT INTO 元(键,值) VALUES('闸序号',?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (str(n),),
    )
    号 = f"{世代前缀}-{n:04d}"
    con.execute(
        "INSERT INTO 介质闸世代(闸世代号,前缀白名单,全码白名单,态,时,注) "
        "VALUES(?,?,?,?,?,?)",
        (号, json.dumps([str(x) for x in 前缀白名单], ensure_ascii=False), "[]", "行", _now(), 注),
    )
    con.execute(
        "INSERT INTO 元(键,值) VALUES('当前闸世代',?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (号,),
    )
    return 当前世代(con)


def 闸判定(con, 介质码: str) -> dict[str, Any]:
    """介质闸的唯一判定：返回准/拒 + 钉死错码 + 命中的闸世代。纯读，不写。"""
    世代 = 当前世代(con)
    号 = 世代["闸世代号"]
    raw = (介质码 or "").strip() if isinstance(介质码, str) else ""
    try:
        前缀, _序号, _校 = 解析介质码(raw)
    except 媒拒Error as e:
        return {
            "准": False, "错码": e.错码, "闸世代": 号, "介质码": raw,
            "前缀": "", "缘由": e.缘由,
        }
    允许前缀 = {p.upper() for p in 世代.get("前缀白名单", [])}
    允许全码 = set(世代.get("全码白名单", []))
    if raw in 允许全码 or 前缀 in 允许前缀:
        return {
            "准": True, "错码": "", "闸世代": 号, "介质码": raw, "前缀": 前缀,
            "缘由": f"前缀词元 {前缀} 命中 {号} 媒阈",
        }
    return {
        "准": False, "错码": 错码_非白名单, "闸世代": 号, "介质码": raw, "前缀": 前缀,
        "缘由": f"前缀词元 {前缀} 不在 {号} 白名单 {sorted(允许前缀)}",
    }


# ---------------------------------------------------------------------------
# 媒拒证（回执；可核三元组）
# ---------------------------------------------------------------------------
def 写媒拒证(con, *, 包号: str, 判定: dict, 错码: str | None = None, 态: str = "立") -> dict[str, Any]:
    证号 = _next号(con, 证号前缀)
    码 = 错码 or 判定.get("错码") or 错码_非白名单
    证 = {
        "证号": 证号,
        "包号": 包号,
        "介质码": 判定.get("介质码", ""),
        "前缀": 判定.get("前缀", ""),
        "闸世代": 判定.get("闸世代", ""),
        "错码": 码,
        "态": 态,
        "时": _now(),
    }
    con.execute(
        "INSERT INTO 媒拒证(证号,包号,介质码,前缀,闸世代,错码,态,时) "
        "VALUES(:证号,:包号,:介质码,:前缀,:闸世代,:错码,:态,:时)",
        证,
    )
    return 证


def 读媒拒证(con, 证号: str) -> dict | None:
    row = con.execute("SELECT * FROM 媒拒证 WHERE 证号=?", (证号,)).fetchone()
    return dict(row) if row else None


def 验媒拒证(con, 包号: str, 介质码: str, 证号: str) -> dict | None:
    """按 (包号, 介质码, 证号) 三元组核证；邻包票严格不串。命中返回证行，否则 None。"""
    row = con.execute(
        "SELECT * FROM 媒拒证 WHERE 证号=? AND 包号=? AND 介质码=? AND 态='立'",
        (证号, 包号, 介质码),
    ).fetchone()
    return dict(row) if row else None


def 包媒拒证(con, 包号: str) -> list[dict]:
    return rows(con, "SELECT * FROM 媒拒证 WHERE 包号=? ORDER BY rowid", (包号,))


# ---------------------------------------------------------------------------
# 并发锁与故障注入
# ---------------------------------------------------------------------------
def 包锁(包号: str) -> threading.Lock:
    with _包锁总闸:
        lk = _包锁表.get(包号)
        if lk is None:
            lk = threading.Lock()
            _包锁表[包号] = lk
        return lk


def 设置故障(模式: str | None) -> None:
    """测试/脚本用：'cert_half' 模拟媒拒证半写中断；None 清除。"""
    global _故障模式
    _故障模式 = 模式


def 故障模式() -> str | None:
    return _故障模式


# ---------------------------------------------------------------------------
# 链核验：阶态 / 介质码 / 媒拒证 一致性（装核对与再推闸共用）
# ---------------------------------------------------------------------------
def _最新阶(con, 包号: str) -> dict | None:
    row = con.execute(
        "SELECT * FROM 解包阶 WHERE 包号=? ORDER BY rowid DESC LIMIT 1", (包号,)
    ).fetchone()
    return dict(row) if row else None


def _最新立证(con, 包号: str, 介质码: str = "") -> dict | None:
    if 介质码:
        row = con.execute(
            "SELECT * FROM 媒拒证 WHERE 包号=? AND 介质码=? AND 态='立' "
            "ORDER BY rowid DESC LIMIT 1",
            (包号, 介质码),
        ).fetchone()
        if row:
            return dict(row)
    row = con.execute(
        "SELECT * FROM 媒拒证 WHERE 包号=? AND 态='立' ORDER BY rowid DESC LIMIT 1", (包号,)
    ).fetchone()
    return dict(row) if row else None


def 核链(con) -> dict[str, Any]:
    """全链体检。返回 {ok, 异常:[{码,包号,对象,说明}]}。任一异常即 fail-closed。"""
    异常: list[dict] = []
    包册 = 读包册(con)
    世代号表 = {r["闸世代号"] for r in con.execute("SELECT 闸世代号 FROM 介质闸世代").fetchall()}

    # 1) 半写残证（态 != 立）
    for c in rows(con, "SELECT * FROM 媒拒证 WHERE 态!='立'"):
        异常.append({"码": 错码_半写, "包号": c["包号"], "对象": c["证号"],
                     "说明": f"媒拒证 {c['证号']} 处于半写态 {c['态']}"})

    # 2) 半程残留阶（态='解' 或 0<进度<100）
    for s in rows(con, "SELECT * FROM 解包阶 WHERE 态='解' OR (进度>0 AND 进度<100)"):
        异常.append({"码": 错码_半写, "包号": s["包号"], "对象": s["阶号"],
                     "说明": f"解包阶 {s['阶号']} 停在半程 进度={s['进度']} 态={s['态']}"})

    # 3) 齐阶 vs 介质闸 vs 媒拒证
    for s in rows(con, "SELECT * FROM 解包阶 WHERE 态='齐' AND 进度>=100"):
        包号 = s["包号"]
        码 = s.get("介质码") or 包册.get(包号, {}).get("介质码", "")
        册码 = 包册.get(包号, {}).get("介质码", "")
        if s.get("介质码") and 册码 and s["介质码"] != 册码:
            异常.append({"码": 错码_阶媒不符, "包号": 包号, "对象": s["阶号"],
                         "说明": f"阶上介质码 {s['介质码']} 与包册 {册码} 对不上"})
        if not 码:
            异常.append({"码": 错码_介质错码, "包号": 包号, "对象": s["阶号"],
                         "说明": "齐阶缺少介质码"})
            continue
        v = 闸判定(con, 码)
        if not v["准"]:
            证 = _最新立证(con, 包号, 码)
            if not 证:
                异常.append({"码": 错码_无媒拒证, "包号": 包号, "对象": s["阶号"],
                             "说明": f"介质 {码} 被 {v['闸世代']} 拒（{v['错码']}），"
                                     f"阶却已齐且无媒拒证"})
            else:
                异常.append({"码": 错码_阶媒不符, "包号": 包号, "对象": s["阶号"],
                             "说明": f"已有拒证 {证['证号']} 却仍挂齐阶，双写对不上"})
        if s.get("闸世代") and 世代号表 and s["闸世代"] not in 世代号表:
            异常.append({"码": 错码_阶媒不符, "包号": 包号, "对象": s["阶号"],
                         "说明": f"阶引用闸世代 {s['闸世代']} 不存在"})

    # 4) 立证三元组完整性 / 世代存在
    for c in rows(con, "SELECT * FROM 媒拒证 WHERE 态='立'"):
        if not (c["证号"] and c["包号"] and c["介质码"] and c["闸世代"]):
            异常.append({"码": 错码_半写, "包号": c["包号"], "对象": c["证号"],
                         "说明": "媒拒证三元组/世代残缺"})
        elif 世代号表 and c["闸世代"] not in 世代号表:
            异常.append({"码": 错码_阶媒不符, "包号": c["包号"], "对象": c["证号"],
                         "说明": f"媒拒证引用闸世代 {c['闸世代']} 不存在"})

    return {"ok": not 异常, "异常": 异常}


def _战前核查(con, 包号: str, 介质码: str) -> None:
    """过闸推进前的闭门类核查：残留 / 重复对撞 / 无证进阶，一律抛错。"""
    for c in rows(con, "SELECT * FROM 媒拒证 WHERE 包号=? AND 态!='立'", (包号,)):
        raise 媒拒Error(错码_半写, 包号=包号, 介质码=介质码,
                        缘由=f"存在半写媒拒证 {c['证号']}，拉起禁假推进")
    s = _最新阶(con, 包号)
    if s is None:
        return
    if s["态"] == "解" or (0 < s["进度"] < 100):
        raise 媒拒Error(错码_半写, 包号=包号, 介质码=介质码 or s.get("介质码", ""),
                        闸世代=s.get("闸世代", ""),
                        缘由=f"半阶 {s['阶号']} 停在进度 {s['进度']}，禁假推进")
    if s["态"] == "齐" and s["进度"] >= 100:
        码 = 介质码 or s.get("介质码", "")
        v = 闸判定(con, 码) if 码 else {"准": False, "错码": 错码_介质错码, "闸世代": 当前世代(con)["闸世代号"]}
        if v["准"]:
            raise 媒拒Error(错码_对撞, 包号=包号, 介质码=码, 闸世代=v["闸世代"],
                            缘由=f"同包已有齐阶 {s['阶号']}，推进对撞须败方闭")
        证 = _最新立证(con, 包号, 码)
        if not 证:
            raise 媒拒Error(错码_无媒拒证, 包号=包号, 介质码=码, 闸世代=v["闸世代"],
                            缘由="阶态已前进而媒拒证翻不到，即错")
        raise 媒拒Error(错码_阶媒不符, 包号=包号, 介质码=码, 闸世代=v["闸世代"], 证=证,
                        缘由=f"拒证 {证['证号']} 与齐阶 {s['阶号']} 并存，权威轴双写对不上")


# ---------------------------------------------------------------------------
# 核心：半程 → 闸 → 成/拒 同刻推进（权威轴唯一入口）
# ---------------------------------------------------------------------------
def _记回滚楔(con, 结果: str) -> str:
    楔号 = _next号(con, "楔")
    q = con.execute("SELECT 求解号 FROM 求解簿 WHERE 态='齐' ORDER BY rowid DESC LIMIT 1").fetchone()
    con.execute(
        "INSERT INTO 回滚楔(楔号,求解号,结果,时) VALUES(?,?,?,?)",
        (楔号, q["求解号"] if q is not None else "媒拒", 结果, _now()),
    )
    return 楔号


def _制造半写现场(con, *, 包号: str, 判定: dict) -> None:
    """故障注入：落一张态='半'的残证并提交，半阶保留不回砍，随后中断。"""
    证 = 写媒拒证(con, 包号=包号, 判定=判定, 态="半")
    con.commit()
    raise 半写中断(f"媒拒证半写故障：残证 {证['证号']} 已落，半阶未回砍")


def 过闸推进(con, *, 包号: str, 介质码: str) -> dict[str, Any]:
    """对单个暂存包执行介质闸推进。

    成功：半程检查点 (50/'解') → 闸判定准 → 齐阶 (100/'齐')，返回结果 dict。
    拒推：半程已落 → 闸判定拒 → 同一事务写立媒拒证 + 砍半删阶 + 回滚楔并提交，
          然后抛 ``媒拒Error``（证在 ``e.证``，HTTP 映射 409）。
    """
    with 包锁(包号):
        _战前核查(con, 包号, 介质码)
        世代 = 当前世代(con)

        # 1) 推进到一半：真实落半阶检查点（故障/并发窗口可被观察）
        阶号 = _next号(con, "阶")
        con.execute(
            "INSERT INTO 解包阶(阶号,包号,进度,态,介质码,闸世代) VALUES(?,?,?,?,?,?)",
            (阶号, 包号, 半进度, "解", 介质码 or "", 世代["闸世代号"]),
        )
        con.commit()

        # 2) 在半程挂介质白名单闸（权威判定只此一处）
        判定 = 闸判定(con, 介质码)
        if 判定["准"]:
            con.execute(
                "UPDATE 解包阶 SET 进度=100, 态='齐', 闸世代=? WHERE 阶号=?",
                (判定["闸世代"], 阶号),
            )
            con.commit()
            return {"ok": True, "阶号": 阶号, "进度": 100, "判定": 判定}

        # 3) 拒推：推进口与媒拒证同刻同成败
        if _故障模式 == "cert_half":
            _制造半写现场(con, 包号=包号, 判定=判定)  # 抛 半写中断

        证 = 写媒拒证(con, 包号=包号, 判定=判定)
        con.execute("DELETE FROM 解包阶 WHERE 阶号=?", (阶号,))  # 砍半回空
        _记回滚楔(con, "媒拒砍半回空")
        con.commit()
        raise 媒拒Error(
            判定["错码"], 包号=包号, 介质码=判定["介质码"],
            闸世代=判定["闸世代"], 证=证, 缘由=判定["缘由"],
        )


def 收口半阶(con, 包号: str) -> dict[str, Any]:
    """半写现场的收口恢复：清残证，按当前闸重判，补齐或完成拒证回空。"""
    with 包锁(包号):
        残证 = rows(con, "SELECT * FROM 媒拒证 WHERE 包号=? AND 态!='立'", (包号,))
        for c in 残证:
            con.execute("DELETE FROM 媒拒证 WHERE 证号=?", (c["证号"],))
        半阶 = con.execute(
            "SELECT * FROM 解包阶 WHERE 包号=? AND 态='解' ORDER BY rowid DESC LIMIT 1", (包号,)
        ).fetchone()
        包册 = 读包册(con)
        码 = (半阶["介质码"] if 半阶 is not None and 半阶["介质码"]
              else 包册.get(包号, {}).get("介质码", ""))
        判定 = 闸判定(con, 码)
        if 判定["准"] and 半阶 is not None:
            con.execute("UPDATE 解包阶 SET 进度=100, 态='齐', 闸世代=? WHERE 阶号=?",
                        (判定["闸世代"], 半阶["阶号"]))
            con.commit()
            return {"收口": "补齐齐阶", "阶号": 半阶["阶号"], "判定": 判定}
        证 = 写媒拒证(con, 包号=包号, 判定=判定)
        if 半阶 is not None:
            con.execute("DELETE FROM 解包阶 WHERE 阶号=?", (半阶["阶号"],))
        _记回滚楔(con, "媒拒砍半回空(半写收口)")
        con.commit()
        return {"收口": "拒证回空", "证": 证, "判定": 判定}


# ---------------------------------------------------------------------------
# 装核对 / 装情笺 同源介质视图（解包阶主写，暂存匣/装册本旁听）
# ---------------------------------------------------------------------------
def _灯色(*, 有异常: bool, 判定准: bool, 阶态: str) -> str:
    if 有异常:
        return "花"          # 半写/无证/不符：确定性告警灯（取代旧的“拧花”）
    if not 判定准:
        return "红"          # 当前世代拒推
    if 阶态 == "齐":
        return "绿"          # 白名单且解包齐
    return "待"              # 白名单但尚未爬到齐


def 介质视图(con) -> dict[str, Any]:
    """组装装核对介质列与装情笺介质灯的同一数据源。

    行宇宙 = 在 暂存匣 / 解包阶 / 媒拒证 / 装册本 中留过痕的包（流水线在演包）。
    """
    世代 = 当前世代(con)
    包册 = 读包册(con)

    宇宙: set[str] = set()
    for t, col in (("暂存匣", "包号"), ("解包阶", "包号"), ("媒拒证", "包号"), ("装册本", "包号")):
        try:
            for r in con.execute(f"SELECT DISTINCT {col} AS k FROM {t}"):
                宇宙.add(r["k"])
        except Exception:
            pass

    行: list[dict] = []
    for 包号 in sorted(宇宙):
        册 = 包册.get(包号, {})
        阶 = _最新阶(con, 包号)
        码 = (阶["介质码"] if 阶 is not None and 阶.get("介质码") else 册.get("介质码", "")) or ""
        证 = _最新立证(con, 包号, 码)
        判定 = 闸判定(con, 码) if 码 else {"准": False, "错码": 错码_介质错码, "闸世代": 世代["闸世代号"], "介质码": "", "前缀": "", "缘由": "无介质码"}
        在匣 = con.execute("SELECT 1 FROM 暂存匣 WHERE 包号=? AND 态='在' LIMIT 1", (包号,)).fetchone() is not None
        在册 = con.execute("SELECT 1 FROM 装册本 WHERE 包号=? AND 态='活' LIMIT 1", (包号,)).fetchone() is not None

        阶态 = "空"
        阶齐 = False
        if 阶 is not None:
            if 阶["态"] == "齐" and 阶["进度"] >= 100:
                阶态 = "齐(100)"
                阶齐 = True
            elif 阶["态"] == "解":
                阶态 = f"半({阶['进度']})"
            else:
                阶态 = f"{阶['态']}({阶['进度']})"

        # 包级异常（与 核链 同一判定口径）
        包异常 = []
        if 阶 is not None and (阶["态"] == "解" or (0 < 阶["进度"] < 100)):
            包异常.append(错码_半写)
        for c in rows(con, "SELECT 证号 FROM 媒拒证 WHERE 包号=? AND 态!='立'", (包号,)):
            包异常.append(错码_半写)
        if 阶 is not None and 阶["态"] == "齐" and not 判定["准"] and not 证:
            包异常.append(错码_无媒拒证)
        if 阶 is not None and 阶["态"] == "齐" and not 判定["准"] and 证:
            包异常.append(错码_阶媒不符)

        灯 = _灯色(有异常=bool(包异常), 判定准=判定["准"], 阶态="齐" if 阶齐 else 阶态)
        行.append({
            "包号": 包号,
            "介质码": 码,
            "媒拒证有无": "有" if 证 else "无",
            "证号": 证["证号"] if 证 else "",
            "阶态": 阶态,
            "闸世代": 判定["闸世代"] or 世代["闸世代号"],
            "灯": 灯,
            "错码": 判定["错码"] if not 判定["准"] else ("；".join(dict.fromkeys(包异常))),
            "在匣": "是" if 在匣 else "否",
            "在册": "是" if 在册 else "否",
        })

    链 = 核链(con)
    汇总 = {"绿": 0, "红": 0, "花": 0, "待": 0}
    for r in 行:
        汇总[r["灯"]] = 汇总.get(r["灯"], 0) + 1
    if 汇总["花"]:
        灯总 = "花"
    elif 汇总["红"]:
        灯总 = "红"
    elif 汇总["绿"]:
        灯总 = "绿"
    else:
        灯总 = "待"
    汇总["灯"] = 灯总
    return {"闸世代": 世代, "行": 行, "异常": 链["异常"], "链ok": 链["ok"], "汇总": 汇总}
