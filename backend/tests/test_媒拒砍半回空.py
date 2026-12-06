"""test_媒拒砍半回空 —— 拒推同刻落证并把半程阶砍回空；半写残留拉起禁假推进。

两条线：
A. 干净拒解：半程检查点 (50/'解') 只存在于闸内，拒事务把它删除并同事务立媒拒证、
   写「媒拒砍半回空」楔；调用结束后解包阶对该包为空，核链全绿。
B. 故障注入（scripts/媒拒证半写.py 同款钩子）：模拟媒拒证半写中断，
   留下半阶 + 态='半' 残证；核链必红、介质灯确定性为「花」；
   再推被 ``媒拒半写`` 闭住且半阶不得假进到 100；收口后恢复为合法拒证回空。
"""
from __future__ import annotations

import pytest

from app import service
from app.db import connect
from app.modules.media_ban_gate import (
    媒拒Error,
    半写中断,
    核链,
    设置故障,
)


def test_干净拒解_砍半回空(tmp_db):
    service.清场归零()
    assert service.求解一撮("包禁软盘")["ok"]
    assert service.落入暂存()["ok"]

    with pytest.raises(媒拒Error) as ei:
        service.推进解包("包禁软盘")
    证号 = ei.value.证["证号"]
    assert ei.value.错码 == "非白名单介质"

    con = connect()
    try:
        # 砍半回空：该包没有任何解包阶行
        assert con.execute(
            "SELECT COUNT(*) c FROM 解包阶 WHERE 包号=?", ("包禁软盘",)
        ).fetchone()["c"] == 0
        # 同刻立证
        assert con.execute(
            "SELECT COUNT(*) c FROM 媒拒证 WHERE 证号=? AND 态='立'", (证号,)
        ).fetchone()["c"] == 1
        # 留回滚楔审计
        结果 = con.execute(
            "SELECT 结果 FROM 回滚楔 ORDER BY rowid DESC LIMIT 1"
        ).fetchone()["结果"]
        assert "媒拒砍半回空" in 结果
        assert 核链(con)["ok"] is True
    finally:
        con.close()

    row = next(r for r in service.介质核对()["行"] if r["包号"] == "包禁软盘")
    assert row["阶态"] == "空"
    assert row["媒拒证有无"] == "有"
    assert row["灯"] == "红"

    # 干净拒解是合法终态：装核对的介质链仍 ok（未齐只因为后续装册链路没走）
    k = service.装核对()
    assert k["介质链ok"] is True


def test_半写残留_拉起禁假推进_收口回空(tmp_db):
    service.清场归零()
    assert service.求解一撮("包禁软盘")["ok"]
    assert service.落入暂存()["ok"]

    # 注入「媒拒证半写」故障：半阶已提交，残证落了态='半' 后中断
    设置故障("cert_half")
    try:
        with pytest.raises(半写中断):
            service.推进解包("包禁软盘")
    finally:
        设置故障(None)

    con = connect()
    try:
        半阶 = con.execute(
            "SELECT * FROM 解包阶 WHERE 包号=? ORDER BY rowid DESC LIMIT 1", ("包禁软盘",)
        ).fetchone()
        assert 半阶 is not None and 半阶["态"] == "解" and 半阶["进度"] == 50
        assert 半阶["介质码"] == "FLOP-0001-6"
        assert con.execute(
            "SELECT COUNT(*) c FROM 媒拒证 WHERE 包号=? AND 态='立'", ("包禁软盘",)
        ).fetchone()["c"] == 0
        assert con.execute("SELECT COUNT(*) c FROM 媒拒证 WHERE 态='半'").fetchone()["c"] == 1
        链 = 核链(con)
        assert 链["ok"] is False
        assert {a["码"] for a in 链["异常"]} >= {"媒拒半写"}
    finally:
        con.close()

    # 同源介质灯：旧版此处会「拧花」（翻不到证、灯乱）；现在确定性亮花并带异常码
    row = next(r for r in service.介质核对()["行"] if r["包号"] == "包禁软盘")
    assert row["灯"] == "花"
    assert row["媒拒证有无"] == "无"
    assert row["阶态"] == "半(50)"

    # 半截媒拒拉起：再推必须红（媒拒半写），且半阶不许假推进到 100
    with pytest.raises(媒拒Error) as ei:
        service.推进解包("包禁软盘")
    assert ei.value.错码 == "媒拒半写"

    con = connect()
    try:
        阶 = con.execute(
            "SELECT 进度,态 FROM 解包阶 WHERE 包号=? ORDER BY rowid DESC LIMIT 1",
            ("包禁软盘",),
        ).fetchone()
        assert 阶["进度"] == 50 and 阶["态"] == "解"
        assert con.execute("SELECT COUNT(*) c FROM 解包阶").fetchone()["c"] == 1
    finally:
        con.close()

    # 收口恢复：清残证 → 补立合法媒拒证 → 砍半回空
    rec = service.收口半阶("包禁软盘")
    assert rec["收口"] == "拒证回空"
    assert rec["证"]["态"] == "立"
    assert rec["证"]["包号"] == "包禁软盘"

    con = connect()
    try:
        assert 核链(con)["ok"] is True
        assert con.execute(
            "SELECT COUNT(*) c FROM 解包阶 WHERE 包号=?", ("包禁软盘",)
        ).fetchone()["c"] == 0
        assert con.execute(
            "SELECT COUNT(*) c FROM 媒拒证 WHERE 包号=? AND 态='立'", ("包禁软盘",)
        ).fetchone()["c"] == 1
    finally:
        con.close()

    row2 = next(r for r in service.介质核对()["行"] if r["包号"] == "包禁软盘")
    assert row2["灯"] == "红"
    assert row2["媒拒证有无"] == "有"
    assert row2["阶态"] == "空"
