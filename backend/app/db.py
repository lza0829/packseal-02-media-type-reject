from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DATA = Path(os.environ.get("数据目录", str(Path(__file__).resolve().parents[1] / "data")))


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA / "packseal.db")
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def rows(con: sqlite3.Connection, sql: str, args=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, args).fetchall()]
