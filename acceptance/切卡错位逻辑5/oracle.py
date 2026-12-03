# -*- coding: utf-8 -*-
"""在途串卡对拍预言机。

核心口径（本题裁定：听原卡）：
  每条错位行自制造起就带 media_id 归属，归档进 ownership ledger；
  无论当前切到哪张卡，/在途 只能返回『当前卡自己』的台账行。
  对拍把实时列表与归档台账逐字段比对，任何 丢失 / 冒名 / 改写 / 串卡 都判红。
"""
from __future__ import annotations

from dataclasses import dataclass, field

ROW_KEYS = ("id", "media_id", "lba", "phys_no", "generation", "align")


def canon(row: dict) -> tuple:
    return tuple(row.get(k) for k in ROW_KEYS)


def view_signature(rows: list[dict]) -> list[tuple]:
    return sorted((canon(r) for r in rows if r.get("align") == "错位"),
                  key=lambda t: (t[1] or 0, t[2] or 0))


@dataclass
class Finding:
    kind: str          # 串卡冒名 / 错位丢失 / 改写冒账 / 多余错位 / 物理悬空
    detail: str
    severity: str = "RED"
    expected: object = None
    got: object = None

    def as_dict(self) -> dict:
        return {"kind": self.kind, "severity": self.severity, "detail": self.detail,
                "expected": self.expected, "got": self.got}


@dataclass
class ViewVerdict:
    active_media_id: int
    active_name: str
    findings: list[Finding] = field(default_factory=list)
    expected_rows: list[dict] = field(default_factory=list)
    got_rows: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.findings

    def report(self) -> str:
        if self.ok:
            exp = ", ".join(f"逻{r['lba']}→物{r['phys_no']}·第{r['generation']}代·{r['align']}(media{r['media_id']})"
                            for r in self.expected_rows) or "空"
            return (f"GREEN 当前卡={self.active_name}(id={self.active_media_id}) "
                    f"在途 {len(self.got_rows)} 行，与归属台账一致：[{exp}]")
        lines = [f"RED   当前卡={self.active_name}(id={self.active_media_id}) 在途对拍发现 {len(self.findings)} 项错账："]
        for f in self.findings:
            lines.append(f"  - [{f.kind}] {f.detail}")
        return "\n".join(lines)


def expected_rows_for(ledger: list[dict], media_id: int) -> list[dict]:
    return [dict(e["row"]) for e in ledger if e["origin_media_id"] == media_id]


def check_view(*, active_media_id: int, active_name: str,
               inflight_rows: list[dict], ledger: list[dict]) -> ViewVerdict:
    """实时 /在途 列表 vs 归档归属台账（仅比对错位行）。"""
    v = ViewVerdict(active_media_id=active_media_id, active_name=active_name,
                    expected_rows=expected_rows_for(ledger, active_media_id),
                    got_rows=[dict(r) for r in inflight_rows])
    exp_sig = view_signature(v.expected_rows)
    got_sig = view_signature(v.got_rows)

    # 1) 行自带 media_id 必须等于当前卡（防无过滤串卡 / 重贴标签冒名）
    for r in v.got_rows:
        if r.get("media_id") != active_media_id:
            v.findings.append(Finding(
                "串卡冒名",
                f"当前卡 {active_name}(id={active_media_id}) 的在途混入 "
                f"media_id={r.get('media_id')} 的逻辑号{r.get('lba')} 错位行 "
                f"(map_id={r.get('id')}, 物{r.get('phys_no')})",
                expected=f"所有行 media_id={active_media_id}", got=canon(r)))

    # 2) 与台账逐字段集合比对（丢行 / 改写 / 多余）
    exp_set, got_set = set(exp_sig), set(got_sig)
    for t in sorted(exp_set - got_set, key=lambda x: (x[1] or 0, x[2] or 0)):
        # 区分：是整行消失，还是被改了 media_id / phys / gen
        same_lba = [g for g in got_sig if g[2] == t[2]]
        if same_lba:
            g = same_lba[0]
            v.findings.append(Finding(
                "改写冒账",
                f"台账归属 media{t[1]} 的逻辑号{t[2]} 错位行被改写：台账={t}，实时={g}",
                expected=t, got=g))
        else:
            v.findings.append(Finding(
                "错位丢失",
                f"归属当前卡/原卡的逻辑号{t[2]} 错位行(map_id={t[0]})在实时在途消失，"
                f"台账原文={t}",
                expected=t, got=None))
    for t in sorted(got_set - exp_set, key=lambda x: (x[1] or 0, x[2] or 0)):
        if not any(e[2] == t[2] and e[1] == t[1] for e in exp_sig):
            v.findings.append(Finding(
                "多余错位",
                f"当前卡 {active_name} 在途多出台账之外的错位行：{t}（疑似别卡账冒充或重复造账）",
                expected=exp_sig, got=t))

    # 3) 物理悬空：错位行指向的物理块必须在同一 media 的 blocks 内（由调用方补 blocks 时启用）
    return v


