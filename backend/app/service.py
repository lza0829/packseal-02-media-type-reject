from __future__ import annotations

import hashlib
import json
import time
import uuid
from pathlib import Path

from app.db import connect, rows
from app.modules import media_ban_gate as 媒闸
from app import seed


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _next(con, prefix: str) -> str:
    n = int(con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"]) + 1
    con.execute("UPDATE 元 SET 值=? WHERE 键='序号'", (str(n),))
    return f"{prefix}-{n:04d}"


def _digest(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def 情概况() -> dict:
    con = connect()
    g = {
        "求解齐": con.execute("SELECT COUNT(*) c FROM 求解簿 WHERE 态='齐'").fetchone()["c"],
        "暂存在": con.execute("SELECT COUNT(*) c FROM 暂存匣 WHERE 态='在'").fetchone()["c"],
        "解包中": con.execute("SELECT COUNT(*) c FROM 解包阶 WHERE 态='解'").fetchone()["c"],
        "装册活": con.execute("SELECT COUNT(*) c FROM 装册本 WHERE 态='活'").fetchone()["c"],
        "文件挂": con.execute("SELECT COUNT(*) c FROM 文件账 WHERE 态='挂'").fetchone()["c"],
        "半截脏": con.execute("SELECT 值 FROM 元 WHERE 键='半截脏'").fetchone()["值"] == "1",
    }
    # 装情笺介质灯与装核对介质列同源：都取 media_ban_gate.介质视图
    媒视 = 媒闸.介质视图(con)
    g["介质灯"] = 媒视["汇总"]["灯"]
    g["媒阈号"] = 媒视["闸世代"].get("闸世代号", "")
    g["介质汇总"] = 媒视["汇总"]
    g["媒拒证数"] = con.execute("SELECT COUNT(*) c FROM 媒拒证 WHERE 态='立'").fetchone()["c"]
    g["介质链ok"] = 媒视["链ok"]
    con.close()
    return g


def 列表(名: str) -> list[dict]:
    table = {
        "求解簿": "求解簿",
        "暂存匣": "暂存匣",
        "解包阶": "解包阶",
        "装册本": "装册本",
        "文件账": "文件账",
        "回滚楔": "回滚楔",
        "媒拒证": "媒拒证",
        "介质闸世代": "介质闸世代",
    }.get(名)
    if not table:
        return []
    con = connect()
    out = rows(con, f"SELECT * FROM {table} ORDER BY 1")
    con.close()
    return out


def 介质核对() -> dict:
    """装核对介质列 / 装情笺介质灯的唯一读模型。"""
    con = connect()
    try:
        return 媒闸.介质视图(con)
    finally:
        con.close()


def 媒拒证列表(包号: str | None = None) -> dict:
    con = connect()
    try:
        if 包号:
            证 = rows(con, "SELECT * FROM 媒拒证 WHERE 包号=? ORDER BY rowid DESC", (包号,))
        else:
            证 = rows(con, "SELECT * FROM 媒拒证 ORDER BY rowid DESC")
        return {"行": 证, "总数": len(证)}
    finally:
        con.close()


def 闸世代列表() -> dict:
    con = connect()
    try:
        世代 = rows(con, "SELECT * FROM 介质闸世代 ORDER BY rowid")
        当前 = 媒闸.当前世代(con)
        return {"当前": 当前, "世代": 世代}
    finally:
        con.close()


def 换白名单(前缀: list[str], 注: str = "") -> dict:
    前缀 = [str(x).strip().upper() for x in (前缀 or []) if str(x).strip()]
    if not 前缀:
        return {"ok": False, "错码": "白名单不能为空"}
    con = connect()
    try:
        世代 = 媒闸.建闸世代(con, 前缀, 注 or "换白名单复测")
        con.commit()
        return {"ok": True, "世代": 世代}
    finally:
        con.close()


def 注入介质文档(文档: dict) -> dict:
    con = connect()
    try:
        包 = 文档.get("包", []) if isinstance(文档, dict) else []
        r = 媒闸.合并包册(con, 包)
        con.commit()
        return {"ok": True, **r}
    finally:
        con.close()


def 注入介质袋(袋名: str) -> dict:
    文档 = seed.加载介质袋(袋名)
    con = connect()
    try:
        r = 媒闸.合并包册(con, 文档.get("包", []))
        con.commit()
        return {"ok": True, "袋名": 袋名, **r}
    finally:
        con.close()


def 收口半阶(包号: str) -> dict:
    con = connect()
    try:
        r = 媒闸.收口半阶(con, 包号)
        return {"ok": True, "包号": 包号, **r}
    finally:
        con.close()


def 介质塞匣(包号: str, 先清场: bool = True) -> dict:
    """联调/界面一键「塞匣」：清台面 → 对目标包求解一撮 → 落入暂存。"""
    if 先清场:
        清场归零()
    q = 求解一撮(包号)
    if not q.get("ok"):
        return q
    s = 落入暂存()
    return {"ok": True, "包号": 包号, "求解号": q.get("求解号"), "入匣": s}


def 装核对() -> dict:
    g = 情概况()
    半截 = g["半截脏"]
    介质 = 介质核对()
    介质齐 = 介质["链ok"]
    齐 = (not 半截) and g["求解齐"] > 0 and g["暂存在"] > 0 and g["装册活"] > 0 and g["文件挂"] > 0 and 介质齐
    return {
        "核对位": "通过" if 齐 else "未齐",
        "求解齐": g["求解齐"],
        "暂存在": g["暂存在"],
        "装册活": g["装册活"],
        "文件挂": g["文件挂"],
        "半截脏": 半截,
        "介质灯": g["介质灯"],
        "媒阈号": g["媒阈号"],
        "介质链ok": 介质齐,
        "介质异常": 介质["异常"],
        "介质行": 介质["行"],
    }


def 清场归零() -> dict:
    con = connect()
    for t in ("求解簿", "暂存匣", "解包阶", "装册本", "文件账", "回滚楔", "媒拒证"):
        con.execute(f"DELETE FROM {t}")
    con.execute("UPDATE 元 SET 值='0' WHERE 键='半截脏'")
    con.execute("UPDATE 元 SET 值='0' WHERE 键='序号'")
    con.commit()
    con.close()
    return {"ok": True, "装册活": 0, "文件挂": 0}


def 求解一撮(目标包: str = "包甲") -> dict:
    con = connect()
    packs = json.loads(con.execute("SELECT 值 FROM 元 WHERE 键='预置包'").fetchone()["值"])
    by = {p["包号"]: p for p in packs}
    if 目标包 not in by:
        con.close()
        return {"ok": False, "错码": "无此包"}
    seen, stack = [], [目标包]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.append(cur)
        for d in by[cur].get("依赖", []):
            stack.append(d)
    摘要 = _digest("|".join(sorted(seen)))
    求解号 = _next(con, "求")
    con.execute(
        "INSERT INTO 求解簿(求解号,目标包,闭包摘要,态) VALUES(?,?,?,?)",
        (求解号, 目标包, 摘要, "齐"),
    )
    con.commit()
    行 = rows(con, "SELECT * FROM 求解簿 WHERE 求解号=?", (求解号,))
    con.close()
    return {"ok": True, "求解号": 求解号, "闭包": seen, "行": 行}


def 落入暂存() -> dict:
    con = connect()
    q = con.execute("SELECT * FROM 求解簿 WHERE 态='齐' ORDER BY 求解号 DESC LIMIT 1").fetchone()
    if not q:
        con.close()
        return {"ok": False, "错码": "无齐求解"}
    packs = json.loads(con.execute("SELECT 值 FROM 元 WHERE 键='预置包'").fetchone()["值"])
    by = {p["包号"]: p for p in packs}
    目标 = q["目标包"]
    seen, stack = [], [目标]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.append(cur)
        for d in by[cur].get("依赖", []):
            stack.append(d)
    出 = []
    for 包号 in seen:
        件号 = _next(con, "匣")
        摘要 = _digest(f"{包号}:{by[包号]['版本']}")
        con.execute(
            "INSERT INTO 暂存匣(件号,包号,摘要,态) VALUES(?,?,?,?)",
            (件号, 包号, 摘要, "在"),
        )
        出.append({"件号": 件号, "包号": 包号})
    con.commit()
    con.close()
    return {"ok": True, "行": 出}


def 推进解包(目标包: str | None = None) -> dict:
    """爬解包阶；介质白名单闸是唯一拒推权威轴（见 media_ban_gate 模块头）。

    目标包给定时只推该包（联调/测试精确点推）；不给则推全部在匣件，
    同包多匣只取最早一件，避免批次内自撞。拒推抛 媒闸.媒拒Error，
    媒拒证已在闸内同事务落库。
    """
    con = connect()
    try:
        items = rows(con, "SELECT * FROM 暂存匣 WHERE 态='在' ORDER BY 件号")
        if 目标包:
            items = [it for it in items if it["包号"] == 目标包]
        去重: list[dict] = []
        见过: set[str] = set()
        for it in items:
            if it["包号"] in 见过:
                continue
            见过.add(it["包号"])
            去重.append(it)
        if not 去重:
            return {"ok": False, "错码": "无暂存件" if not 目标包 else "该包无在匣件"}
        包册 = 媒闸.读包册(con)
        介质出 = []
        阶们 = []
        for it in 去重:
            码 = 包册.get(it["包号"], {}).get("介质码", "") or ""
            r = 媒闸.过闸推进(con, 包号=it["包号"], 介质码=码)
            阶们.append(r["阶号"])
            介质出.append({"包号": it["包号"], "阶号": r["阶号"], "介质码": r["判定"]["介质码"],
                           "闸世代": r["判定"]["闸世代"], "判定": "准"})
        return {"ok": True, "阶号": 阶们, "进度": 100, "介质": 介质出}
    finally:
        con.close()


def 提交装册() -> dict:
    con = connect()
    q = con.execute("SELECT * FROM 求解簿 WHERE 态='齐' ORDER BY 求解号 DESC LIMIT 1").fetchone()
    items = rows(con, "SELECT * FROM 暂存匣 WHERE 态='在'")
    stages = rows(con, "SELECT * FROM 解包阶 WHERE 态='齐'")
    if not q or not items or not stages:
        con.close()
        return {"ok": False, "错码": "装链未齐"}
    # 装册本旁听前先过介质链：半写/无证进阶/阶媒不符一律不得落册
    链 = 媒闸.核链(con)
    if not 链["ok"]:
        con.close()
        return {"ok": False, "错码": 链["异常"][0]["码"], "介质异常": 链["异常"]}
    packs = json.loads(con.execute("SELECT 值 FROM 元 WHERE 键='预置包'").fetchone()["值"])
    by = {p["包号"]: p for p in packs}
    册 = []
    账 = []
    for it in items:
        册行号 = _next(con, "册")
        ver = by[it["包号"]]["版本"]
        con.execute(
            "INSERT INTO 装册本(册行号,包号,版本,态) VALUES(?,?,?,?)",
            (册行号, it["包号"], ver, "活"),
        )
        账行号 = _next(con, "账")
        path = _digest(f"/opt/{it['包号']}/{ver}")
        con.execute(
            "INSERT INTO 文件账(账行号,路径摘要,包号,态) VALUES(?,?,?,?)",
            (账行号, path, it["包号"], "挂"),
        )
        册.append(册行号)
        账.append(账行号)
    楔号 = _next(con, "楔")
    con.execute(
        "INSERT INTO 回滚楔(楔号,求解号,结果,时) VALUES(?,?,?,?)",
        (楔号, q["求解号"], "提交成", _now()),
    )
    con.execute("UPDATE 元 SET 值='0' WHERE 键='半截脏'")
    con.commit()
    con.close()
    return {"ok": True, "册行": 册, "账行": 账, "楔号": 楔号}


def 半截提交() -> dict:
    con = connect()
    con.execute("UPDATE 元 SET 值='1' WHERE 键='半截脏'")
    q = con.execute("SELECT 求解号 FROM 求解簿 WHERE 态='齐' ORDER BY 求解号 DESC LIMIT 1").fetchone()
    楔号 = _next(con, "楔")
    con.execute(
        "INSERT INTO 回滚楔(楔号,求解号,结果,时) VALUES(?,?,?,?)",
        (楔号, q["求解号"] if q else "无", "半截回滚", _now()),
    )
    con.commit()
    con.close()
    return {"ok": True, "半截脏": True, "楔号": 楔号}
