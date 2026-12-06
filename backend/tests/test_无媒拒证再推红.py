"""test_无媒拒证再推红 —— 无证却阶态前进即错；再造旧版坏态后再推必须失败闭。

旧故障现场（题面）：解包阶推进到一半/已齐，介质类型不在白名单，
但媒拒证翻不到，装情笺介质灯拧花。本测试把这种「齐阶 + 违禁介质 + 无媒拒证」
的不一致状态直接造出来，验证新闸：
- 核链判 ``无媒拒证`` 异常，装核对未齐、介质灯确定性「花」；
- 推进口再推返回钉死错码 ``无媒拒证``（HTTP 409），不新增阶、不假装成功。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import service
from app.db import connect
from app.main import app
from app.modules.media_ban_gate import 媒拒Error, 核链

包号 = "包禁软盘"
介质码 = "FLOP-0001-6"


def _造无证齐阶() -> None:
    service.清场归零()
    assert service.求解一撮(包号)["ok"] is True
    assert service.落入暂存()["ok"] is True
    con = connect()
    try:
        # 模拟旧路径/脏写：阶已齐 100 并带违禁介质码，但媒拒证一张没有
        con.execute(
            "INSERT INTO 解包阶(阶号,包号,进度,态,介质码,闸世代) "
            "VALUES('阶-伪01', ?, 100, '齐', ?, ?)",
            (包号, 介质码, "媒阈-0001"),
        )
        con.commit()
    finally:
        con.close()


def test_无证齐阶_核链红_再推红(tmp_db):
    _造无证齐阶()

    con = connect()
    try:
        链 = 核链(con)
        assert 链["ok"] is False
        assert any(a["码"] == "无媒拒证" and a["包号"] == 包号 for a in 链["异常"])
    finally:
        con.close()

    with pytest.raises(媒拒Error) as ei:
        service.推进解包(包号)
    assert ei.value.错码 == "无媒拒证"
    assert ei.value.包号 == 包号
    assert ei.value.介质码 == 介质码

    # 失败闭：伪阶原样保留，没有新增任何阶，也没有凭空补证
    con = connect()
    try:
        阶们 = con.execute("SELECT 阶号,进度,态 FROM 解包阶 WHERE 包号=?", (包号,)).fetchall()
        assert len(阶们) == 1
        assert dict(阶们[0]) == {"阶号": "阶-伪01", "进度": 100, "态": "齐"}
        assert con.execute(
            "SELECT COUNT(*) c FROM 媒拒证 WHERE 包号=?", (包号,)
        ).fetchone()["c"] == 0
    finally:
        con.close()

    # 装核对：列包号/证有无/介质码/阶态；链异常上屏，核对位未齐，灯为花
    k = service.装核对()
    assert k["核对位"] == "未齐"
    assert k["介质链ok"] is False
    assert any(a["码"] == "无媒拒证" for a in k["介质异常"])
    row = next(r for r in k["介质行"] if r["包号"] == 包号)
    assert row["包号"] == 包号
    assert row["媒拒证有无"] == "无"
    assert row["介质码"] == 介质码
    assert row["阶态"] == "齐(100)"
    assert row["灯"] == "花"


def test_http无证再推_409红(tmp_db):
    _造无证齐阶()
    with TestClient(app) as client:
        r = client.post("/api/推进解包", json={"包号": 包号})
        assert r.status_code == 409
        j = r.json()
        assert j["ok"] is False
        assert j["错码"] == "无媒拒证"
        assert j["包号"] == 包号

        k = client.get("/api/装核对").json()
        assert k["核对位"] == "未齐"
        assert k["介质链ok"] is False
