# -*- coding: utf-8 -*-
"""
在途串卡对拍（先红后绿）。

红：把题面禁止的三类错账作为对拍输入/变异库，证明预言机先判红：
  RED-1 无 media 过滤的串卡视图（切到副卡却拿回主卡逻5）
  RED-2 主卡逻5行被重贴 media_id=2（改写成副卡的账）
  RED-3 主卡逻5行被删（切回后错位无故消失）—— 变异库 + 真实 uvicorn 端到端
绿：复制主场景归档库，起真实服务，按 主→副→主 逐卡把实时 /在途 与归属台账对拍。

产物：evidence/duipai/duipai_result.json 与 对拍报告.md
退出码 0 仅当『红样全部被检出 且 绿样全部通过』（对拍器本身可信 + 实现正确）。
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import oracle
from serverkit import EVID, Recorder, Server, copy_db, db_snapshot, free_port, now_iso, write_json, write_text

DUIP = EVID / "duipai"
MAIN_DB = EVID / "main" / "main.db"
LEDGER = EVID / "main" / "ownership_ledger.json"
RECORD = EVID / "record.json"


def load_ledger() -> list[dict]:
    return json.loads(LEDGER.read_text(encoding="utf-8"))


def red_static(ledger: list[dict]) -> list[dict]:
    samples = oracle.red_samples(ledger, MAIN_DB)
    out = []
    for s in samples:
        detected = (not s["verdict_ok"]) and len(s["findings"]) > 0
        out.append({**s, "红样被检出": detected})
        print(f"\n=== {s['id']} ===")
        print(s["report"])
        print(f"--> 对拍判红: {detected}")
    write_json(DUIP / "red-static.json", samples)
    return out


def red_server_lost(ledger: list[dict], l5_map_id: int) -> dict:
    """变异库删除主卡逻5错位行，起真实服务，切回主卡读在途，对拍必须红。"""
    mut_db = DUIP / "red_lost.db"
    copy_db(MAIN_DB, mut_db)
    con = sqlite3.connect(str(mut_db))
    try:
        cur = con.execute("DELETE FROM map_rows WHERE id=? AND media_id=1 AND lba=5",
                          (l5_map_id,))
        deleted = cur.rowcount
        con.commit()
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        con.close()
    print(f"\n=== RED-4 端到端：变异库删除主卡逻5 map_rows.id={l5_map_id}（删除 {deleted} 行）===")
    port = free_port(12724)
    srv = Server(mut_db, port, "duipai-red-lost")
    srv.start(fresh=False)
    rec = Recorder(srv, DUIP)
    try:
        cur_name = rec.current_name()
        r, _ = rec.inflight("RED4-变异库主卡在途", snap="red4_lost_主卡在途")
        rows = r.json()
        v = oracle.check_view(active_media_id=1, active_name="主存卡",
                               inflight_rows=rows, ledger=ledger)
        result = {"id": "RED-4-端到端切回丢失", "deleted_map_id": l5_map_id,
                  "current_name": cur_name, "inflight": rows,
                  "findings": [f.as_dict() for f in v.findings],
                  "report": v.report(), "红样被检出": (not v.ok)}
        write_json(DUIP / "red-server-lost.json", result)
        print(v.report())
        print(f"--> 对拍判红: {result['红样被检出']}")
        return result
    finally:
        rec.close()
        srv.stop()


def green_walk(ledger: list[dict]) -> dict:
    """复制归档主库起真实服务，完整走 主→副→主，逐视图对台账。"""
    green_db = DUIP / "green.db"
    copy_db(MAIN_DB, green_db)
    port = free_port(12725)
    srv = Server(green_db, port, "duipai-green")
    srv.start(fresh=False)
    rec = Recorder(srv, DUIP)
    walk = []
    try:
        cur = rec.current_name()
        r, _ = rec.inflight("GREEN-主卡初始", snap="green1_主卡在途")
        v1 = oracle.check_view(active_media_id=1, active_name=cur, inflight_rows=r.json(), ledger=ledger)
        walk.append({"step": "拉起后当前=主存卡", "current": cur, "inflight": r.json(),
                     "ok": v1.ok, "report": v1.report()})
        print("\n=== GREEN 对拍逐卡 ===")
        print(v1.report())

        r, _ = rec.post("GREEN-切副", "/介质/切换", {"media_id": 2})
        cur = rec.current_name()
        r, _ = rec.inflight("GREEN-副卡", snap="green2_副卡在途")
        v2 = oracle.check_view(active_media_id=2, active_name=cur, inflight_rows=r.json(), ledger=ledger)
        walk.append({"step": "切到副卡当下", "current": cur, "inflight": r.json(),
                     "ok": v2.ok, "report": v2.report()})
        print(v2.report())

        r, _ = rec.post("GREEN-切主", "/介质/切换", {"media_id": 1})
        cur = rec.current_name()
        r, _ = rec.inflight("GREEN-切回主", snap="green3_切回主卡在途")
        v3 = oracle.check_view(active_media_id=1, active_name=cur, inflight_rows=r.json(), ledger=ledger)
        walk.append({"step": "切回主卡", "current": cur, "inflight": r.json(),
                     "ok": v3.ok, "report": v3.report()})
        print(v3.report())

        snap = db_snapshot(green_db)
        part = oracle.check_db_partition(snap, ledger)
        part_ok = part == []
        print(f"存储层分区对拍: {'GREEN' if part_ok else 'RED'} "
              f"({len(part)} findings)")
        result = {"id": "GREEN-真实服务逐卡对拍", "walk": walk,
                  "db_partition_ok": part_ok,
                  "db_findings": [f.as_dict() for f in part],
                  "all_ok": all(w["ok"] for w in walk) and part_ok}
        write_json(DUIP / "green-walk.json", result)
        return result
    finally:
        rec.close()
        srv.stop()


def write_report(reds: list[dict], red_server: dict, green: dict) -> None:
    red_all = all(r["红样被检出"] for r in reds) and red_server["红样被检出"]
    green_all = green["all_ok"]
    lines = []
    lines.append("# 在途串卡对拍报告 · 切卡错位逻辑5\n")
    lines.append(f"- 生成时间（UTC）：{now_iso()}")
    lines.append("- 对拍口径：错位行按 `media_id` 归属制造卡并归档为归属台账 "
                 "`evidence/main/ownership_ledger.json`；实时 `/api/在途` 与台账逐字段 "
                 "`(id, media_id, lba, phys_no, generation, align)` 集合比对。")
    lines.append("- 策略裁定：**听原卡**——错位只属于制造它的主存卡；切到副卡时副卡在途必须为空，"
                 "切回主卡逻辑号5错位必须原样仍在。\n")
    lines.append("## 一、先红：故障注入必须全部被对拍检出\n")
    lines.append("| 红样 | 注入的错账 | 对拍结果 | 检出要点 |")
    lines.append("|---|---|---|---|")
    for r in reds + [red_server]:
        kinds = "；".join(sorted({f["kind"] for f in r["findings"]})) or "（无）"
        detail = (r["findings"][0]["detail"] if r["findings"] else "")
        lines.append(f"| {r['id']} | {r.get('注入说明', r['id'])} | "
                     f"{'🔴 判红/已检出' if r['红样被检出'] else '⚠️ 未检出'} | {kinds}：{detail[:90]} |")
    lines.append("")
    for r in reds + [red_server]:
        lines.append(f"### {r['id']}")
        lines.append("```")
        lines.append(r["report"])
        lines.append("```")
    lines.append(f"**红样汇总：{'全部判红（对拍器对三类题面错账均有反应）' if red_all else '存在红样未检出！'}**\n")
    lines.append("## 二、后绿：真实实现逐卡对拍\n")
    for w in green["walk"]:
        lines.append(f"### {w['step']}（当前卡={w['current']}）")
        lines.append("```")
        lines.append(w["report"])
        lines.append("```")
    lines.append(f"存储层分区对拍：{'GREEN —— 全库错位行=台账 L5(主卡逻5→物13) + L3(副卡逻3→物8)，无覆盖/多余/悬空' if green['db_partition_ok'] else 'RED'}")
    lines.append("")
    lines.append(f"**绿样汇总：{'全部 GREEN —— 真实切换实现满足听原卡口径，无串卡/丢失/冒名' if green_all else '存在 RED！'}**\n")
    lines.append("## 三、结论\n")
    if red_all and green_all:
        lines.append("对拍器先在四类注入错账上全部变红（证明对拍有咬合力），"
                     "再对真实服务的 主→副→主 全程逐卡对拍全部变绿。"
                     "题面禁止的三种错账——主卡错位切走后丢失、副卡冒出同逻辑号5冒充、"
                     "切回后错位无故消失——在本实现中均未发生。")
    else:
        lines.append("⚠️ 对拍结果不满足预期，需复查。")
    write_text(DUIP / "对拍报告.md", "\n".join(lines))
    write_json(DUIP / "duipai_result.json",
              {"run_at": now_iso(), "red_all_detected": red_all, "green_all_pass": green_all,
               "reds": [{k: r[k] for k in ("id", "红样被检出", "report", "findings")} for r in reds],
               "red_server": {k: red_server[k] for k in ("id", "红样被检出", "report", "findings")},
               "green": green})


def main() -> int:
    DUIP.mkdir(parents=True, exist_ok=True)
    ledger = load_ledger()
    l5 = next(e for e in ledger if e["key"] == "L5")
    reds = red_static(ledger)
    red_server = red_server_lost(ledger, l5["row"]["id"])
    green = green_walk(ledger)
    # 给红样补注入说明
    inject_desc = {
        "RED-1-无过滤串卡": "把 /在途 换成无 media_id 过滤的全量错位查询（切到副卡当下拿回主卡逻5）",
        "RED-2-改写冒名": "把主卡逻5行 media_id 重贴为 2，冒充副卡逻辑号账",
        "RED-3-切回丢失": "从视图集合中删除主卡逻5行（切走后丢失、切回不见）",
        "RED-4-端到端切回丢失": "变异库物理删除 map_rows 逻5行后起真实服务",
    }
    for r in reds:
        r["注入说明"] = inject_desc.get(r["id"], r["id"])
    red_server["注入说明"] = inject_desc[red_server["id"]]
    write_report(reds, red_server, green)
    result = json.loads((DUIP / "duipai_result.json").read_text(encoding="utf-8"))
    ok = result["red_all_detected"] and result["green_all_pass"]
    print(f"\n对拍总判定: {'OK（先红后绿成立）' if ok else 'FAILED'}")
    print(f"报告: {DUIP / '对拍报告.md'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
