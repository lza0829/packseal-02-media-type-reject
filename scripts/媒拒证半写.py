#!/usr/bin/env python3
"""scripts/媒拒证半写.py —— 媒拒证半写 / 半截媒拒的拉起、禁假推进与收口。

复现题面故障窗：解包阶推进到一半（进度 50 / 态 '解'），介质不在白名单，
媒拒证只写了一半（态='半' 残证）进程即中断，于是「媒拒证翻不到、介质灯拧花」。

脚本按真实模块钩子注入故障（与 tests/test_媒拒砍半回空.py 同一机制），逐步验证：
  1. 半写现场残留：半阶 50 + 一张态='半' 的残证，无立证；
  2. media_ban_gate.核链 必红，异常码为「媒拒半写」；介质视图灯=花（确定性告警）；
  3. 再推推进口被「媒拒半写」闭住，半阶不得假进到 100（禁假推进）；
  4. 收口半阶：清残证 → 同刻补立可核媒拒证（包号/介质码/证号）→ 砍半回空；
  5. 核链转绿、三元组可核、介质灯转红（干净拒解终态）。

运行：backend/.venv/bin/python scripts/媒拒证半写.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def _backend_root() -> Path:
    here = Path(__file__).resolve().parent
    for cand in (here.parent / "backend", here.parent, here / "backend"):
        if (cand / "app" / "modules" / "media_ban_gate.py").is_file():
            return cand
    raise SystemExit("找不到 backend 根（应含 app/modules/media_ban_gate.py）")


sys.path.insert(0, str(_backend_root()))
os.environ.setdefault("数据目录", tempfile.mkdtemp(prefix="media_cert_half_"))

from app import seed, service  # noqa: E402
from app.db import connect  # noqa: E402
from app.modules.media_ban_gate import (  # noqa: E402
    媒拒Error,
    半写中断,
    核链,
    设置故障,
    验媒拒证,
)

包号 = "包禁软盘"
介质码 = "FLOP-0001-6"
失败: list[str] = []


def 断言(cond: bool, msg: str) -> None:
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        失败.append(msg)


def main() -> int:
    seed.初始化库()
    service.清场归零()
    print("媒拒证半写：权威轴=解包阶侧介质闸；故障钩子=media_ban_gate.设置故障('cert_half')")
    print("数据目录：", os.environ["数据目录"])

    print("\n[1] 塞匣并诱导非白名单推进（注入半写故障）")
    断言(service.求解一撮(包号)["ok"], f"求解 {包号}（media_ban 夹具注入 {介质码}）")
    断言(service.落入暂存()["ok"], "落入暂存匣")
    设置故障("cert_half")
    崩了 = False
    try:
        service.推进解包(包号)
    except 半写中断 as e:
        崩了 = True
        print("  · 捕获半写中断：", e)
    finally:
        设置故障(None)
    断言(崩了, "故障钩子如期抛出 半写中断（模拟进程在拒事务中途倒下）")

    print("\n[2] 清点半写现场")
    con = connect()
    try:
        半阶 = con.execute(
            "SELECT * FROM 解包阶 WHERE 包号=? ORDER BY rowid DESC LIMIT 1", (包号,)
        ).fetchone()
        半证数 = con.execute("SELECT COUNT(*) c FROM 媒拒证 WHERE 态='半'").fetchone()["c"]
        立证数 = con.execute("SELECT COUNT(*) c FROM 媒拒证 WHERE 包号=? AND 态='立'", (包号,)).fetchone()["c"]
    finally:
        con.close()
    断言(半阶 is not None and 半阶["态"] == "解" and 半阶["进度"] == 50,
         f"半阶残留：态={半阶['态'] if 半阶 else None} 进度={半阶['进度'] if 半阶 else None}")
    断言(半阶 is not None and 半阶["介质码"] == 介质码, "半阶携带介质码与包册一致")
    断言(半证数 == 1, f"一张态='半' 的残证（实际 {半证数}）")
    断言(立证数 == 0, "尚无立证（媒拒证此刻确实翻不到）")

    print("\n[3] 核链与同源介质灯")
    con = connect()
    try:
        链 = 核链(con)
    finally:
        con.close()
    print("  · 核链异常：", [(a["码"], a["对象"], a["说明"]) for a in 链["异常"]])
    断言(链["ok"] is False, "核链判红（半写现场不容放过）")
    断言(any(a["码"] == "媒拒半写" for a in 链["异常"]), "异常码钉死为「媒拒半写」")
    视图 = service.介质核对()
    行 = next(r for r in 视图["行"] if r["包号"] == 包号)
    print("  · 装核对介质行：", {k: 行[k] for k in ("包号", "介质码", "媒拒证有无", "阶态", "闸世代", "灯")})
    断言(行["灯"] == "花" and 行["媒拒证有无"] == "无" and 行["阶态"] == "半(50)",
         "装情笺介质灯同源亮「花」（确定性告警，不再拧花/翻不到）")

    print("\n[4] 半截媒拒拉起后再推：禁假推进")
    try:
        service.推进解包(包号)
        断言(False, "再推应当被闭住")
    except 媒拒Error as e:
        print(f"  · 再推败方错码：{e.错码}（{e.缘由}）")
        断言(e.错码 == "媒拒半写", "再推红码钉死为「媒拒半写」")
    con = connect()
    try:
        阶 = con.execute(
            "SELECT 进度,态 FROM 解包阶 WHERE 包号=? ORDER BY rowid DESC LIMIT 1", (包号,)
        ).fetchone()
        阶数 = con.execute("SELECT COUNT(*) c FROM 解包阶 WHERE 包号=?", (包号,)).fetchone()["c"]
    finally:
        con.close()
    断言(阶["进度"] == 50 and 阶["态"] == "解", f"半阶仍是 50/'解'，未假进到 100（实际 {dict(阶)}）")
    断言(阶数 == 1, f"没有新增假阶（实际 {阶数}）")

    print("\n[5] 收口半阶：补立媒拒证并砍半回空")
    rec = service.收口半阶(包号)
    print("  · 收口结果：", rec["收口"], "证号=", rec["证"]["证号"], "错码=", rec["证"]["错码"])
    断言(rec["收口"] == "拒证回空", "收口路径=拒证回空")
    证 = rec["证"]
    断言(证["态"] == "立" and 证["包号"] == 包号 and 证["介质码"] == 介质码,
         "补立证三元组齐全（包号/介质码/证号）")
    con = connect()
    try:
        核 = 验媒拒证(con, 包号, 介质码, 证["证号"])
        链2 = 核链(con)
        阶数2 = con.execute("SELECT COUNT(*) c FROM 解包阶 WHERE 包号=?", (包号,)).fetchone()["c"]
        半证数2 = con.execute("SELECT COUNT(*) c FROM 媒拒证 WHERE 态='半'").fetchone()["c"]
    finally:
        con.close()
    断言(核 is not None, "三元组核证命中（包号+介质码+证号）")
    断言(链2["ok"] is True, "收口后核链转绿")
    断言(阶数2 == 0, "半阶已砍，解包阶回空")
    断言(半证数2 == 0, "残证已清，只剩立证")
    行2 = next(r for r in service.介质核对()["行"] if r["包号"] == 包号)
    断言(行2["灯"] == "红" and 行2["媒拒证有无"] == "有" and 行2["阶态"] == "空",
         "介质灯转红：干净拒解终态（有证 / 阶空）")

    print("\n" + "=" * 60)
    if 失败:
        print(f"媒拒证半写：FAIL（{len(失败)} 项）")
        for m in 失败:
            print("  - " + m)
        return 1
    print("媒拒证半写：PASS —— 半写被拉起即红、禁假推进，收口后证可核、阶回空。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
