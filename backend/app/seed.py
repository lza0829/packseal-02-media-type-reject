from __future__ import annotations

import json
import os
from pathlib import Path

from app.db import connect
from app.modules import media_ban_gate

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
  态 TEXT NOT NULL,
  介质码 TEXT NOT NULL DEFAULT '',
  闸世代 TEXT NOT NULL DEFAULT ''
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
CREATE TABLE IF NOT EXISTS 介质闸世代(
  闸世代号 TEXT PRIMARY KEY,
  前缀白名单 TEXT NOT NULL,
  全码白名单 TEXT NOT NULL DEFAULT '[]',
  态 TEXT NOT NULL,
  时 TEXT NOT NULL,
  注 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 媒拒证(
  证号 TEXT PRIMARY KEY,
  包号 TEXT NOT NULL,
  介质码 TEXT NOT NULL,
  前缀 TEXT NOT NULL DEFAULT '',
  闸世代 TEXT NOT NULL,
  错码 TEXT NOT NULL,
  态 TEXT NOT NULL,
  时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 元(
  键 TEXT PRIMARY KEY,
  值 TEXT NOT NULL
);
-- 同包只许一个在推阶（态 解/齐）；真双线程对撞的库内兜底
CREATE UNIQUE INDEX IF NOT EXISTS ux_解包阶_在推
  ON 解包阶(包号) WHERE 态 IN ('解','齐');
CREATE INDEX IF NOT EXISTS ix_媒拒证_包 ON 媒拒证(包号);
"""

# 02 袋自带的两个夹具名：media_ban（非白名单注入）/ media_leak（错码渗透）
介质夹具袋 = ("media_ban", "media_leak")


def _迁移解包阶(con) -> None:
    """旧库补列（CREATE TABLE IF NOT EXISTS 不会改已存在的表）。"""
    cols = {r["name"] for r in con.execute("PRAGMA table_info(解包阶)").fetchall()}
    if "介质码" not in cols:
        con.execute("ALTER TABLE 解包阶 ADD COLUMN 介质码 TEXT NOT NULL DEFAULT ''")
    if "闸世代" not in cols:
        con.execute("ALTER TABLE 解包阶 ADD COLUMN 闸世代 TEXT NOT NULL DEFAULT ''")


def _读夹具文档(袋名: str) -> dict | None:
    p = FIX / f"{袋名}.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def 同步介质包册(con) -> int:
    """把基础预置包与 media_ban/media_leak 夹具的介质码合并进 元.预置包。

    规范夹具按包号权威覆盖介质码；运行期注入的其它包保留。返回包册总数。
    """
    册 = media_ban_gate.读包册(con)
    规范包: list[dict] = []

    基础 = FIX / "预置包.json"
    if 基础.exists():
        for p in json.loads(基础.read_text(encoding="utf-8")):
            规范包.append({k: p.get(k) for k in ("包号", "版本", "依赖", "介质码") if k in p})

    for 袋 in 介质夹具袋:
        doc = _读夹具文档(袋)
        if not doc:
            continue
        for p in doc.get("包", []):
            规范包.append({
                "包号": p["包号"],
                "版本": p.get("版本", "1.0.0"),
                "依赖": p.get("依赖", []),
                "介质码": p.get("介质码", ""),
                "夹具": 袋,
            })

    for p in 规范包:
        号 = p["包号"]
        旧 = 册.get(号, {})
        册[号] = {**旧, **{k: v for k, v in p.items() if v is not None}}
    media_ban_gate.写包册(con, list(册.values()))
    return len(册)


def 确保默认闸世代(con) -> None:
    if con.execute("SELECT COUNT(*) c FROM 介质闸世代").fetchone()["c"] == 0:
        media_ban_gate.建闸世代(
            con, ["USB", "DVD"],
            注="02 介质白名单初版：前缀媒阈 USB/DVD（media_ban/media_leak 在此世代必拒）",
        )


def 初始化库() -> None:
    con = connect()
    try:
        con.executescript(DDL)
        _迁移解包阶(con)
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
        同步介质包册(con)
        确保默认闸世代(con)
        con.commit()
    finally:
        con.close()


def 加载介质袋(袋名: str) -> dict:
    """供 service / 脚本按名读取夹具原文（media_ban / media_leak）。"""
    doc = _读夹具文档(袋名)
    if doc is None:
        raise FileNotFoundError(f"介质夹具不存在：{袋名}（目录 {FIX}）")
    return doc