def check_db_partition(db_snap: dict, ledger: list[dict]) -> list[Finding]:
    """存储层对拍：DB 中全部错位行必须与台账逐条一致（防覆盖/改写/删除）。"""
    findings: list[Finding] = []
    db_rows = [r for r in db_snap.get("map_rows", []) if r.get("align") == "错位"]
    db_sig = set(view_signature(db_rows))
    led_sig = set(view_signature([e["row"] for e in ledger]))
    for t in sorted(led_sig - db_sig, key=lambda x: (x[1] or 0, x[2] or 0)):
        findings.append(Finding("存储丢失/被覆盖", f"台账错位行在 DB 中不存在或被改：{t}", expected=t))
    for t in sorted(db_sig - led_sig, key=lambda x: (x[1] or 0, x[2] or 0)):
        findings.append(Finding("存储多余错位", f"DB 出现台账未归档的错位行：{t}", got=t))
    # 同 (media_id,lba) 唯一由 schema 保证；再查物理归属
    blocks = {(b["media_id"], b["phys_no"]) for b in db_snap.get("blocks", [])}
    for r in db_rows:
        if (r["media_id"], r["phys_no"]) not in blocks:
            findings.append(Finding("物理悬空",
                                    f"错位行 map_id={r['id']} 逻{r['lba']}→物{r['phys_no']} "
                                    f"在 media{r['media_id']} 块表中不存在", got=canon(r)))
    return findings


# ---- 红样故障注入：把题面禁止的三种错账做成对拍输入，验证预言机先红 ----

def red_samples(ledger: list[dict], main_db_path) -> list[dict]:
    """返回三个红样的 verdict（均应 RED）。main_db_path 仅用于取真实行构造串卡视图。"""
    import sqlite3
    from pathlib import Path

    con = sqlite3.connect(str(main_db_path))
    con.row_factory = sqlite3.Row
    all_mis = [dict(r) for r in con.execute(
        "SELECT * FROM map_rows WHERE align='错位' ORDER BY media_id, lba").fetchall()]
    con.close()

    results = []

    # 红样1：串卡视图 = 无 media 过滤的危险查询（切到副卡当下却拿回全卡错位）
    v1 = check_view(active_media_id=2, active_name="副卡",
                    inflight_rows=all_mis, ledger=ledger)
    results.append({"id": "RED-1-无过滤串卡", "verdict_ok": v1.ok,
                    "findings": [f.as_dict() for f in v1.findings], "report": v1.report()})

    # 红样2：把主卡逻辑号5行的 media_id 重贴成副卡（改写成副卡的账）
    relabeled = [dict(r) for r in all_mis]
    for r in relabeled:
        if r["media_id"] == 1 and r["lba"] == 5:
            r["media_id"] = 2
    v2 = check_view(active_media_id=2, active_name="副卡",
                    inflight_rows=relabeled, ledger=ledger)
    results.append({"id": "RED-2-改写冒名", "verdict_ok": v2.ok,
                    "findings": [f.as_dict() for f in v2.findings], "report": v2.report()})

    # 红样3：切走后主卡逻辑号5行被删（丢失），切回主卡的当前卡视图里主卡只剩空列表
    lost_view = [dict(r) for r in all_mis
                 if r["media_id"] == 1 and not (r["lba"] == 5)]
    v3 = check_view(active_media_id=1, active_name="主存卡",
                    inflight_rows=lost_view, ledger=ledger)
    results.append({"id": "RED-3-切回丢失", "verdict_ok": v3.ok,
                    "findings": [f.as_dict() for f in v3.findings], "report": v3.report()})
    return results
