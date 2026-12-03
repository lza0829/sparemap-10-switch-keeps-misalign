# 验收夹具 · 切卡错位逻辑5

对 `/workspace` 中 **sparemap（备块楔）** 介质映射系统执行验收场景
**「切卡错位逻辑5」** 的全套取证脚本与证据。

> **核心结论：通过。** 现有切换实现的语义即题面策略 **①听原卡**——
> 主存卡逻辑号 5 的半截错位行（`map_rows.id=6, media_id=1, lba=5, phys_no=13, generation=2, align=错位`）
> 始终只归属主卡：切到副卡当下在途为 `[]`（无错位对照夹具先跑确认副卡基线本就为空）；
> 切回主卡后该行六字段逐字不变。题面禁止的三类错账（切走主卡错位丢失 / 副卡冒出同逻5冒充 /
> 切回后无故消失）**均未发生**。
> 三层独立取证：HTTP 真服务三夹具 **67/67** 检查；真实浏览器走查 **UI 12/12 + KEY 5/5** 断言；
> 串卡对拍 **4 个红样全部判红、真实实现绿样全部 GREEN**（先红后绿）。

## 先读哪份文件

- **[`纸面夹具-切卡错位逻辑5.md`](纸面夹具-切卡错位逻辑5.md)** —— 核心交付物：
  按题面每一个"格"逐项填报（切前卡名、L5 原文、副卡当下截屏口径、切回有无、映射行数、
  短串、核读结论、两轮来回、半10回退、副卡自有错位、对拍先红证据、联调三格……），
  内嵌全部关键真实截图与 67 项检查总表、证据索引、复现命令。
- [`evidence/duipai/对拍报告.md`](evidence/duipai/对拍报告.md) —— 串卡对拍先红后绿完整判词。
- [`evidence/record.json`](evidence/record.json) —— 全部 HTTP 步骤、响应快照索引、67 项检查、三夹具纸面格数据。

## 脚本（均不修改产品代码）

| 脚本 | 作用 | 产物 |
|---|---|---|
| `run_scenario.py` | 无错位对照先跑 → 主路径（L5 半截/切换/短串/切回/映射/核读/副卡L3/两轮/重启）→ 半10水位409回退 | `evidence/record.json`、`evidence/{control,main,rollback}/` |
| `oracle.py` | 归属台账对拍预言机 + 红样构造 | 被 `duipai.py` 引用 |
| `duipai.py` | RED-1..4 故障注入（含变异库真实服务端到端）+ GREEN 主→副→主 | `evidence/duipai/对拍报告.md`、`duipai_result.json` |
| `shot_key_moments.py` | 关键时刻真实浏览器截图 KEY-00..04（**KEY-01 副卡空列表口径、KEY-03 切回逻5**） | `evidence/ui/key/` |
| `shot_ui.py` | 终态库六屏真实浏览器走查 U1..U12（盘面/介质/在途/映射/读写/核读） | `evidence/ui/` |
| `make_paper.py` | 从 evidence JSON 渲染纸面夹具 | `纸面夹具-切卡错位逻辑5.md` |
| `provision_browser_libs.py` | 无 root 时本地解包 Chromium 运行库与中文字体到 `/tmp/pwlibs` | `/tmp/pwlibs/` |
| `serverkit.py` | 共享工具：真实 uvicorn 子进程、Recorder、快照、HTML 口径卡、DB 快照 | — |

## 一键顺序复现

```bash
cd /workspace/acceptance/切卡错位逻辑5
/workspace/.venv/bin/python run_scenario.py       # 67 检查；会重建 evidence/
/workspace/.venv/bin/python duipai.py             # 对拍先红后绿
/workspace/.venv/bin/python shot_key_moments.py   # 关键口径截图
/workspace/.venv/bin/python shot_ui.py            # 六屏走查截图
/workspace/.venv/bin/python make_paper.py         # 重新渲染纸面
```

环境前提：`/workspace/.venv`（fastapi/uvicorn/httpx/playwright）、
`/workspace/frontend/dist`（已 `npm run build`）、`/tmp/pwlibs`（浏览器库与字体，
由 `provision_browser_libs.py` 准备；`shot_*.py` 会自动注入其环境变量）。

## 边界

- 未修改 `/workspace/backend/app/**` 与 `/workspace/frontend/src/**` 任何一行；
  题面"切换实现不写"得到严格遵守——所有验证只通过既有 HTTP 接口、只读核对数据库、浏览器真实操作。
- 本目录全部内容为验收夹具与取证物；`evidence/` 下的 `.db`/`.log`/`.png`/`.json` 均为当场证据，原样保留。
