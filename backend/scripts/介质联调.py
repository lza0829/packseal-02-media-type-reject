#!/usr/bin/env python3
"""scripts/介质联调.py —— 对运行中的后端做 02 介质闸全链路联调（HTTP）。

顺序（与题面联调单一致）：
  非白名单拒解(看红/读媒拒证) → 白名单可解(包甲全链绿) →
  砍半回空(由拒解响应与列表核对) → 无证再推红(由 pytest/半写脚本覆盖，此处核装核对) →
  换白名单复测(拨新媒阈世代，禁软盘转绿) → 导出介质闸世代。
每一步同屏打印 媒阈号 + 包号。需要先启动：
  cd backend && .venv/bin/uvicorn app.main:app --port 12920
可用环境变量 PACKSEAL_URL 改地址。
"""
from __future__ import annotations

import json
import os
import sys
import time

import httpx

BASE = os.environ.get("PACKSEAL_URL", "http://127.0.0.1:12920").rstrip("/")
失败: list[str] = []


def 步(ok: bool, msg: str) -> None:
    print(("  ✓ " if ok else "  ✗ ") + msg)
    if not ok:
        失败.append(msg)


def main() -> int:
    print(f"介质联调目标：{BASE}")
    for _ in range(30):
        try:
            httpx.get(f"{BASE}/api/情概况", timeout=2)
            break
        except Exception:
            time.sleep(1)
    else:
        print("后端未就绪，请先启动 uvicorn。")
        return 2

    c = httpx.Client(base_url=BASE, timeout=10)

    def post(path, body=None):
        return c.post(path, json=body) if body is not None else c.post(path)

    print("\n[0] 清场归零 + 导出初始介质闸世代")
    post("/api/清场归零")
    gen0 = c.get("/api/介质闸/世代").json()
    print("  初始世代：", [(g["闸世代号"], json.loads(g["前缀白名单"])) for g in gen0["世代"]])
    步(gen0["当前"]["闸世代号"] == "媒阈-0001", "当前媒阈号=媒阈-0001（USB/DVD）")

    print("\n[1] 非白名单拒解：塞 media_ban 包禁软盘 → 诱导推进看红")
    r = post("/api/介质/塞匣", {"包号": "包禁软盘"})
    步(r.status_code == 200 and r.json().get("ok"), f"塞匣成功：{r.json().get('求解号')}")
    pr = post("/api/推进解包", {"包号": "包禁软盘"})
    步(pr.status_code == 409, f"推进返回 409（实际 {pr.status_code}）")
    j = pr.json()
    print("  红单：错码=", j["错码"], "| 包号=", j["包号"], "| 介质码=", j["介质码"],
          "| 媒阈号=", j["闸世代"], "| 证号=", j["媒拒证"]["证号"])
    步(j["错码"] == "非白名单介质", "败方错码钉死=非白名单介质")
    步(j["闸世代"] == "媒阈-0001" and j["包号"] == "包禁软盘", "媒阈号与包号同屏且同刻")
    证号 = j["媒拒证"]["证号"]

    print("\n[2] 读媒拒证（按包号 + 三元组核）")
    lst = c.get("/api/媒拒证", params={"包号": "包禁软盘"}).json()
    步(lst["总数"] == 1 and lst["行"][0]["证号"] == 证号, "媒拒证簿可读且证号一致")
    k = c.get("/api/装核对").json()
    row = next(x for x in k["介质行"] if x["包号"] == "包禁软盘")
    print("  装核对行：", {k2: row[k2] for k2 in ("包号", "媒拒证有无", "证号", "介质码", "阶态", "闸世代", "灯")})
    步(row["媒拒证有无"] == "有" and row["阶态"] == "空" and row["灯"] == "红",
       "装核对列：有证 / 阶空（砍半回空）/ 红灯")
    阶 = c.get("/api/列表/解包阶").json()
    步(not any(x["包号"] == "包禁软盘" for x in 阶), "解包阶表无包禁软盘残留（砍半回空）")

    print("\n[3] 白名单正例可解：包甲全链绿")
    post("/api/清场归零")
    post("/api/求解一撮", {"目标包": "包甲"})
    post("/api/落入暂存")
    ok_push = post("/api/推进解包")
    步(ok_push.status_code == 200 and ok_push.json()["ok"], "包甲/包乙推进成功")
    步(post("/api/提交装册").json().get("ok") is True, "提交装册成功")
    k2 = c.get("/api/装核对").json()
    print("  装核对：", k2["核对位"], "介质灯=", k2["介质灯"], "媒阈号=", k2["媒阈号"])
    步(k2["核对位"] == "通过" and k2["介质灯"] == "绿", "白名单正例装核对通过、介质灯绿")
    for x in k2["介质行"]:
        print(f"    同屏 {x['闸世代']} ↔ {x['包号']}  {x['介质码']}  灯={x['灯']}  阶={x['阶态']}")

    print("\n[4] 换白名单复测：拨新世代纳 FLOP，包禁软盘转绿")
    post("/api/清场归零")
    post("/api/介质/塞匣", {"包号": "包禁软盘"})  # 重新塞匣（清场后）
    pr1 = post("/api/推进解包", {"包号": "包禁软盘"})
    步(pr1.status_code == 409 and pr1.json()["错码"] == "非白名单介质", "换阈前仍拒（红）")
    sw = post("/api/介质闸/换白名单", {"前缀": ["USB", "DVD", "FLOP"], "注": "联调换白名单纳 FLOP"})
    新号 = sw.json()["世代"]["闸世代号"]
    print("  换白名单：新媒阈号=", 新号, "前缀=", sw.json()["世代"]["前缀白名单"])
    步(新号 == "媒阈-0002", "闸世代推进到 媒阈-0002")
    pr2 = post("/api/推进解包", {"包号": "包禁软盘"})
    步(pr2.status_code == 200 and pr2.json()["ok"], "换阈后复测推进成功（绿）")
    k3 = c.get("/api/装核对").json()
    row3 = next(x for x in k3["介质行"] if x["包号"] == "包禁软盘")
    print("  复测行：", {k2: row3[k2] for k2 in ("包号", "媒拒证有无", "介质码", "阶态", "闸世代", "灯")})
    步(row3["灯"] == "绿" and row3["阶态"] == "齐(100)" and row3["闸世代"] == "媒阈-0002",
       "换白名单后同包在新媒阈号下绿解")

    print("\n[5] 导出介质闸世代（世代轴 + 全部媒拒证）")
    gen = c.get("/api/介质闸/世代").json()
    print("  世代轴导出：")
    for g in gen["世代"]:
        print(f"    {g['闸世代号']}  前缀={json.loads(g['前缀白名单'])}  时={g['时']}  注={g['注']}")
    步([g["闸世代号"] for g in gen["世代"]] == ["媒阈-0001", "媒阈-0002"], "导出含两个世代")
    证簿 = c.get("/api/媒拒证").json()
    print("  媒拒证簿：", [(x["证号"], x["包号"], x["介质码"], x["错码"], x["闸世代"]) for x in 证簿["行"]])

    print("\n[6] 错码介质（media_leak）抽样：HTTP 全 409")
    for 包, 码, 码位 in [("包漏错校", "USB-0001-0", "错码介质"), ("包漏擦边", "USBX-0001-3", "非白名单介质")]:
        post("/api/清场归零")
        post("/api/介质/塞匣", {"包号": 包})
        rr = post("/api/推进解包", {"包号": 包})
        ok = rr.status_code == 409 and rr.json()["错码"] == 码位
        步(ok, f"{包} {码} 拒码={码位}（HTTP {rr.status_code}）")

    print("\n" + "=" * 64)
    if 失败:
        print(f"介质联调：FAIL（{len(失败)} 项）")
        for m in 失败:
            print("  - " + m)
        return 1
    print("介质联调：PASS —— 拒解→白名单可解→砍半回空→换阈复测转绿→世代导出，媒阈号与包号全程同屏。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
