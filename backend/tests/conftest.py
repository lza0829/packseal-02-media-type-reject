"""pytest 共享夹具：每个用例一块全新临时库，绝不碰 backend/data 的联调库。"""
from __future__ import annotations

import pytest


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    from app import db
    from app import seed
    from app.modules import media_ban_gate as gate

    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    # connect() 在 app.db 模块全局里取 DATA，patch 这里即可让全链路改道临时库
    monkeypatch.setattr(db, "DATA", data)
    seed.初始化库()
    gate.设置故障(None)
    yield data
    gate.设置故障(None)
