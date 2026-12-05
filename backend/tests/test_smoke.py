from fastapi.testclient import TestClient

from app.main import app


def test_清场到核对绿():
    with TestClient(app) as client:
        assert client.post("/api/清场归零").json()["ok"] is True
        r = client.post("/api/求解一撮", json={"目标包": "包甲"}).json()
        assert r["ok"] is True
        assert client.post("/api/落入暂存").json()["ok"] is True
        assert client.post("/api/推进解包").json()["ok"] is True
        assert client.post("/api/提交装册").json()["ok"] is True
        k = client.get("/api/装核对").json()
        assert k["核对位"] == "通过"


def test_半截脏则未齐():
    with TestClient(app) as client:
        client.post("/api/清场归零")
        client.post("/api/求解一撮", json={"目标包": "包甲"})
        client.post("/api/落入暂存")
        client.post("/api/推进解包")
        client.post("/api/提交装册")
        client.post("/api/半截提交")
        k = client.get("/api/装核对").json()
        assert k["核对位"] == "未齐"
        assert k["半截脏"] is True


def test_列表非空():
    with TestClient(app) as client:
        client.post("/api/清场归零")
        client.post("/api/求解一撮", json={"目标包": "包甲"})
        rows = client.get("/api/列表/求解簿").json()
        assert len(rows) >= 1
