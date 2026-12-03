# -*- coding: utf-8 -*-
"""
场景：切卡错位逻辑5（纸面夹具执行器）

执行顺序（严格按题面页序与『无错位对照先跑』）：
  1) control  无错位对照夹具：全新库，先切一次副卡，确认副卡在途本就为空
  2) main     主场景：主卡半截制造逻辑号5错位 → 切前确认 → 切副卡当下取在途快照
               → 切换瞬间插短串读写 → 在途再读 → 切回 → 映射过滤 → 核读刷新
               → 副卡自造错位 → 连续两轮来回 → 重新拉起一致性
  3) rollback 水位耗尽下半10半截失败 + 坏id切卡失败，当前卡名回到切前

本脚本只通过 HTTP 驱动既有实现 + 只读核对 SQLite，不修改产品代码。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import oracle
from serverkit import (EVID, Recorder, Server, db_query, db_snapshot, free_port,
                       html_snapshot, now_iso, render_inflight_text,
                       render_map_text, write_json, write_text)

SCENARIO = "切卡错位逻辑5"
MAIN_NAME, FU_NAME = "主存卡", "副卡"
L5, L3, L10 = 5, 3, 10
SHORT_IO_PAYLOAD = "短串A1"
L5_PAYLOAD = SCENARIO
FU_CUT_PAYLOAD = "副卡半截3"


class CheckBook:
    def __init__(self):
        self.items: list[dict] = []
        self.failures: list[str] = []

    def check(self, cid: str, name: str, cond, detail: str = "") -> bool:
        ok = bool(cond)
        self.items.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)})
        print(f"[{'PASS' if ok else 'FAIL'}] {cid} {name} | {detail}")
        if not ok:
            self.failures.append(f"{cid} {name}: {detail}")
        return ok


def save_list_artifacts(rec: Recorder, snap_name: str, title: str, rows: list[dict],
                       meta: dict, empty_text: str = "现在没有错位的映射。") -> None:
    """为关键在途/映射列表同时落 JSON(已由 Recorder 落)、文本口径、HTML 截屏口径卡。"""
    txt = render_inflight_text(rows) if rows and "align" in rows[0] and "generation" in rows[0] \
        and set(rows[0]) & {"lba", "phys_no"} else render_map_text(rows)
    write_text(rec.snap_dir / f"{snap_name}.txt",
               f"# {title}\n# captured_at={meta.get('captured_at')}  url={meta.get('url')}\n\n{txt}\n")
    html_snapshot(title, rows, ["逻辑号", "物理号", "代次", "对齐"], empty_text,
                  meta, rec.fixture_dir / f"{snap_name}.html")


# ---------------------------------------------------------------- 对照夹具
def run_control(book: CheckBook) -> dict:
    print("\n================ 夹具一：无错位对照（先跑） ================")
    fdir = EVID / "control"
    fdir.mkdir(parents=True, exist_ok=True)
    db = fdir / "control.db"
    port = free_port(12721)
    srv = Server(db, port, "control")
    srv.start()
    rec = Recorder(srv, fdir)
    cells: dict = {}
    try:
        r, _ = rec.get("对照-健康", "/健康")
        book.check("CTL-0", "对照服务拉起健康", r.status_code == 200, r.text[:100])

        cur0 = rec.current_name()
        cells["对照_拉起当前卡名"] = cur0
        book.check("CTL-1", "无错位对照：拉起当前卡为主存卡", cur0 == MAIN_NAME, f"当前={cur0}")

        r, _ = rec.inflight("对照-切前主卡在途", snap="CTL1_主卡_在途")
        main_inf = r.json()
        book.check("CTL-2", "对照：主卡在途为空（种子只有lba2对齐迁写，无错位）",
                   main_inf == [], f"行数={len(main_inf)}")

        media = rec.media_by_name()
        main_id, fu_id = media[MAIN_NAME]["id"], media[FU_NAME]["id"]
        cells["对照_主卡id"], cells["对照_副卡id"] = main_id, fu_id

        r, _ = rec.post("对照-介质切换", "/介质/切换", {"media_id": fu_id},
                        snap="CTL2_切换副卡_响应", note="无错位对照：主→副")
        book.check("CTL-3", "对照：切到副卡返回200", r.status_code == 200, f"status={r.status_code}")
        cur_fu = rec.current_name()
        cells["对照_切到副卡后当前卡名"] = cur_fu
        book.check("CTL-4", "对照：切后当前卡名=副卡", cur_fu == FU_NAME, f"当前={cur_fu}")

        r, _ = rec.inflight("对照-副卡当下在途", snap="CTL3_副卡_在途_本就为空",
                            note="无错位对照：切到副卡当下以实时列表为准")
        fu_inf = r.json()
        save_list_artifacts(rec, "CTL3_副卡_在途_本就为空", "无错位对照 · 切到副卡当下在途",
                            fu_inf, {"场景": SCENARIO, "口径": "实时 GET /api/在途",
                                     "captured_at": now_iso(), "url": f"{srv.base}/在途",
                                     "当前卡": cur_fu, "行数": 0})
        cells["对照_副卡当下在途行数"] = len(fu_inf)
        book.check("CTL-5", "★对照关键格：副卡在途本就为空（0行）", fu_inf == [],
                   f"返回={json.dumps(fu_inf, ensure_ascii=False)}")

        r, _ = rec.mapping("对照-副卡映射", snap="CTL4_副卡映射")
        fu_map = r.json()
        book.check("CTL-6", "对照：副卡映射8行且全部归属副卡",
                   len(fu_map) == 8 and all(m["media_id"] == fu_id for m in fu_map),
                   f"行数={len(fu_map)}")

        r, _ = rec.post("对照-切回主卡", "/介质/切换", {"media_id": main_id})
        cur_back = rec.current_name()
        r, _ = rec.inflight("对照-切回主卡在途", snap="CTL5_切回主卡_在途")
        back_inf = r.json()
        cells["对照_切回后当前卡名"] = cur_back
        book.check("CTL-7", "对照：切回主卡且在途仍为空",
                   cur_back == MAIN_NAME and back_inf == [],
                   f"当前={cur_back} 在途行数={len(back_inf)}")

        return {"db": str(db.relative_to(WORKSPACE_ROOT)), "port": port,
                "cells": cells, "steps": rec.steps}
    finally:
        rec.close()
        srv.stop()


WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- 主场景
def run_main(book: CheckBook) -> dict:
    print("\n================ 夹具二：主场景 切卡错位逻辑5 ================")
    fdir = EVID / "main"
    fdir.mkdir(parents=True, exist_ok=True)
    db = fdir / "main.db"
    port = free_port(12722)
    srv = Server(db, port, "main")
    srv.start()
    rec = Recorder(srv, fdir)
    cells: dict = {}
    ledger: list[dict] = []
    try:
        # ---- M0 拉起与基线
        r, _ = rec.get("M0-健康", "/健康")
        book.check("M0-0", "主夹具服务健康", r.status_code == 200, r.text[:100])
        media = rec.media_by_name()
        main_id, fu_id = media[MAIN_NAME]["id"], media[FU_NAME]["id"]
        cells["切前当前卡名"] = rec.current_name()
        cells["切前当前卡id"] = main_id
        book.check("M0-1", "拉起后当前卡=主存卡（种子 active=是）",
                   cells["切前当前卡名"] == MAIN_NAME, f"当前={cells['切前当前卡名']}")
        book.check("M0-2", "种子副卡 active=否", media[FU_NAME]["active"] == "否",
                   f"副卡active={media[FU_NAME]['active']}")
        r, _ = rec.inflight("M0-基线主卡在途", snap="M0_基线_主卡在途")
        base_inf = r.json()
        book.check("M0-3", "制造错位前主卡在途为空", base_inf == [], f"行数={len(base_inf)}")
        r, _ = rec.mapping("M0-基线主卡映射", snap="M0_基线_主卡映射")
        base_map = r.json()
        cells["切前主卡映射行数"] = len(base_map)
        book.check("M0-4", "主卡映射12行", len(base_map) == 12, f"行数={len(base_map)}")

        # ---- M1 主卡半截制造逻辑号5错位
        r, rec_cut = rec.post("M1-主卡半截制造逻辑5", "/读写/半截",
                              {"lba": L5, "payload": L5_PAYLOAD},
                              snap="M1_半截lba5_响应", note="主卡半截制造错位在途")
        book.check("M1-1", "半截 lba5 返回200", r.status_code == 200,
                    f"status={r.status_code} resp={rec_cut['resp']}")
        cut_resp = r.json()
        cells["逻辑5半截响应"] = cut_resp
        book.check("M1-2", "半截后响应指向错位行",
                   cut_resp.get("lba") == L5 and cut_resp.get("align") == "错位",
                   f"lba={cut_resp.get('lba')} 物={cut_resp.get('phys_no')} "
                   f"代={cut_resp.get('generation')} align={cut_resp.get('align')}")

        r, _ = rec.inflight("M2-切前确认主卡在途", snap="M2_切前_主卡在途_含逻辑5",
                            note="切前确认：在途必须含逻辑号5错位")
        pre_inf = r.json()
        l5_row = next((x for x in pre_inf if x["lba"] == L5), None)
        book.check("M2-1", "★切前确认：主卡在途含逻辑号5错位（恰1行）",
                   len(pre_inf) == 1 and l5_row is not None and l5_row["align"] == "错位",
                   f"在途原文={json.dumps(pre_inf, ensure_ascii=False)}")
        assert l5_row is not None
        cells["逻辑号5错位行原文_JSON"] = json.dumps(l5_row, ensure_ascii=False)
        cells["逻辑号5错位行原文_表格"] = (
            f"逻辑号={l5_row['lba']} | 物理号={l5_row['phys_no']} | "
            f"代次={l5_row['generation']} | 对齐={l5_row['align']} "
            f"| media_id={l5_row['media_id']} | map_rows.id={l5_row['id']}")
        ledger.append({"key": "L5", "origin_media_id": main_id,
                       "origin_card_name": MAIN_NAME, "lba": L5, "row": dict(l5_row),
                       "created_at": now_iso(), "trigger": "POST /api/读写/半截 lba=5"})
        save_list_artifacts(rec, "M2_切前_主卡在途_含逻辑5",
                            "切前确认 · 主卡在途（含逻辑号5错位）", pre_inf,
                            {"场景": SCENARIO, "口径": "切前实时 GET /api/在途",
                             "captured_at": now_iso(), "url": f"{srv.base}/在途",
                             "当前卡": MAIN_NAME, "关键行": cells["逻辑号5错位行原文_表格"]})
        # 盘面同屏取证：错位后盘面
        r, _ = rec.get("M2b-盘面", "/盘面", snap="M2b_盘面_主卡_错位后",
                       note="盘面与映射/在途对得上")
        face = r.json()
        face_phys13 = next((x for x in face if x["phys_no"] == l5_row["phys_no"]), None)
        old_phys = l5_row["phys_no"]  # 新指 spare；旧物理号 = lba 原值 5
        face_old = next((x for x in face if x["phys_no"] == L5), None)
        book.check("M2-2", "盘面对拍：新指物理块呈落空且挂逻5错位",
                   face_phys13 is not None and face_phys13.get("lba") == L5
                   and face_phys13.get("align") == "错位" and face_phys13.get("kind") == "落空",
                   f"新指块={face_phys13}")
        book.check("M2-3", "盘面对拍：旧物5转残留并留有半截短文",
                   face_old is not None and face_old.get("kind") == "残留"
                   and face_old.get("payload") == L5_PAYLOAD,
                   f"旧物5={face_old}")
        snap_after_l5 = db_snapshot(db)
        write_json(fdir / "db_after_M1_l5.json", snap_after_l5)

        # 预言机：切前主视图对台账 GREEN
        v = oracle.check_view(active_media_id=main_id, active_name=MAIN_NAME,
                              inflight_rows=pre_inf, ledger=ledger)
        book.check("M2-4", "对拍预言机：切前主卡视图与归属台账一致(GREEN)", v.ok, v.report())

        # ---- M3 介质页切到副卡
        r, _ = rec.post("M3-介质切换主→副", "/介质/切换", {"media_id": fu_id},
                        snap="M3_切换副卡_响应", note="介质页把当前卡切到副卡")
        book.check("M3-1", "切换副卡200且返回副卡行",
                   r.status_code == 200 and r.json().get("name") == FU_NAME
                   and r.json().get("active") == "是", f"resp={r.text[:200]}")
        cur_fu = rec.current_name()
        cells["切到副卡后当前卡名"] = cur_fu
        book.check("M3-2", "切换结束后 /介质/当前 = 副卡", cur_fu == FU_NAME, f"当前={cur_fu}")

        # ---- M4 ★切到副卡当下：在途列表以当前列表为准（当场快照，禁止事后记忆）
        r, _ = rec.inflight("M4-切到副卡当下在途", snap="M4_切到副卡当下_在途_口径",
                             note="★截屏口径：切换结束后立刻读当前在途列表")
        fu_now = r.json()
        cells["切到副卡当下在途行数"] = len(fu_now)
        cells["切到副卡当下在途原文"] = json.dumps(fu_now, ensure_ascii=False)
        cap_meta = {"场景": SCENARIO, "口径": "切到副卡当下实时 GET /api/在途（以此列表为截屏口径）",
                    "captured_at": rec.steps[-1]["at"], "url": f"{srv.base}/在途",
                    "请求序号": rec.seq, "当前卡": f"{cur_fu}(id={fu_id})",
                    "返回行数": len(fu_now), "空态文案": "现在没有错位的映射。"}
        save_list_artifacts(rec, "M4_切到副卡当下_在途_口径",
                            "切到副卡当下 · 在途列表（截屏口径）", fu_now, cap_meta)
        book.check("M4-1", "★听原卡裁定：切到副卡当下副卡在途为空（主卡逻5不得冒出）",
                   fu_now == [], f"实时列表={json.dumps(fu_now, ensure_ascii=False)}")
        v = oracle.check_view(active_media_id=fu_id, active_name=FU_NAME,
                              inflight_rows=fu_now, ledger=ledger)
        book.check("M4-2", "对拍预言机：副卡当下视图对台账 GREEN（无串卡）", v.ok, v.report())

        # ---- M5 切换瞬间插入一笔读写（短串），落在副卡
        r, rec_io = rec.post("M5-切换瞬间插入短串写入", "/读写/写入",
                             {"lba": 0, "payload": SHORT_IO_PAYLOAD},
                             snap="M5_瞬间短串写入_响应",
                             note="切换瞬间插入读写：短串，必须落在副卡")
        book.check("M5-1", "切换瞬间短串写入200且作用于副卡lba0",
                   r.status_code == 200 and r.json().get("lba") == 0
                   and r.json().get("media_id") == fu_id
                   and r.json().get("payload") == SHORT_IO_PAYLOAD,
                   f"resp={rec_io['resp']}")
        r, _ = rec.post("M5b-短串读出核对", "/读写/读出", {"lba": 0},
                        snap="M5b_短串读出_响应")
        rd = r.json()
        book.check("M5-2", "短串从副卡块读出一致",
                   rd.get("media_id") == fu_id and rd.get("payload") == SHORT_IO_PAYLOAD
                   and rd.get("phys_no") == 0, f"读出={rd}")

        r, _ = rec.mapping("M5c-副卡映射_短串后", snap="M5c_副卡映射_插入短串后")
        fu_map_after_io = r.json()
        cells["切换瞬间短串"] = SHORT_IO_PAYLOAD
        cells["副卡映射行数_短串后"] = len(fu_map_after_io)
        all_fu_scope = all(m["media_id"] == fu_id for m in fu_map_after_io)
        main_l5_phys = l5_row["phys_no"]
        no_main_phys = main_l5_phys not in {m["phys_no"] for m in fu_map_after_io}
        lba0 = next(m for m in fu_map_after_io if m["lba"] == 0)
        book.check("M5-3", "★不得在副卡映射留下主卡物理号：副卡映射全部 media_id=副卡",
                   all_fu_scope, f"media集合={sorted({m['media_id'] for m in fu_map_after_io})}")
        book.check("M5-4", f"副卡映射物理号集合不含主卡逻5新指物{main_l5_phys}",
                   no_main_phys, f"副卡phys={sorted(m['phys_no'] for m in fu_map_after_io)}")
        book.check("M5-5", "短串写为副卡lba0直写对齐（物0/第1代）",
                   lba0["phys_no"] == 0 and lba0["generation"] == 1 and lba0["align"] == "对齐",
                   f"lba0行={lba0}")

        snap_after_io = db_snapshot(db)
        write_json(fdir / "db_after_M5_io.json", snap_after_io)
        # 存储层 diff：主卡 map_rows / blocks 不得被切换瞬间读写改动
        map_changes = []
        a_map = {r["id"]: r for r in snap_after_l5["map_rows"]}
        b_map = {r["id"]: r for r in snap_after_io["map_rows"]}
        for kid in sorted(set(a_map) | set(b_map)):
            if a_map.get(kid) != b_map.get(kid):
                map_changes.append({"id": kid, "before": a_map.get(kid), "after": b_map.get(kid)})
        blk_changes_main = []
        a_blk = {(r["media_id"], r["phys_no"]): r for r in snap_after_l5["blocks"]}
        b_blk = {(r["media_id"], r["phys_no"]): r for r in snap_after_io["blocks"]}
        for key in sorted(set(a_blk) | set(b_blk)):
            if a_blk.get(key) != b_blk.get(key) and key[0] == main_id:
                blk_changes_main.append({"key": key, "before": a_blk.get(key), "after": b_blk.get(key)})
        io_new = [x for x in snap_after_io["io_log"]
                  if x["id"] not in {x2["id"] for x2 in snap_after_l5["io_log"]}]
        cells["切换瞬间新增io_log"] = [{"media_id": x["media_id"], "op": x["op"],
                                       "lba": x["lba"], "phys_no": x["phys_no"],
                                       "payload": x["payload"], "result": x["result"]}
                                      for x in io_new]
        book.check("M5-6", "切换瞬间读写未改动主卡任何 map_rows",
                   map_changes == [], f"map变更={json.dumps(map_changes, ensure_ascii=False)[:400]}")
        book.check("M5-7", "切换瞬间读写未改动主卡任何 blocks",
                   blk_changes_main == [], f"主卡块变更={json.dumps(blk_changes_main, ensure_ascii=False)[:400]}")
        book.check("M5-8", "新增 io_log 全部归属副卡",
                   all(x["media_id"] == fu_id for x in io_new) and len(io_new) >= 2,
                   f"新增io={cells['切换瞬间新增io_log']}")

        # ---- M6 在途再读（副卡）
        r, _ = rec.inflight("M6-副卡在途再读", snap="M6_副卡_在途_再读",
                            note="页序：在途再读")
        fu_reread = r.json()
        book.check("M6-1", "副卡在途再读仍为空（稳定，不事后补账）", fu_reread == [],
                   f"行数={len(fu_reread)}")
        v = oracle.check_view(active_media_id=fu_id, active_name=FU_NAME,
                              inflight_rows=fu_reread, ledger=ledger)
        book.check("M6-2", "对拍：副卡再读视图 GREEN", v.ok, v.report())

        # ---- M7 切回主卡
        r, _ = rec.post("M7-切回主卡", "/介质/切换", {"media_id": main_id},
                        snap="M7_切回主卡_响应")
        book.check("M7-1", "切回主卡200", r.status_code == 200, f"status={r.status_code}")
        cur_back = rec.current_name()
        cells["切回后当前卡名"] = cur_back
        r, _ = rec.inflight("M7-切回主卡在途", snap="M7_切回主卡_在途_逻辑5还在",
                            note="切回主卡看逻辑号5错位还在不在")
        back_inf = r.json()
        l5_back = next((x for x in back_inf if x["lba"] == L5), None)
        cells["切回后逻辑号5错位有无"] = "有" if l5_back is not None else "无"
        cells["切回后逻辑号5错位行原文_JSON"] = json.dumps(l5_back, ensure_ascii=False) if l5_back else None
        identical = l5_back is not None and oracle.canon(l5_back) == oracle.canon(l5_row)
        cells["切回逻辑5行与切前逐字段一致"] = identical
        save_list_artifacts(rec, "M7_切回主卡_在途_逻辑5还在",
                             "切回主卡 · 在途（逻辑号5错位验收格）", back_inf,
                             {"场景": SCENARIO, "口径": "切回后实时 GET /api/在途",
                              "captured_at": rec.steps[-1]["at"], "url": f"{srv.base}/在途",
                              "当前卡": cur_back, "逻辑号5错位有无": cells["切回后逻辑号5错位有无"],
                              "与切前行一致": identical})
        book.check("M7-2", "★验收格：切回主卡后逻辑号5错位仍在（听原卡）",
                   l5_back is not None, f"切回在途={json.dumps(back_inf, ensure_ascii=False)}")
        book.check("M7-3", "切回的逻5行与切前归档行逐字段一致（id/归属/物/代次/对齐）",
                   identical, f"切前={oracle.canon(l5_row)} 切回={oracle.canon(l5_back) if l5_back else None}")
        v = oracle.check_view(active_media_id=main_id, active_name=MAIN_NAME,
                              inflight_rows=back_inf, ledger=ledger)
        book.check("M7-4", "对拍：切回主卡视图 GREEN", v.ok, v.report())

        # ---- M8 映射过滤（页序：映射过滤，只显示当前卡）
        r, _ = rec.mapping("M8-切回主卡映射过滤", snap="M8_切回主卡_映射_当前卡12行",
                           note="映射页随当前卡：只显示主卡行")
        main_map_back = r.json()
        cells["映射过滤_当前卡名"] = cur_back
        cells["映射过滤_当前卡行数"] = len(main_map_back)
        cells["映射过滤_当前卡归属集合"] = sorted({m["media_id"] for m in main_map_back})
        map_lba_phys = {m["lba"]: (m["phys_no"], m["generation"], m["align"]) for m in main_map_back}
        cells["映射过滤_主卡lba物代对齐"] = {str(k): list(v) for k, v in sorted(map_lba_phys.items())}
        book.check("M8-1", "★映射过滤：切回主卡后映射恰12行",
                   len(main_map_back) == 12, f"行数={len(main_map_back)}")
        book.check("M8-2", "映射页只显示当前卡：12行全部 media_id=主卡",
                   all(m["media_id"] == main_id for m in main_map_back)
                   and cells["映射过滤_当前卡归属集合"] == [main_id],
                   f"归属集合={cells['映射过滤_当前卡归属集合']}")
        book.check("M8-3", "主卡映射中逻5仍指错位物且逻2种子迁写保持",
                   map_lba_phys.get(L5, (None,))[2] == "错位"
                   and map_lba_phys.get(2) == (12, 2, "对齐"),
                   f"逻5={map_lba_phys.get(L5)} 逻2={map_lba_phys.get(2)}")

        # ---- M9 核读刷新（夹在切回之后）
        r, _ = rec.post("M9-核读刷新", "/核读/刷新", {}, snap="M9_核读刷新_主卡",
                        note="页序：核读刷新夹在切回之后；验证不串卡")
        refresh_rows = r.json()
        r2, _ = rec.get("M9b-核读列表", "/核读", snap="M9b_核读列表_主卡")
        verify_rows = r2.json()
        cells["核读刷新返回行数"] = len(refresh_rows)
        cells["核读列表行数"] = len(verify_rows)
        verify_scope = sorted({x["media_id"] for x in verify_rows})
        cells["核读投影归属集合"] = verify_scope
        proj_ce_mian = [x for x in verify_rows if x["kind"] == "册面"]
        cells["核读_册面投影条数"] = len(proj_ce_mian)
        db_now = db_snapshot(db)
        vp_by_media = {}
        for x in db_now["verify_proj"]:
            vp_by_media[x["media_id"]] = vp_by_media.get(x["media_id"], 0) + 1
        cells["核读投影_DB按卡计数"] = vp_by_media
        main_blocks = {(b["phys_no"]): b for b in db_now["blocks"] if b["media_id"] == main_id}
        dangling_notes = []
        for x in proj_ce_mian:
            # 投影形如 物13·错位·空
            import re
            m = re.match(r"物(\d+)·", x["projection"])
            if m and int(m.group(1)) not in main_blocks:
                dangling_notes.append(x["projection"])
        book.check("M9-1", "★核读不串卡：/核读 列表全部归属当前主卡",
                   all(x["media_id"] == main_id for x in verify_rows) and verify_scope == [main_id],
                   f"归属集合={verify_scope}")
        book.check("M9-2", "核读刷新为当前主卡12条映射各建1条册面投影",
                   len(proj_ce_mian) == 12, f"册面条数={len(proj_ce_mian)}")
        book.check("M9-3", "刷新后 DB 核读投影：主卡13(1半截+12册面)、副卡0",
                   vp_by_media.get(main_id) == 13 and vp_by_media.get(fu_id, 0) == 0,
                   f"按卡计数={vp_by_media}")
        book.check("M9-4", "册面投影引用的物理号均在主卡块表内（无跨卡物理号）",
                   dangling_notes == [], f"悬空={dangling_notes}")
        cells["核读不串卡结论"] = ("通过：核读刷新与 /核读 均只作用/返回当前主存卡投影；"
                                f"新增12条册面投影全属 media_id={main_id}；"
                                f"DB 投影按卡计数 {vp_by_media}；投影物理号无跨卡。")

        # ---- M10 副卡自身再制造一条错位（不得覆盖主卡逻5）
        r, _ = rec.post("M10-切到副卡", "/介质/切换", {"media_id": fu_id})
        book.check("M10-0", "M10 切到副卡", r.status_code == 200, f"status={r.status_code}")
        r, rec_cut3 = rec.post("M10-副卡再半截逻3", "/读写/半截",
                               {"lba": L3, "payload": FU_CUT_PAYLOAD},
                               snap="M10_副卡半截lba3_响应",
                               note="副卡自身再制造错位，验证不覆盖主卡")
        book.check("M10-1", "副卡半截 lba3 返回200且错位",
                   r.status_code == 200 and r.json().get("lba") == L3
                   and r.json().get("align") == "错位" and r.json().get("media_id") == fu_id,
                   f"resp={rec_cut3['resp']}")
        r, _ = rec.inflight("M10-副卡自有在途", snap="M10_副卡在途_自有逻3")
        fu_own = r.json()
        l3_row = next((x for x in fu_own if x["lba"] == L3), None)
        book.check("M10-2", "副卡在途恰为自有逻3一条（不得出现主卡逻5）",
                   len(fu_own) == 1 and l3_row is not None and l3_row["media_id"] == fu_id,
                   f"副卡在途={json.dumps(fu_own, ensure_ascii=False)}")
        assert l3_row is not None
        ledger.append({"key": "L3", "origin_media_id": fu_id,
                       "origin_card_name": FU_NAME, "lba": L3, "row": dict(l3_row),
                       "created_at": now_iso(), "trigger": "POST /api/读写/半截 lba=3 (副卡)"})
        cells["副卡自有错位行原文_JSON"] = json.dumps(l3_row, ensure_ascii=False)
        r, _ = rec.mapping("M10b-副卡映射含逻3错位", snap="M10b_副卡映射_含逻3")
        fu_map2 = r.json()
        l3_map = next(m for m in fu_map2 if m["lba"] == L3)
        book.check("M10-3", "副卡映射8行，逻3→新备块错位",
                   len(fu_map2) == 8 and l3_map["align"] == "错位"
                   and l3_map["phys_no"] == l3_row["phys_no"], f"逻3映射={l3_map}")
        # 切回主卡核对 L5 未被覆盖
        r, _ = rec.post("M10c-切回主卡核对", "/介质/切换", {"media_id": main_id})
        r, _ = rec.inflight("M10c-切回主卡_逻5仍在", snap="M10c_切回主卡_逻5未被覆盖")
        main_after_fu = r.json()
        l5_after_fu = next((x for x in main_after_fu if x["lba"] == L5), None)
        book.check("M10-4", "★副卡再半截不得覆盖主卡错位行：主卡逻5逐字段不变",
                   l5_after_fu is not None and oracle.canon(l5_after_fu) == oracle.canon(l5_row),
                   f"主卡在途={json.dumps(main_after_fu, ensure_ascii=False)}")
        v = oracle.check_view(active_media_id=fu_id, active_name=FU_NAME,
                              inflight_rows=fu_own, ledger=ledger)
        book.check("M10-5", "对拍：副卡自有错位视图 GREEN（台账含L3）", v.ok, v.report())

        db_end = db_snapshot(db)
        part = oracle.check_db_partition(db_end, ledger)
        book.check("M10-6", "存储层对拍：全库错位行=台账L5+L3，无覆盖/多余/悬空",
                   part == [], "\n".join(f.report() if hasattr(f, 'report') else f"{f.kind}:{f.detail}" for f in part)
                   or "DB 错位分区与台账完全一致")
        cells["全库错位行终态"] = [{"media_id": x["media_id"], "lba": x["lba"],
                                   "phys_no": x["phys_no"], "generation": x["generation"],
                                   "align": x["align"], "map_id": x["id"]}
                                  for x in db_end["map_rows"] if x["align"] == "错位"]

        # ---- M11 连续切两次来回
        print("\n-- M11 连续切两次来回 --")
        round_log = []
        seq_ok = True
        for i in range(1, 3):
            r, _ = rec.post(f"M11-R{i}-主→副", "/介质/切换", {"media_id": fu_id},
                            note=f"第{i}轮 主→副")
            cur_f = rec.current_name()
            r, _ = rec.inflight(f"M11-R{i}-副在途", snap=f"M11_R{i}_副卡_在途")
            inf_f = r.json()
            vf = oracle.check_view(active_media_id=fu_id, active_name=FU_NAME,
                                   inflight_rows=inf_f, ledger=ledger)
            r, _ = rec.post(f"M11-R{i}-副→主", "/介质/切换", {"media_id": main_id},
                            note=f"第{i}轮 副→主")
            cur_m = rec.current_name()
            r, _ = rec.inflight(f"M11-R{i}-主在途", snap=f"M11_R{i}_主卡_在途")
            inf_m = r.json()
            vm = oracle.check_view(active_media_id=main_id, active_name=MAIN_NAME,
                                   inflight_rows=inf_m, ledger=ledger)
            round_log.append({"round": i, "副卡当前名": cur_f,
                              "副卡在途lba": [x["lba"] for x in inf_f],
                              "副卡对拍GREEN": vf.ok, "副卡报告": vf.report(),
                              "主卡当前名": cur_m,
                              "主卡在途lba": [x["lba"] for x in inf_m],
                              "主卡对拍GREEN": vm.ok, "主卡报告": vm.report()})
            seq_ok = seq_ok and cur_f == FU_NAME and [x["lba"] for x in inf_f] == [L3] \
                and cur_m == MAIN_NAME and [x["lba"] for x in inf_m] == [L5] and vf.ok and vm.ok
            print(f"  第{i}轮: 副在途={[x['lba'] for x in inf_f]} GREEN={vf.ok} | "
                  f"主在途={[x['lba'] for x in inf_m]} GREEN={vm.ok}")
        cells["连续两轮来回记录"] = round_log
        book.check("M11-1", "★连续切两次来回：主卡逻5不跑丢、不跑到副卡；副卡只见逻3",
                   seq_ok, f"轮次记录={json.dumps(round_log, ensure_ascii=False)[:600]}")
        final_cur = rec.current_name()
        book.check("M11-2", "两轮结束停在主存卡", final_cur == MAIN_NAME, f"当前={final_cur}")

        # ---- M12 重新拉起：当前卡与在途一致（持久化）
        rec.close()
        srv.stop()
        srv2 = Server(db, free_port(12722), "main-restart")
        srv2.start(fresh=False)
        rec2 = Recorder(srv2, fdir)
        try:
            cur_launch = rec2.current_name()
            r, _ = rec2.inflight("M12-重启后在途", snap="M12_重新拉起_当前与在途一致")
            launch_inf = r.json()
            v = oracle.check_view(active_media_id=main_id, active_name=MAIN_NAME,
                                  inflight_rows=launch_inf, ledger=ledger)
            cells["重新拉起后当前卡名"] = cur_launch
            cells["重新拉起后主卡在途lba"] = [x["lba"] for x in launch_inf]
            book.check("M12-1", "★重新拉起后当前卡=主存卡且与在途(逻5)一致",
                       cur_launch == MAIN_NAME and [x["lba"] for x in launch_inf] == [L5] and v.ok,
                       v.report())
            # 把 M12 步骤并入记录
            rec.steps.extend(rec2.steps)
        finally:
            rec2.close()
            srv2.stop()

        write_json(EVID / "main" / "ownership_ledger.json", ledger)
        return {"db": str(db.relative_to(WORKSPACE_ROOT)), "port": port,
                "cells": cells, "ledger": ledger, "steps": rec.steps}
    finally:
        try:
            rec.close()
        except Exception:
            pass
        srv.stop()


# ---------------------------------------------------------------- 回退夹具
def run_rollback(book: CheckBook) -> dict:
    print("\n================ 夹具三：水位耗尽 · 半10失败回退 ================")
    fdir = EVID / "rollback"
    fdir.mkdir(parents=True, exist_ok=True)
    db = fdir / "rollback.db"
    port = free_port(12723)
    srv = Server(db, port, "rollback")
    srv.start()
    rec = Recorder(srv, fdir)
    cells: dict = {}
    try:
        cur0 = rec.current_name()
        cells["半10段_切前当前卡名"] = cur0
        media = rec.media_by_name()
        main_id, fu_id = media[MAIN_NAME]["id"], media[FU_NAME]["id"]
        flags_before = {m["name"]: m["active"] for m in media.values()}
        book.check("RB-0", "回退夹具拉起当前卡=主存卡", cur0 == MAIN_NAME, f"当前={cur0}")

        # 备块水位：主卡种子可用备用块为物13/14/15（物12已被种子逻2迁写占用）
        for lba, payload in ((6, "耗备6"), (7, "耗备7"), (8, "耗备8")):
            r, rc = rec.post(f"RB-耗备-半截lba{lba}", "/读写/半截",
                             {"lba": lba, "payload": payload},
                             snap=f"RB1_耗备_半截lba{lba}")
            book.check(f"RB-cut{lba}", f"耗尽水位半截 lba{lba} 成功(制造错位)",
                       r.status_code == 200 and r.json().get("align") == "错位",
                       f"status={r.status_code} resp={rc['resp']}")
        spare_left = [r for r in db_query(
            db, "SELECT phys_no FROM blocks WHERE media_id=? AND kind='备用' ORDER BY phys_no",
            (main_id,))]
        cells["耗尽后主卡kind=备用块"] = [x["phys_no"] for x in spare_left]
        book.check("RB-1", "主卡备块水位归零（无 kind=备用 块）", spare_left == [],
                   f"剩余备用={spare_left}")

        # ★半10：lba=10 半截，应 409 备块已尽、映射未改、事务回滚
        map_l10_before = db_query(
            db, "SELECT * FROM map_rows WHERE media_id=? AND lba=10", (main_id,))[0]
        r, rec10 = rec.post("RB-半10失败", "/读写/半截",
                            {"lba": L10, "payload": "半10"},
                            snap="RB2_半10_失败响应",
                            note="水位切卡半10失败：备块已尽，映射未改")
        cells["半10_HTTP状态"] = r.status_code
        cells["半10_响应"] = rec10.get("resp")
        book.check("RB-2", "★半10半截失败返回409且提示备块已尽/映射未改",
                   r.status_code == 409 and "备块已尽" in str(rec10.get("resp", {}).get("detail", "")),
                   f"status={r.status_code} resp={rec10.get('resp')}")
        cur_after_fail = rec.current_name()
        cells["半10失败后当前卡名"] = cur_after_fail
        book.check("RB-3", "★半10失败后当前卡名回到切前样（仍主存卡）",
                   cur_after_fail == cur0 == MAIN_NAME,
                   f"切前={cur0} 失败后={cur_after_fail}")
        map_l10_after = db_query(
            db, "SELECT * FROM map_rows WHERE media_id=? AND lba=10", (main_id,))[0]
        book.check("RB-4", "半10失败后逻10映射原样未改（物10/第1代/对齐）",
                   map_l10_after["phys_no"] == 10 and map_l10_after["generation"] == 1
                   and map_l10_after["align"] == "对齐"
                   and map_l10_after == map_l10_before,
                   f"before={map_l10_before} after={map_l10_after}")
        mis_l10 = db_query(
            db, "SELECT COUNT(*) AS n FROM map_rows WHERE media_id=? AND lba=10 AND align='错位'",
            (main_id,))[0]["n"]
        book.check("RB-5", "半10失败未产生逻10错位行", mis_l10 == 0, f"错位计数={mis_l10}")
        rolled_log = db_query(
            db, "SELECT COUNT(*) AS n FROM io_log WHERE result='备块已尽'")
        book.check("RB-6", "失败事务回滚：未落『备块已尽』io_log", rolled_log[0]["n"] == 0,
                   f"残留日志数={rolled_log[0]['n']}")

        # 切卡本身失败注入：不存在的 media_id → 404，active 标志不变
        r, recbad = rec.post("RB-坏id切卡失败", "/介质/切换", {"media_id": 999},
                             snap="RB3_坏id切换_404", note="切换失败回退：介质不在")
        cur_bad = rec.current_name()
        media_after_bad = rec.media_by_name()
        flags_after_bad = {m["name"]: m["active"] for m in media_after_bad.values()}
        book.check("RB-7", "坏id切换返回404", r.status_code == 404
                   and "介质不在" in str(recbad.get("resp", {}).get("detail", "")),
                   f"status={r.status_code} resp={recbad.get('resp')}")
        book.check("RB-8", "★切卡失败回退：当前卡名回到切前样且active标志不变",
                   cur_bad == cur0 and flags_after_bad == flags_before,
                   f"当前={cur_bad} flags_before={flags_before} flags_after={flags_after_bad}")
        cells["坏id切换后当前卡名"] = cur_bad

        # 失败后正常切换往返仍可用
        r, _ = rec.post("RB-失败后正常切副", "/介质/切换", {"media_id": fu_id})
        cur_fu = rec.current_name()
        r, _ = rec.inflight("RB-副卡在途", snap="RB4_副卡_在途")
        fu_inf = r.json()
        r, _ = rec.post("RB-正常切回主", "/介质/切换", {"media_id": main_id})
        cur_back = rec.current_name()
        book.check("RB-9", "失败回退后正常 主→副→主 往返成功，副卡在途为空",
                   cur_fu == FU_NAME and fu_inf == [] and cur_back == MAIN_NAME,
                   f"副={cur_fu}/在途{len(fu_inf)} 主={cur_back}")
        cells["半10当前卡名回到切前样"] = f"切前『{cur0}』→ 半10失败后『{cur_after_fail}』→ 坏id切换后『{cur_bad}』→ 往返后『{cur_back}』，全程主存卡"
        return {"db": str(db.relative_to(WORKSPACE_ROOT)), "port": port,
                "cells": cells, "steps": rec.steps}
    finally:
        rec.close()
        srv.stop()


def main() -> int:
    if EVID.exists():
        shutil.rmtree(EVID)
    EVID.mkdir(parents=True)
    book = CheckBook()
    record = {"scenario": SCENARIO, "policy": "听原卡（错位归属制造卡；在途按当前卡 media_id 过滤）",
              "run_at": now_iso(), "python": sys.version.split()[0],
              "backend": "真实 uvicorn (app.main:app) + 隔离 SQLite",
              "note": "未修改任何切换/在途/映射产品代码；脚本仅驱动既有 HTTP 接口并只读核对数据库。"}
    record["control"] = run_control(book)
    record["main"] = run_main(book)
    record["rollback"] = run_rollback(book)
    record["checks"] = book.items
    record["hard_failures"] = book.failures
    write_json(EVID / "record.json", record)
    print("\n================ 执行汇总 ================")
    print(f"检查项 {len(book.items)}，失败 {len(book.failures)}")
    for f in book.failures:
        print("  HARD-FAIL:", f)
    print(f"证据目录: {EVID}")
    return 1 if book.failures else 0


if __name__ == "__main__":
    sys.exit(main())
