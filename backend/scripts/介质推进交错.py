#!/usr/bin/env python3
"""scripts/介质推进交错.py —— 真双线程推进同包对撞，败方必须失败闭。

权威轴：解包阶侧介质闸（app/modules/media_ban_gate.py）。
本脚本用两块全新临时库场景验证：
  场景一：两个真实 OS 线程 + Barrier 同时推进同一个白名单包；
          恰一个成功，另一个拿钉死错码「介质推进对撞」，落库只许一个齐阶。
  场景二：四线程齐撞另一个包做加压；恰一个成功，其余三个全闭，无半阶残留。

运行：backend/.venv/bin/python scripts/介质推进交错.py
（脚本会自动定位 backend 根并使用独立临时数据目录，不碰联调库。）
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path


def _backend_root() -> Path:
    here = Path(__file__).resolve().parent
    for cand in (here.parent / "backend", here.parent, here / "backend"):
        if (cand / "app" / "modules" / "media_ban_gate.py").is_file():
            return cand
    raise SystemExit("找不到 backend 根（应含 app/modules/media_ban_gate.py）")


sys.path.insert(0, str(_backend_root()))
os.environ.setdefault("数据目录", tempfile.mkdtemp(prefix="media_interleave_"))

from app import seed, service  # noqa: E402
from app.db import connect  # noqa: E402
from app.modules.media_ban_gate import 媒拒Error, 编介质码  # noqa: E402

失败: list[str] = []


def 断言(cond: bool,  msg: str) -> None:
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        失败.append(msg)


def 备包(包号: str, 前缀: str, 序号: int) -> str:
    码 = 编介质码(前缀, 序号)
    service.注入介质文档({"包": [{"包号": 包号, "版本": "1.0.0", "依赖": [], "介质码": 码}]})
    assert service.求解一撮(包号)["ok"]
    assert service.落入暂存()["ok"]
    return 码


def 线程推进(包号: str,  barrier: threading.Barrier,  结果槽: list,  索引: int) -> None:
    barrier.wait()  # 尽量同刻冲进推进口
    t0 = time.perf_counter()
    try:
        r = service.推进解包(包号)
        结果槽[索引] = {"胜": True, "r": r, "耗时": time.perf_counter() - t0}
    except 媒拒Error as e:
        结果槽[索引] = {"胜": False, "错码": e.错码, "缘由": e.缘由, "耗时": time.perf_counter() - t0}
    except Exception as e:  # noqa: BLE001 —— 脚本要把任何意外都记为对撞失败
        结果槽[索引] = {"胜": False, "错码": f"意外:{type(e).__name__}:{e}", "耗时": time.perf_counter() - t0}


def 撞车(包号: str, 线程数: int) -> None:
    print(f"\n=== 场景：{线程数} 线程同推 {包号} ===")
    barrier = threading.Barrier(线程数)
    槽: list = [None] * 线程数
    ts = [threading.Thread(target=线程推进, args=(包号, barrier, 槽, i), name=f"推进-{包号}-{i}")
          for i in range(线程数)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=30)
    断言(all(not t.is_alive() for t in ts), "所有线程均已结束（无卡死）")

    胜 = [r for r in 槽 if r and r.get("胜")]
    败 = [r for r in 槽 if r and not r.get("胜")]
    for i, r in enumerate(槽):
        if r is None:
            print(f"  线程{i}: 无结果（异常）")
            失败.append(f"{包号} 线程{i} 无结果")
        elif r["胜"]:
            print(f"  线程{i}: 成功 阶号={r['r']['阶号']} 闸={r['r']['介质'][0]['闸世代']} 耗时={r['耗时']*1000:.1f}ms")
        else:
            print(f"  线程{i}: 闭 错码={r['错码']}（{r.get('缘由','')}） 耗时={r['耗时']*1000:.1f}ms")

    断言(len(胜) == 1, f"恰一个推进成功（实际 {len(胜)}）")
    断言(len(败) == 线程数 - 1, f"其余 {线程数 - 1} 个败方全部闭（实际 {len(败)}）")
    断言(all(r["错码"] == "介质推进对撞" for r in 败), "败方错码统一钉死为「介质推进对撞」")

    con = connect()
    try:
        齐数 = con.execute(
            "SELECT COUNT(*) c FROM 解包阶 WHERE 包号=? AND 态='齐' AND 进度>=100", (包号,)
        ).fetchone()["c"]
        半数 = con.execute(
            "SELECT COUNT(*) c FROM 解包阶 WHERE 包号=? AND (态='解' OR (进度>0 AND 进度<100))", (包号,)
        ).fetchone()["c"]
        总阶 = con.execute("SELECT COUNT(*) c FROM 解包阶 WHERE 包号=?", (包号,)).fetchone()["c"]
    finally:
        con.close()
    断言(齐数 == 1, f"落库恰一个齐阶（实际 {齐数}）")
    断言(半数 == 0, f"无半程残留阶（实际 {半数}）")
    断言(总阶 == 1, f"该包解包阶总数为 1，无双写（实际 {总阶}）")


def main() -> int:
    seed.初始化库()
    service.清场归零()
    print("介质推进交错：权威轴=解包阶侧介质闸（media_ban_gate.过闸推进）")
    print("数据目录：", os.environ["数据目录"])

    码1 = 备包("包撞双线程", "USB", 77)
    print("造白名单包 包撞双线程 介质码=", 码1)
    撞车("包撞双线程", 2)

    码2 = 备包("包撞四线程", "DVD", 88)
    print("\n造白名单包 包撞四线程 介质码=", 码2)
    撞车("包撞四线程", 4)

    print("\n" + ("=" * 60))
    if 失败:
        print(f"介质推进交错：FAIL（{len(失败)} 项）")
        for m in 失败:
            print("  - " + m)
        return 1
    print("介质推进交错：PASS —— 真线程对撞一胜多闭，败方错码钉死，阶态/介质码无对不上。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
