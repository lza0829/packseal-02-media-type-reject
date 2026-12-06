"""test_非白名单拒解 —— 非白名单介质推进解包必须失败，媒拒证可核三元组。

覆盖 media_ban 夹具（合法码但前缀违禁）与 media_leak 夹具（错码/前缀渗漏），
HTTP 败方错码钉死为 409 + 固定错码，邻包媒拒票严格不串。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import service
from app.db import connect
from app.main import app
from app.modules.media_ban_gate import 媒拒Error, 核链, 验媒拒证

# (包号, 介质码, 钉死错码)
BAN_CASES = [
    ("包禁软盘", "FLOP-0001-6", "非白名单介质"),
    ("包禁磁带", "TAPE-0007-5", "非白名单介质"),
]
LEAK_CASES = [
    ("包漏错校", "USB-0001-0", "错码介质"),        # 校验位错
    ("包漏小写", "usb-0001-5", "错码介质"),        # 前缀小写
    ("包漏擦边", "USBX-0001-3", "非白名单介质"),    # 前缀词元擦边，精确词元闸挡住
    ("包漏短序", "USB-01-5", "错码介质"),           # 序号位数错
    ("包漏多段", "DVD-0002-4-X", "错码介质"),      # 多段
]


def _塞包(包号: str) -> None:
    service.清场归零()
    assert service.求解一撮(包号)["ok"] is True
    assert service.落入暂存()["ok"] is True


@pytest.mark.parametrize("包号,码,错码", BAN_CASES)
def test_media_ban_非白名单拒解且证可核(tmp_db, 包号, 码, 错码):
    _塞包(包号)
    with pytest.raises(媒拒Error) as ei:
        service.推进解包(包号)
    e = ei.value
    assert e.错码 == 错码
    assert e.包号 == 包号
    assert e.介质码 == 码
    assert e.闸世代 == "媒阈-0001"
    证 = e.证
    assert 证 is not None and 证["证号"].startswith("媒拒-")
    assert 证["包号"] == 包号 and 证["介质码"] == 码 and 证["闸世代"] == "媒阈-0001"

    con = connect()
    try:
        # 媒拒证（包号、介质码、证号）三元组可核
        hit = 验媒拒证(con, 包号, 码, 证["证号"])
        assert hit is not None and hit["错码"] == 错码 and hit["态"] == "立"
        # 拒推后阶已砍半回空，链一致
        assert con.execute(
            "SELECT COUNT(*) c FROM 解包阶 WHERE 包号=?", (包号,)
        ).fetchone()["c"] == 0
        assert 核链(con)["ok"] is True
    finally:
        con.close()

    row = next(r for r in service.装核对()["介质行"] if r["包号"] == 包号)
    assert row["媒拒证有无"] == "有"
    assert row["证号"] == 证["证号"]
    assert row["介质码"] == 码
    assert row["阶态"] == "空"
    assert row["闸世代"] == "媒阈-0001"
    assert row["灯"] == "红"


@pytest.mark.parametrize("包号,码,错码", LEAK_CASES)
def test_media_leak_错码与渗漏全拒(tmp_db, 包号, 码, 错码):
    _塞包(包号)
    with pytest.raises(媒拒Error) as ei:
        service.推进解包(包号)
    assert ei.value.错码 == 错码
    assert ei.value.介质码 == 码
    assert ei.value.证["包号"] == 包号
    assert ei.value.证["错码"] == 错码


def test_http非白名单拒解_409_错码钉死_可读证(tmp_db):
    with TestClient(app) as client:
        client.post("/api/清场归零")
        assert client.post("/api/求解一撮", json={"目标包": "包禁软盘"}).json()["ok"]
        assert client.post("/api/落入暂存").json()["ok"]

        r = client.post("/api/推进解包", json={"包号": "包禁软盘"})
        assert r.status_code == 409
        j = r.json()
        assert j["ok"] is False
        assert j["错码"] == "非白名单介质"  # 拒解败方错码钉死
        assert j["码"] == "非白名单介质"
        assert j["包号"] == "包禁软盘"
        assert j["介质码"] == "FLOP-0001-6"
        assert j["闸世代"] == "媒阈-0001"
        assert j["媒拒证"]["证号"].startswith("媒拒-")

        lst = client.get("/api/媒拒证", params={"包号": "包禁软盘"}).json()
        assert lst["总数"] == 1
        assert lst["行"][0]["证号"] == j["媒拒证"]["证号"]

        # 装核对把包号/证有无/介质码/阶态同屏列出
        k = client.get("/api/装核对").json()
        row = next(x for x in k["介质行"] if x["包号"] == "包禁软盘")
        assert row["媒拒证有无"] == "有" and row["阶态"] == "空" and row["灯"] == "红"


def test_邻包媒拒票禁串(tmp_db):
    service.清场归零()
    service.求解一撮("包禁软盘")
    service.落入暂存()
    with pytest.raises(媒拒Error) as e1:
        service.推进解包("包禁软盘")
    c1 = e1.value.证

    service.求解一撮("包禁磁带")
    service.落入暂存()  # 最新齐求解是包禁磁带，只入磁带匣；软盘匣仍在
    with pytest.raises(媒拒Error) as e2:
        service.推进解包("包禁磁带")
    c2 = e2.value.证

    assert c1["证号"] != c2["证号"]
    con = connect()
    try:
        assert 验媒拒证(con, "包禁软盘", c1["介质码"], c1["证号"]) is not None
        # 任何跨包 / 跨码 / 跨证组合都不得命中
        assert 验媒拒证(con, "包禁磁带", c1["介质码"], c1["证号"]) is None
        assert 验媒拒证(con, "包禁软盘", c2["介质码"], c2["证号"]) is None
        assert 验媒拒证(con, "包禁软盘", c1["介质码"], c2["证号"]) is None
        assert 验媒拒证(con, "包禁磁带", c2["介质码"], c1["证号"]) is None
    finally:
        con.close()

    软盘票 = service.媒拒证列表("包禁软盘")["行"]
    磁带票 = service.媒拒证列表("包禁磁带")["行"]
    assert len(软盘票) == 1 and 软盘票[0]["证号"] == c1["证号"]
    assert len(磁带票) == 1 and 磁带票[0]["证号"] == c2["证号"]
