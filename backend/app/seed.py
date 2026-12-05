from __future__ import annotations

import json
import os
from pathlib import Path

from app.db import connect

FIX = Path(os.environ.get("预置目录", str(Path(__file__).resolve().parents[2] / "fixtures")))


DDL = """
CREATE TABLE IF NOT EXISTS 求解簿(
  求解号 TEXT PRIMARY KEY,
  目标包 TEXT NOT NULL,
  闭包摘要 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 暂存匣(
  件号 TEXT PRIMARY KEY,
  包号 TEXT NOT NULL,
  摘要 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 解包阶(
  阶号 TEXT PRIMARY KEY,
  包号 TEXT NOT NULL,
  进度 INTEGER NOT NULL DEFAULT 0,
  态 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 装册本(
  册行号 TEXT PRIMARY KEY,
  包号 TEXT NOT NULL,
  版本 TEXT NOT NULL,
  态 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 文件账(
  账行号 TEXT PRIMARY KEY,
  路径摘要 TEXT NOT NULL,
  包号 TEXT NOT NULL,
  态 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 回滚楔(
  楔号 TEXT PRIMARY KEY,
  求解号 TEXT NOT NULL,
  结果 TEXT NOT NULL,
  时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 元(
  键 TEXT PRIMARY KEY,
  值 TEXT NOT NULL
);
"""


def 初始化库() -> None:
    con = connect()
    con.executescript(DDL)
    if not con.execute("SELECT 1 FROM 元 WHERE 键='seed'").fetchone():
        con.execute("INSERT INTO 元(键,值) VALUES('seed','1')")
        con.execute("INSERT INTO 元(键,值) VALUES('半截脏','0')")
        con.execute("INSERT INTO 元(键,值) VALUES('序号','0')")
        packs = json.loads((FIX / "预置包.json").read_text(encoding="utf-8"))
        con.execute(
            "INSERT INTO 元(键,值) VALUES('预置包', ?)",
            (json.dumps(packs, ensure_ascii=False),),
        )
        con.commit()
    con.close()
