"""pytest 根引导：无论从 backend/ 用控制台 `pytest`，还是从仓库根
`python -m pytest backend/tests/...` 启动，都把 backend/ 放进 sys.path，
保证测试模块里的 `from app import ...` 可解析。测试隔离仍由
tests/conftest.py 的 tmp_db 夹具负责。
"""
from __future__ import annotations

import sys
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))
