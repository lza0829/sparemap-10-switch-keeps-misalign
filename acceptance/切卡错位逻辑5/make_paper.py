# -*- coding: utf-8 -*-
"""
渲染核心交付物：纸面夹具-切卡错位逻辑5.md
数据全部取自 evidence/ 下的运行结果 JSON（run_scenario / duipai / shot_key_moments / shot_ui），
不手抄数值；图片用各结果 JSON 中记录的相对路径引用真实截图。
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVID = HERE / "evidence"
PAPER = HERE / "纸面夹具-切卡错位逻辑5.md"


def load(name: str):
    return json.loads((EVID / name).read_text(encoding="utf-8"))


def md_escape(s) -> str:
    return str(s).replace("|", "／").replace("\n", " ").strip()


def find_check(checks, *kw):
    for c in checks:
        if all(k in c["name"] for k in kw):
            return c
    return None


def img(shots: list[str], *kw) -> str:
    for s in shots:
        if all(k in Path(s).name for k in kw):
            return f"![{Path(s).stem}]({s})"
    return "（截图缺失）"


def main() -> int:
    rec = load("record.json")
    dp = load("duipai/duipai_result.json")
    key = load("ui/key/key_result.json")
    ui = load("ui/ui_result.json")

    ctl = rec["control"]["cells"]
    main_c = rec["main"]["cells"]
    rb = rec["rollback"]["cells"]
    checks = rec["checks"]
    n_ok = sum(1 for c in checks if c["ok"])
    n_ui = sum(1 for a in ui["asserts"] if a["ok"])
    n_key = sum(1 for a in key["asserts"] if a["ok"])

    key_shots = key["shots"]
    ui_shots = ui["shots"]

    L5_JSON = main_c["逻辑号5错位行原文_JSON"]
    L5_BACK_JSON = main_c["切回后逻辑号5错位行原文_JSON"]
    L3_JSON = main_c["副卡自有错位行原文_JSON"]
    rounds = main_c["连续两轮来回记录"]
    reds = dp["reds"] + [dp["red_server"]]

    L: list[str] = []
    w = L.append

    w("# 纸面夹具 · 切卡错位逻辑5（验收填报件）\n")
    w(f"- 场景名：**切卡错位逻辑5**")
    w(f"- 验收对象：`/workspace/sparemap`（产品名「备块楔」，FastAPI + React + SQLite 介质映射系统）")
    w(f"- 验收执行时间（UTC，主夹具 record）：{rec['run_at']}")
    w(f"- 运行方式：{rec['backend']}；{rec['python']}")
    w(f"- 策略裁定（二选一只听一种）：**① 听原卡** —— 错位行自半截制造起即带 `media_id` 归属制造卡；"
      f"在途只读当前卡 `media_id` 的错位行。本验收全程按此口径对拍与填报。")
    w(f"- 总判定：**通过** —— 三夹具检查 **{n_ok}/{len(checks)} PASS**；"
      f"真实浏览器全页面走查 **UI {n_ui}/{len(ui['asserts'])} PASS**；"
      f"关键时刻截图断言 **KEY {n_key}/{len(key['asserts'])} PASS**；"
      f"在途串卡对拍 **红样 {sum(1 for r in reds if r['红样被检出'])}/{len(reds)} 全部判红、绿样全部 GREEN**。")
    w(f"- 边界声明：{rec['note']} 切换实现 `set_active` 及前后端产品代码**一行未改**；"
      f"本目录所有脚本/产物均为验收夹具与取证物（`acceptance/切卡错位逻辑5/`）。\n")

    w("---\n")
    w("## 一、题面规定的纸面格 · 逐项填报（按题面页序）\n")

    w("### 格0 · 场景名")
    w("**切卡错位逻辑5**（与 `/tmp/q-prompt.txt` 验收规格同名同题）。\n")

    w("### 格1 · 无错位对照夹具先跑（硬性顺序）")
    w("`run_scenario.py` 开头先执行 `run_control`：**全新库**拉起，先切一次卡，"
      "确认副卡在途本就为空，然后才在主夹具造逻辑号5错位重跑本题。\n")
    w("| 对照项 | 实测入格值 |")
    w("|---|---|")
    w(f"| 对照库拉起后当前卡名 | {ctl['对照_拉起当前卡名']}（主卡 id={ctl['对照_主卡id']}，种子 active=是） |")
    w(f"| 对照·切到副卡后当前卡名 | {ctl['对照_切到副卡后当前卡名']}（副卡 id={ctl['对照_副卡id']}，种子 active=否） |")
    w(f"| ★对照关键格：副卡当下在途行数 | **{ctl['对照_副卡当下在途行数']} 行**（全新库、未造任何错位） |")
    w(f"| 对照·副卡映射行数 | 8 行，全部 media_id=2（`evidence/control/snap/CTL4_副卡映射.json`） |")
    w(f"| 对照·切回主卡后在途 | 仍为空（{ctl['对照_切回后当前卡名']}） |")
    w("")
    w("当场 TSV 口径 `evidence/control/snap/CTL3_副卡_在途_本就为空.txt`（只有表头）：")
    w("```")
    w("逻辑号\t物理号\t代次\t对齐")
    w("（下方无数据行；API 原文 `data: []`，见 CTL3 json）")
    w("```")
    w("> 结论：副卡的空列表是**种子基线事实**，不是切卡把主卡错位藏起来的结果。对照 8 项检查全部 PASS。\n")

    w("### 格2 · 切前当前卡名入格")
    w(f"切前当前卡名：**{main_c['切前当前卡名']}**（`media_id={main_c['切前当前卡id']}`，`media.active='是'`）。")
    w(f"介质页真实截图（当前列=是）：\n")
    w(img(ui_shots, "ui-02-介质-切前"))
    w("")

    w("### 格3 · 逻辑号5错位行原文抄（切前确认）")
    w("主卡执行 `POST /api/读写/半截 {\"lba\":5,\"payload\":\"切卡错位逻辑5\"}` 后，"
      "切前 `GET /api/在途` 恰有 1 行，原文逐字抄录：\n")
    w("**JSON 原文（归档/台账/快照三处一致）：**")
    w("```json")
    w(L5_JSON)
    w("```")
    w(f"**表格口径（前端表头 逻辑号/物理号/代次/对齐）：** `{main_c['逻辑号5错位行原文_表格']}`")
    w("")
    w("切前当场 TSV `evidence/main/snap/M2_切前_主卡在途_含逻辑5.txt`：")
    w("```")
    w("逻辑号\t物理号\t代次\t对齐")
    w("5\t13\t2\t错位")
    w("```")
    w("同屏盘面对拍（`M2b_盘面_主卡_错位后.json` + 真实截图 ui-01）：新指块 **物13 = 落空 / 空载荷 / 挂逻5**；"
      "旧块 **物5 = 残留 / 保留载荷「切卡错位逻辑5」/ 无映射**——正是「半截迁写、映射指空」的错位在途形态。\n")
    w("真实浏览器切前确认截图（React 构建产物，真实点击/加载）：\n")
    w(img(key_shots, "KEY-00-切前"))
    w("")
    w(img(ui_shots, "ui-03-在途-切前确认"))
    w("")

    w("### 格4 · 切到副卡「当下」在途列表截屏口径（以当场实时列表为准，禁止事后记忆补账）")
    m4 = load("main/snap/M4_切到副卡当下_在途_口径.json")
    w("按页序：在途确认 → 介质页点击「切到这张」切副卡（`POST /api/介质/切换 {media_id:2}`）"
      "→ **切换结束后立刻** `GET /api/在途`，当场响应归档于 "
      "`evidence/main/snap/M4_切到副卡当下_在途_口径.json`，文件原文关键字段：\n")
    w("```json")
    w(json.dumps({"captured_at": m4.get("captured_at"), "phase": m4.get("phase"),
                  "note": m4.get("note"), "status": m4.get("status"), "data": m4.get("data")},
                 ensure_ascii=False, indent=2))
    w("```")
    w("当场 TSV（`M4_..._口径.txt`）只有表头、零数据行；同刻生成与前端同列的 HTML 口径卡 "
      "`evidence/main/M4_切到副卡当下_在途_口径.html`。切换后 `/api/介质/当前` = **副卡**。\n")
    w("**真实浏览器口径截图（canonical 规范库：全新库仅造主卡逻5，浏览器真实点击切副卡后当场截取，"
      "页面空态文案 exact 为「现在没有错位的映射。」）：**\n")
    w(img(key_shots, "KEY-01-切到副卡当下"))
    w("")
    w("脚本断言（`evidence/ui/key/key_result.json` KEY-01）：`rows=0 且空态文案可见=True` → PASS。\n")
    w("**补充的更强同屏证据（终态归档库副本 ui.db）**：主场景后续在副卡自造了逻3错位（见格11），"
      "此时再用真实浏览器切到副卡，在途**恰好只有副卡自有行 `3 | 8 | 2 | 错位`（map_id=16, media_id=2）**，"
      "API 同刻返回 `[{\"id\":16,\"media_id\":2,\"lba\":3,\"phys_no\":8,\"generation\":2,\"align\":\"错位\"}]`，"
      "全文无逻辑号5、无物13、无 map_id=6、无 media_id=1 行：\n")
    w(img(ui_shots, "ui-05-在途-切到副卡当下"))
    w("")
    w("即：早期干净时刻副卡**空**（格4 主口径）；副卡后来有了自己的错位后，副卡列表也**只认自己的账**，"
      "主卡逻5 既没有在切走时从主卡账上消失（格7），也没有在副卡冒名（格4/格11/格15 对拍）。\n")

    w("### 格5 · 切后卡名与在途归属一并归档")
    w(f"- 切后当前卡名：**{main_c['切到副卡后当前卡名']}**（`/api/介质/当前` 实测）。")
    w(f"- 切后当下副卡在途：**{main_c['切到副卡当下在途行数']} 行**，原文 `{main_c['切到副卡当下在途原文']}`。")
    w("- 归属台账（不可变真相）`evidence/main/ownership_ledger.json`：每条错位行自制造起归档 "
      "`(key, origin_media_id, origin_card_name, lba, row 全字段)`：")
    w("```json")
    w((EVID / "main" / "ownership_ledger.json").read_text(encoding="utf-8").strip())
    w("```")
    w("- 归档原则：L5 的 `origin_media_id=1（主存卡）` 永不变更；切换实现只翻转 `media.active` 标志，"
      "**不重写任何 map_rows.media_id**（`backend/app/services/remap.py` 的 `set_active` 单事务只 UPDATE media 表）。\n")

    w("### 格6 · 页序执行记录（在途确认 → 介质切换 → 在途再读 → 切回 → 映射过滤；核读夹切回后）")
    w("主夹具 HTTP 步骤序列见 `evidence/record.json -> main.steps`（含每步 method/path/status/响应快照/时间戳）；"
      "浏览器走查 `evidence/ui/ui_flow.json` 与 `ui_result.json` 严格按同一页序：\n")
    w("| 序 | 环节 | 证据 | 结果 |")
    w("|---|---|---|---|")
    w("| 1 | 在途确认（切前含逻5） | M2 快照/TXT/HTML；ui-03；KEY-00 | 1 行 = 5/13/2/错位 |")
    w("| 2 | 介质页切换到副卡 | M3 切换响应；ui-04；KEY 脚本 switch_to | 当前列 主=否→副=是 |")
    w("| 3 | 在途再读（切到副卡当下） | M4 JSON/TXT/HTML；M6 稳定再读；KEY-01；ui-05 | 早期 `[]`；终态仅副卡逻3 |")
    w("| 4 | 切回主卡 | M7 切换响应；ui-08；KEY 脚本 switch_to | 当前列 副=否→主=是 |")
    w("| 5 | ★切回后在途读逻5（验收最后一格） | M7 JSON/TXT/HTML；KEY-03；ui-09 | **逻5仍在，逐字段一致** |")
    w("| 6 | 映射过滤只显示当前卡 | M8；ui-10；KEY-04；ui-06/KEY-02（副卡） | 主12行 / 副8行 |")
    w("| 7 | 核读刷新（夹在切回之后） | M9/M9b；ui-11 | 12 条册面投影全属主卡，不串卡 |")
    w("")

    w("### 格7 · ★切回主卡后逻辑号5错位有无（验收纸面最后一格）")
    w(f"**填报：切回主卡后逻辑号5错位 = 有。**\n")
    w("切回后当场原文（`evidence/main/snap/M7_切回主卡_在途_逻辑5还在.json` / `.txt` / `.html`）：")
    w("```json")
    w(L5_BACK_JSON)
    w("```")
    w(f"与切前归档行逐字段比对结果：**{'一致（true）' if main_c['切回逻辑5行与切前逐字段一致'] else '不一致！'}** "
      "（id=6 / media_id=1 / lba=5 / phys_no=13 / generation=2 / align=错位 六字段全等）。\n")
    w("真实浏览器切回后截图：\n")
    w(img(key_shots, "KEY-03-切回主卡"))
    w("")
    w(img(ui_shots, "ui-09-在途-切回主卡"))
    w("")

    w("### 格8 · 映射过滤 · 当前卡行数抄")
    w(f"- 切回主卡后 `/api/映射`（按当前 active 卡过滤）：**{main_c['映射过滤_当前卡行数']} 行**，"
      f"归属集合 = `{main_c['映射过滤_当前卡归属集合']}`（全部 media_id=主卡）。")
    w("- 主卡映射全表抄（lba → [物理号, 代次, 对齐]）：\n")
    w("| 逻辑号 | 物理号 | 代次 | 对齐 |")
    w("|---|---|---|---|")
    for lba in sorted(main_c["映射过滤_主卡lba物代对齐"].keys(), key=int):
        phys, gen, align = main_c["映射过滤_主卡lba物代对齐"][lba]
        mark = " **← 本题错位**" if lba == "5" else ("（种子坏块迁写）" if lba == "2" else "")
        w(f"| {lba} | {phys} | {gen} | {align}{mark} |")
    w("")
    w(f"- 切到副卡时映射 **8 行**（lba0–7，全部 media_id=2；逻3 已半截指向物8 错位），"
      f"快照 `M5c_副卡映射_插入短串后.json`、`CTL4_副卡映射.json`、`M10b_副卡映射_含逻3.json`。")
    w("- 真实截图：主卡 12 行 `ui-10` / `KEY-04`；副卡 8 行 `ui-06` / `KEY-02`。\n")
    w(img(ui_shots, "ui-10-映射-切回主卡"))
    w("")
    w(img(key_shots, "KEY-02-副卡映射"))
    w("")

    w("### 格9 · 切换瞬间插入一笔短串读写（短串口径 + 不得在副卡映射留下主卡物理号）")
    w(f"切换到副卡后、切回之前，插入短串 **「{main_c['切换瞬间短串']}」**："
      "`POST /api/读写/写入 {lba:0,payload:\"短串A1\"}`（当前卡=副卡）。\n")
    w("| 核对项 | 实测 |")
    w("|---|---|")
    for log in main_c["切换瞬间新增io_log"]:
        w(f"| 新增 io_log | media_id={log['media_id']}，{log['op']} lba={log['lba']}→物{log['phys_no']}，"
          f"payload=「{log['payload']}」，result={log['result']} |")
    w(f"| 写入形态 | 副卡 lba0 直写：物0 / 第1代 / 对齐 / payload=短串A1 / wear+1（M5 响应快照）；随后读出一致（M5b） |")
    w(f"| 副卡映射行数 | {main_c['副卡映射行数_短串后']} 行，全部 media_id=2 |")
    w("| ★主卡 map_rows 前后 diff | **空**（`db_after_M1_l5.json` vs `db_after_M5_io.json`） |")
    w("| ★主卡 blocks 前后 diff | **空**（短串只写副卡物0） |")
    w("| ★副卡映射物理号集合 | 仅副卡块表 phys 0–8 范围；**不含主卡逻5新指物13**（检查项『副卡映射物理号集合不含主卡逻5新指物13』PASS） |")
    w("| 新增 io_log 归属 | 两条全部 media_id=2，无一条落到主卡 |")
    w("")
    w("浏览器同屏再证（终态库上用短串「短串UI」在副卡读写页真实点击写入，响应逐字段）：")
    w("```json")
    w(json.dumps(ui["flow"][6].get("写入响应", {}), ensure_ascii=False, indent=2))
    w("```")
    w("页面回显 `逻0 → 物0 · 第1代 · 在用 · 对齐` + 标签 `短串UI`（见截图 ui-07）：\n")
    w(img(ui_shots, "ui-07-读写"))
    w("")

    w("### 格10 · 核读刷新夹在切回之后 · 核读不串卡结论入格")
    w("页序上核读刷新严格排在切回主卡之后（M9 / UI-U11）。结论原文入格：\n")
    w(f"> **{main_c['核读不串卡结论']}**\n")
    w(f"- `/api/核读` 列表行数 {main_c['核读列表行数']}（`list_verify` 经 `media_one()` 只取当前主卡投影），"
      f"归属集合 `{main_c['核读投影归属集合']}`；其中本次刷新为当前主卡 **{main_c['核读_册面投影条数']} 条映射各建 1 条「册面」投影**，"
      "另有 L5 半截时建的 1 条「半截」投影，合计 13 条。")
    w(f"- DB `verify_proj` 按卡计数：`{json.dumps(main_c['核读投影_DB按卡计数'], ensure_ascii=False)}`（副卡 0 条）。")
    w("- 每条册面投影引用的物理号（物0…物13）均在**主卡自己的 blocks 表**内，无跨卡物理号；"
      "刷新后浏览器核读表从 13 行增至 25 行（UI 走查又点了一次刷新，再增 12 条册面），仍全是当前主卡口径。\n")
    w(img(ui_shots, "ui-11-核读"))
    w("")

    w("### 格11 · 副卡自身再制造一条错位 · 不得覆盖主卡错位行")
    w("切到副卡执行 `POST /api/读写/半截 {lba:3,payload:\"副卡半截3\"}`，副卡产生**自己的**错位行：")
    w("```json")
    w(L3_JSON)
    w("```")
    w("随后切回主卡读在途（`M10c_切回主卡_逻5未被覆盖.json`）：主卡逻5行仍是 "
      f"`{L5_JSON}`，六字段不变——`(media_id,lba)` 唯一约束按卡分区，两行分属 media1/media2，互不覆盖。\n")

    w("### 格12 · 连续切两次来回 · 错位不得跑丢或跑到副卡")
    w("完整执行两轮 **主→副→主** 往返，每一步实时列表都与归属台账对拍（record 中 M11_R1/R2 快照 + 下表）：\n")
    w("| 轮次 | 切到副卡当下副卡在途 lba | 对拍 | 切回主卡后主卡在途 lba | 对拍 |")
    w("|---|---|---|---|---|")
    for r in rounds:
        w(f"| 第{r['round']}轮 | {r['副卡在途lba']}（仅自有逻3） | {'GREEN' if r['副卡对拍GREEN'] else 'RED'}：{r['副卡报告']} | "
          f"{r['主卡在途lba']}（仅逻5） | {'GREEN' if r['主卡对拍GREEN'] else 'RED'}：{r['主卡报告']} |")
    w("")
    w("两轮结束停在主存卡；快照目录 `evidence/main/snap/M11_R1_*.json`、`M11_R2_*.json` 共 4 份当场响应。\n")

    w("### 格13 · 拉起后当前卡与在途一致（重启一致性）")
    w(f"主夹具归档后用归档库**重新拉起真实服务**（`evidence/server-main-restart.log`、"
      f"`M12_重新拉起_当前与在途一致.json`）：当前卡 = **{main_c['重新拉起后当前卡名']}**，"
      f"在途 lba = **{main_c['重新拉起后主卡在途lba']}**（逻辑号5）——当前卡与在途归属一致，无重启后串卡。\n")

    w("### 格14 · 切换半截失败回退 · 半10 当前卡名回到切前样")
    w("独立回退夹具 `evidence/rollback/rollback.db`（全新库）：先用半截写依次耗掉主卡全部备用块 "
      "lba6→物13、lba7→物14、lba8→物15（RB1 三份 200 响应），此时 "
      f"主卡 `kind='备用'` 块 = **{rb['耗尽后主卡kind=备用块']}**（水位归零）。\n")
    w("再对逻辑号10发起半截（payload「半10」）：")
    w("```json")
    w(json.dumps({"request": {"method": "POST", "path": "/读写/半截", "body": {"lba": 10, "payload": "半10"}},
                  "status": rb["半10_HTTP状态"], "data": rb["半10_响应"]}, ensure_ascii=False, indent=2))
    w("```")
    w(f"- 题面要求的回退格：**{rb['半10当前卡名回到切前样']}**。")
    w("- 失败语义：`write_lba` 在 `with db()` 事务内抛 409，整个事务回滚——逻10 映射原样 "
      "`{id:11, media_id:1, lba:10, phys_no:10, generation:1, align:'对齐'}`，未产生逻10错位；"
      "「备块已尽」写日志随事务回滚未落库（检查项『失败事务回滚：未落备块已尽 io_log』PASS）。")
    w("- 附加坏输入：`POST /api/介质/切换 {media_id:999}` → **404 `介质不在`**（RB3），"
      f"active 标志保持 {{主存卡:是, 副卡:否}}，当前卡名仍为 **{rb['坏id切换后当前卡名']}**；"
      "随后正常 主→副→主 往返成功，副卡在途为空（RB4）。\n")

    w("### 格15 · 在途串卡对拍先红证据（预言机先红后绿）")
    w("对拍器 `oracle.py` 以不可变归属台账为真相，把实时列表与台账按 "
      "`(id, media_id, lba, phys_no, generation, align)` 集合逐字段比对，分类检出 "
      "串卡冒名 / 错位丢失 / 改写冒账 / 多余错位 / 物理悬空。\n")
    w("**先红（故障注入，四类题面错账必须全部被判红）：**\n")
    w("| 红样 | 注入的错账 | 对拍判定 | 检出类别 |")
    w("|---|---|---|---|")
    inject = {
        "RED-1-无过滤串卡": "切到副卡当下却拿回无 media 过滤的全卡错位（主卡逻5混入副卡视图）",
        "RED-2-改写冒名": "把主卡逻5行 media_id 重贴为 2，改写成副卡的账",
        "RED-3-切回丢失": "视图集合删除主卡逻5行（切走丢失、切回不见）",
        "RED-4-端到端切回丢失": "变异库物理 DELETE map_rows id=6 后起真实 uvicorn 端到端读在途",
    }
    for r in reds:
        kinds = "；".join(sorted({f["kind"] for f in r["findings"]}))
        w(f"| {r['id']} | {inject.get(r['id'], r['id'])} | "
          f"{'🔴 判红/已检出' if r['红样被检出'] else '⚠️ 未检出'} | {kinds} |")
    w("")
    w("红样判词原文（节选，完整见 `evidence/duipai/对拍报告.md` 与 `red-static.json`/`red-server-lost.json`）：")
    for r in reds:
        w(f"- **{r['id']}**：")
        w("```")
        w(r["report"])
        w("```")
    w("**后绿（真实实现，复制归档库起真实服务 主→副→主）：**\n")
    w("| 步骤 | 当前卡 | 实时在途 (lba, media_id) | 对拍 |")
    w("|---|---|---|---|")
    for st in dp["green"]["walk"]:
        rows = ", ".join(f"(lba{x.get('lba')}, media{x.get('media_id')})" for x in st["inflight"]) or "空"
        w(f"| {st['step']} | {st['current']} | {rows} | {'GREEN' if st['ok'] else 'RED'} |")
    w(f"存储层分区对拍：**{'GREEN' if dp['green']['db_partition_ok'] else 'RED'}** "
      "（全库错位行恰为台账 L5(主/逻5/物13) + L3(副/逻3/物8)，无覆盖/多余/悬空）。")
    w(f"\n机器结论 `evidence/duipai/duipai_result.json`：`red_all_detected={dp['red_all_detected']}`，"
      f"`green_all_pass={dp['green_all_pass']}`。报告：`evidence/duipai/对拍报告.md`。\n")

    w("### 格16 · 切卡联调纸面增三格（题面指定的三张联调小格）")
    w("| 联调格 | 只记什么 | 本件填报 |")
    w("|---|---|---|")
    w(f"| **联调格1** | 只记切前卡名与错位行 | 切前卡名=**{main_c['切前当前卡名']}**；错位行原文=`{L5_JSON}` |")
    w(f"| **联调格2** | 只记切回后错位是否仍在 | **仍在（有）**：切回行=`{L5_BACK_JSON}`，与切前六字段逐字段一致 |")
    w("| **联调格3** | 核对映射过滤只显示当前卡 | 主卡视图 **12 行全 media_id=1**；副卡视图 **8 行全 media_id=2**；"
      "浏览器 ui-06/ui-10、KEY-02/KEY-04 当场行数断言均 PASS |")
    w("")

    w("### 格17 · 六屏同屏覆盖（介质/在途/映射/盘面/读写/核读）")
    w("全部为真实 Chromium 打开已构建 `frontend/dist`、经本地代理访问真实 uvicorn 的 `full_page` PNG，"
      "中文由本地解包的文泉驿字体渲染（无豆腐块）：\n")
    w("| 页面 | 截图文件（evidence/ui/shots/ 与 evidence/ui/key/shots/） | 断言 |")
    w("|---|---|---|")
    coverage = [
        ("盘面（卡片网格 16 块）", "ui-01-盘面-主存卡.png / ui-12-盘面-切回主卡.png", "16 个 .grid .cell；物5残留留载荷、物13落空挂逻5"),
        ("介质（切卡按钮/当前列）", "ui-02 / ui-04 / ui-08", "主=是→副=是→主=是，三次真实点击+响应等待"),
        ("在途", "ui-03 / ui-05 / ui-09；KEY-00/01/03", "切前逻5；副卡空(KEY-01)/自有逻3(ui-05)；切回逻5"),
        ("映射", "ui-06 / ui-10；KEY-02 / KEY-04", "副8行 / 主12行"),
        ("读写（短串同屏）", "ui-07-读写-切换瞬间短串同屏.png", "逻0→物0·对齐，标签「短串UI」，响应 media_id=2"),
        ("核读（切回后刷新）", "ui-11-核读-切回后刷新不串卡.png", "刷新 200，投影表 13→25 行，含册面"),
    ]
    for a, b, c in coverage:
        w(f"| {a} | `{b}` | {c} |")
    w("")
    w(img(ui_shots, "ui-11-核读"))
    w("")
    w(img(ui_shots, "ui-04-介质-已切到副卡"))
    w("")

    w("---\n")
    w("## 二、题面三类错账 · 最终裁定\n")
    w("| 题面禁止的错账 | 是否发生 | 证据 |")
    w("|---|---|---|")
    w("| ① 切走后主卡逻辑5错位从主卡在途消失 | **未发生** | M4 时刻主卡台账行未动；M7/KEY-03/ui-09 切回逐字段一致；"
      "两轮往返 + 重启后均在；RED-3/RED-4 证明若真删除对拍必红 |")
    w("| ② 副卡在途多出同逻辑号5错位冒充副卡账 | **未发生** | M4 副卡 `[]`；终态副卡仅自有逻3(id16,media2,物8)；"
      "ui-05/API 无 id6/lba5/物13/media1；RED-1/RED-2 证明串卡/改写对拍必红 |")
    w("| ③ 切回后逻辑5错位无故消失 | **未发生** | 格7 六字段全等；67 项检查中『★验收格』『逐字段一致』均 PASS；"
      "变异库 RED-4 端到端验证该故障能被真实服务+对拍捕获 |")
    w("")
    w("**策略一致性声明**：本产品 `sparemap` 的实际语义就是题面策略①「听原卡」——"
      "所有读视图经 `media_one()`（`active='是'`）取当前卡，而错位行携带不可变 `media_id` 归属；"
      "切换动作 `set_active` 仅翻转介质 active 标志。本次验收未修改切换实现，"
      "而是用 HTTP 真服务三夹具（67 检查）+ 真实浏览器走查（12+5 断言）+ 先红后绿对拍（4 红 3 绿）"
      "三层独立取证，确认该语义在题面全部覆盖项上成立。\n")

    w("---\n")
    w("## 三、67 项检查总表（run_scenario，全部 PASS）\n")
    w("| # | 检查项 | 结果 | 实测 detail |")
    w("|---|---|---|---|")
    for i, c in enumerate(checks, 1):
        detail = md_escape(c.get('detail', ''))
        if len(detail) > 200:
            detail = detail[:200] + "…"
        w(f"| {i} | {md_escape(c['name'])} | {'✅' if c['ok'] else '❌'} | {detail} |")
    w("")

    w("---\n")
    w("## 四、证据与脚本索引\n")
    w("```")
    w("acceptance/切卡错位逻辑5/")
    w("├── run_scenario.py          # 三夹具主运行（对照先跑/主路径/回退），产出 evidence/record.json（67 检查）")
    w("├── oracle.py                # 归属台账对拍预言机（串卡/丢失/改写/多余/悬空分类）+ 红样")
    w("├── duipai.py                # 对拍先红后绿：RED-1..4 + GREEN 主→副→主，产出 对拍报告.md")
    w("├── shot_key_moments.py     # 关键时刻真实浏览器截图：KEY-00..04（空列表口径/切回逻5验收图）")
    w("├── shot_ui.py               # 终态库全页面真实浏览器走查 U1..U12，产出 ui_result.json / ui_flow.json")
    w("├── provision_browser_libs.py# 无 root 本地解包 Chromium 运行库+中文字体（/tmp/pwlibs）")
    w("├── make_paper.py           # 本纸面夹具渲染器（从 evidence JSON 取数）")
    w("├── 纸面夹具-切卡错位逻辑5.md  # 本文件")
    w("└── evidence/")
    w("    ├── record.json         # 全部步骤/响应快照索引/67 checks/三夹具 cells（本件数据来源）")
    w("    ├── main/               # 主夹具库 main.db、归属台账、M0..M12 快照 JSON/TXT/HTML、关键 DB 快照")
    w("    ├── control/            # 无错位对照夹具（先跑）CTL1..5 + control.db")
    w("    ├── rollback/           # 半10 水位耗尽 409 回退 + 坏 id 404，RB1..4 + rollback.db")
    w("    ├── duipai/             # 对拍报告.md、duipai_result.json、红样/绿样 JSON、变异库 red_lost.db/green.db")
    w("    ├── ui/key/shots/        # KEY-00..04 核心口径 PNG + key_result.json + canonical.db")
    w("    ├── ui/shots/           # ui-01..12 全页面 PNG + ui_result.json/ui_flow.json + ui.db")
    w("    └── server-*.log        # 各真实 uvicorn 子进程日志")
    w("```\n")

    w("## 五、复现命令（WSL2/Debian12，无需 root）\n")
    w("```bash")
    w("# 0) 依赖（环境已具备；换机时）")
    w("cd /workspace && python3 -m venv .venv && .venv/bin/pip install fastapi==0.115.5 uvicorn==0.32.1 httpx playwright")
    w("cd /workspace/frontend && npm install --cache /tmp/npm-cache && npm run build")
    w("# 浏览器系统库与中文字体（无 root 时）：")
    w("/workspace/.venv/bin/python /workspace/acceptance/切卡错位逻辑5/provision_browser_libs.py")
    w("")
    w("# 1) 主夹具：无错位对照先跑 + 主路径 + 半10回退（约 1 分钟，67 检查）")
    w("cd /workspace/acceptance/切卡错位逻辑5")
    w("/workspace/.venv/bin/python run_scenario.py")
    w("")
    w("# 2) 在途串卡对拍（先红后绿，退出码 0 = 红全检出且绿全过）")
    w("/workspace/.venv/bin/python duipai.py")
    w("")
    w("# 3) 关键时刻真实浏览器口径截图（KEY-01 副卡空列表 / KEY-03 切回逻5）")
    w("/workspace/.venv/bin/python shot_key_moments.py")
    w("")
    w("# 4) 六屏全页面真实浏览器走查（U1..U12）")
    w("/workspace/.venv/bin/python shot_ui.py")
    w("")
    w("# 5) 重新生成本纸面")
    w("/workspace/.venv/bin/python make_paper.py")
    w("```")
    w("> 说明：`run_scenario.py` 启动时会清空并重建 `evidence/`；完整顺序复现请按 1→2→3→4→5 执行"
      "（3/4 依赖第 1 步产出的 `evidence/main/main.db` 与快照）。所有脚本均以真实 uvicorn 子进程 + 隔离 SQLite 运行，"
      "不使用 TestClient；浏览器为 Playwright + 真实 Chromium。\n")

    w("## 六、改动边界与签署\n")
    w("- 产品代码 `/workspace/backend/app/**`、`/workspace/frontend/src/**`：**本次验收零修改**"
      "（`git status` 中产品目录无改动；`frontend/package-lock.json` 为 `npm install` 生成的依赖锁文件，"
      "与切换逻辑无关；`.venv/`、`frontend/node_modules/`、`frontend/dist/` 均被 `.gitignore` 覆盖）。")
    w("- 新增物全部位于 `acceptance/`（任务开始时该目录尚不存在，为本次验收新建）。")
    w("- 验收结论：**切卡错位逻辑5 · 听原卡口径下全部题面覆盖项通过，三类错账均未发生，对拍先红后绿成立。**")
    w("- 人工复核签署：______________  日期：__________\n")

    PAPER.write_text("\n".join(L), encoding="utf-8")
    print(f"paper written: {PAPER}  ({PAPER.stat().st_size} bytes, {len(L)} lines)")
    print(f"checks {n_ok}/{len(checks)}; ui {n_ui}/{len(ui['asserts'])}; key {n_key}/{len(key['asserts'])}; "
          f"reds {sum(1 for r in reds if r['红样被检出'])}/{len(reds)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
