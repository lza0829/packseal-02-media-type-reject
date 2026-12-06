"""test_白名单可解 —— 介质白名单正例必须一路绿。

钉死的正例面：
1. seed 合并的基础包 包甲/包乙 自带校验正确的 USB/DVD 介质码，
   求解 → 入匣 → 爬阶 → 落册 → 装核对 通过，介质灯同源为绿；
2. 运行期注入的白名单介质包（用 gate 编码器现造合法码）可解；
3. HTTP 口与导出的介质闸世代（媒阈号）一致，前缀媒阈命中。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app import service
from app.main import app
from app.db import connect
from app.modules.media_ban_gate import 编介质码, 闸判定


def test_默认白名单包甲全链绿(tmp_db):
    assert service.清场归零()["ok"] is True
    assert service.求解一撮("包甲")["ok"] is True
    assert service.落入暂存()["ok"] is True

    r = service.推进解包()
    assert r["ok"] is True
    assert r["进度"] == 100
    码表 = {x["包号"]: x for x in r["介质"]}
    assert 码表["包甲"]["介质码"] == "USB-0001-5"
    assert 码表["包乙"]["介质码"] == "DVD-0002-4"
    assert all(x["闸世代"] == "媒阈-0001" for x in r["介质"])

    assert service.提交装册()["ok"] is True
    k = service.装核对()
    assert k["核对位"] == "通过"
    assert k["介质链ok"] is True
    assert k["媒阈号"] == "媒阈-0001"

    行 = {r["包号"]: r for r in k["介质行"]}
    assert 行["包甲"]["灯"] == "绿"
    assert 行["包乙"]["灯"] == "绿"
    assert 行["包甲"]["媒拒证有无"] == "无"
    assert 行["包甲"]["阶态"] == "齐(100)"

    g = service.情概况()
    assert g["介质灯"] == "绿"
    assert g["媒阈号"] == "媒阈-0001"


def test_注入白名单新介质码可解(tmp_db):
    码 = 编介质码("USB", 9)
    # 校验位 = (0+0+0+9 + ord('U')+ord('S')+ord('B')) mod 10 = (9+234) mod 10 = 3
    assert 码 == "USB-0009-3"
    inj = service.注入介质文档({"包": [
        {"包号": "包白新", "版本": "2.0.0", "依赖": [], "介质码": 码}
    ]})
    assert inj["ok"] is True and inj["新加入"] == 1

    con = connect()
    try:
        判 = 闸判定(con, 码)
    finally:
        con.close()
    assert 判["准"] is True
    assert 判["闸世代"] == "媒阈-0001"

    assert service.求解一撮("包白新")["ok"] is True
    assert service.落入暂存()["ok"] is True
    r = service.推进解包("包白新")
    assert r["ok"] is True
    assert r["介质"][0]["判定"] == "准"

    row = next(x for x in service.介质核对()["行"] if x["包号"] == "包白新")
    assert row["灯"] == "绿"
    assert row["阶态"] == "齐(100)"
    assert row["闸世代"] == "媒阈-0001"


def test_白名单正例_http同源与世代导出(tmp_db):
    with TestClient(app) as client:
        assert client.post("/api/清场归零").json()["ok"] is True
        assert client.post("/api/求解一撮", json={"目标包": "包甲"}).json()["ok"] is True
        assert client.post("/api/落入暂存").json()["ok"] is True
        rr = client.post("/api/推进解包")
        assert rr.status_code == 200 and rr.json()["ok"] is True
        assert client.post("/api/提交装册").json()["ok"] is True

        k = client.get("/api/装核对").json()
        assert k["核对位"] == "通过"
        m = client.get("/api/介质核对").json()
        assert m["链ok"] is True
        assert m["闸世代"]["闸世代号"] == "媒阈-0001"
        灯表 = {x["包号"]: x["灯"] for x in m["行"]}
        assert 灯表["包甲"] == "绿"
        assert 灯表["包乙"] == "绿"

        gen = client.get("/api/介质闸/世代").json()
        assert gen["当前"]["闸世代号"] == "媒阈-0001"
        assert gen["当前"]["前缀白名单"] == ["USB", "DVD"]
        assert [g["闸世代号"] for g in gen["世代"]] == ["媒阈-0001"]
