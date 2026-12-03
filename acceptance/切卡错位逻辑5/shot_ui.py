# -*- coding: utf-8 -*-
"""
真实浏览器 UI 取证（Playwright + 已构建的 frontend/dist + 真实 uvicorn）。

本脚本使用『主场景归档终态库』 evidence/main/main.db 的副本 evidence/ui/ui.db
（终态：主卡在途=[逻5 5/13/2/错位]，副卡在途=[逻3 3/8/2/错位]，
  即 M10 副卡自造错位之后、两轮来回之后的状态），因此：

- U1/U12 盘面：Face 页是 section.sheet .grid .cell 卡片（主卡16块），不是表格；
- U3/U9 主卡视角：逻辑号5 行 5/13/2/错位 切前确认、切回仍在；
- U5 副卡视角（终态口径）：副卡只显示其『自有』逻3 行 3/8/2/错位，
  绝无主卡逻5(5/13) 串卡——这是比空列表更强的同屏不串卡证据；
  『切到副卡当下空列表 + 空态文案』的规范早期时刻由 shot_key_moments.py
  的 KEY-01 真实截图专门固化（canonical.db 只造了主卡逻5）；
- U6/U10 映射过滤随当前卡：副8行 / 主12行；
- U7 读写同屏：在副卡插入短串『短串UI』（lba0 直写物0）；
- U11 核读刷新（夹在切回主卡之后）。

- 起真实后端（127.0.0.1:<port>）+ 本地代理（/api/* 转发，其余服务 frontend/dist，SPA 回退）
- 产物：evidence/ui/shots/*.png、evidence/ui/ui_flow.json、ui_result.json
"""
from __future__ import annotations

import json
import mimetypes
import os
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

from serverkit import EVID, HERE, Server, copy_db, free_port, now_iso, write_json

FRONTEND_DIST = Path("/workspace/frontend/dist")
UI_DIR = EVID / "ui"
SHOTS = UI_DIR / "shots"
MAIN_DB = EVID / "main" / "main.db"

# 本地解包的 Chromium 运行库（由 provision_browser_libs.py 准备）
PWLIB_ROOT = Path("/tmp/pwlibs/root")
BROWSER_ENV_READY = PWLIB_ROOT.exists()


def setup_browser_env() -> None:
    if not BROWSER_ENV_READY:
        return
    lib_dirs = [PWLIB_ROOT / "usr/lib/x86_64-linux-gnu",
                PWLIB_ROOT / "lib/x86_64-linux-gnu", PWLIB_ROOT / "usr/lib"]
    ld = ":".join(str(p) for p in lib_dirs if p.exists())
    os.environ["LD_LIBRARY_PATH"] = ld + ":" + os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["FONTCONFIG_FILE"] = "/tmp/pwlibs/fonts.conf"
    os.environ["PLAYWRIGHT_NODEJS_PATH"] = "/usr/local/bin/node"


def make_proxy(api_root: str, dist: Path):
    class ProxyHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _proxy_api(self):
            length = int(self.headers.get("Content-Length", 0) or 0)
            body = self.rfile.read(length) if length else b""
            headers = {k: v for k, v in self.headers.items()
                       if k.lower() not in ("host", "content-length", "connection", "accept-encoding")}
            try:
                with httpx.Client(timeout=60, follow_redirects=True) as client:
                    resp = client.request(self.command, api_root + self.path,
                                          content=body, headers=headers)
            except Exception as e:
                payload = json.dumps({"detail": f"proxy error: {e}"}).encode()
                self.send_response(502)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self.send_response(resp.status_code)
            ctype = resp.headers.get("content-type", "application/json; charset=utf-8")
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(resp.content)))
            self.end_headers()
            self.wfile.write(resp.content)

        def _serve_static(self):
            parsed = urlparse(self.path)
            rel = parsed.path.lstrip("/") or "index.html"
            fp = (dist / rel)
            if not fp.is_file():
                fp = dist / "index.html"  # SPA 路由回退
            data = fp.read_bytes()
            ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
            if fp.suffix == ".js":
                ctype = "text/javascript; charset=utf-8"
            elif fp.suffix == ".css":
                ctype = "text/css; charset=utf-8"
            elif fp.suffix == ".html":
                ctype = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.split("?", 1)[0].startswith("/api/"):
                self._proxy_api()
            else:
                self._serve_static()

        def do_POST(self):
            if self.path.split("?", 1)[0].startswith("/api/"):
                self._proxy_api()
            else:
                self.send_error(405)

    return ThreadingHTTPServer(("127.0.0.1", 0), ProxyHandler)


def cell_text(page, row_locator, idx: int) -> str:
    return row_locator.locator("td").nth(idx).inner_text().strip()


def main() -> int:
    if not FRONTEND_DIST.is_dir():
        print("前端未构建：先在 /workspace/frontend 执行 npm run build")
        return 2
    UI_DIR.mkdir(parents=True, exist_ok=True)
    # 清掉上一轮截图，保证 shots 目录就是本次走查产物（旧的名不副实 ui-05 一并清除）
    shutil.rmtree(SHOTS, ignore_errors=True)
    SHOTS.mkdir(parents=True, exist_ok=True)

    ui_db = UI_DIR / "ui.db"
    for suf in ("", "-wal", "-shm"):
        p = Path(str(ui_db) + suf)
        if p.exists():
            p.unlink()
    copy_db(MAIN_DB, ui_db)

    api_port = free_port(12726)
    srv = Server(ui_db, api_port, "ui-backend")
    srv.start(fresh=False)
    proxy = make_proxy(f"http://127.0.0.1:{api_port}", FRONTEND_DIST)
    proxy_port = proxy.server_address[1]
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{proxy_port}"
    print(f"UI 代理: {base} -> api {srv.base}  (ui db={ui_db})")

    flow: list[dict] = []
    asserts: list[dict] = []
    hard_fail: list[str] = []
    page = None
    browser = None
    result = {"at": now_iso(), "base": base, "api": srv.base,
              "flow": flow, "asserts": asserts, "hard_fail": hard_fail}

    def record(step: str, url: str, shot: str | None, extra: dict | None = None):
        item = {"step": step, "url": url, "shot": shot, "at": now_iso()}
        if extra:
            item.update(extra)
        flow.append(item)
        print(f"[shot] {step} -> {shot}")

    def expect(cid: str, name: str, cond, detail: str = ""):
        ok = bool(cond)
        asserts.append({"id": cid, "name": name, "ok": ok, "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] UI-{cid} {name} | {detail}")
        return ok

    try:
        # 后端与代理先以干净环境启动；浏览器库环境在启动 Playwright 前再注入
        setup_browser_env()
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True,
                                        args=["--no-sandbox", "--disable-dev-shm-usage",
                                              "--disable-gpu", "--force-color-profile=srgb"])
            page = browser.new_page(viewport={"width": 1440, "height": 1000},
                                    device_scale_factor=1)
            page.set_default_timeout(20000)

            def shoot(name: str) -> str:
                path = SHOTS / name
                page.screenshot(path=str(path), full_page=True)
                return str(path.relative_to(HERE))

            def goto(path: str, wait_ms: int = 600):
                page.goto(base + path, wait_until="networkidle")
                page.wait_for_timeout(wait_ms)

            def sheet_text() -> str:
                try:
                    return page.locator("section.sheet").first.inner_text(timeout=5000)
                except Exception:
                    return page.inner_text("body")[:2000]

            def tbody_rows():
                return page.locator("section.sheet table tbody tr")

            def row_cells_list(n: int):
                loc = tbody_rows()
                return [[loc.nth(i).locator("td").nth(j).inner_text().strip()
                         for j in range(4)] for i in range(n)]

            def api_get(path: str):
                with httpx.Client(timeout=15) as c:
                    r = c.get(srv.base + path)
                    r.raise_for_status()
                    return r.json()

            def switch_card(card_name: str, cid: str):
                goto("/media", 400)
                rows = tbody_rows()
                rows.nth(0).wait_for()
                target = page.locator("section.sheet table tbody tr").filter(has_text=card_name).first
                before = cell_text(page, target, 3)
                with page.expect_response(
                        lambda r: "/api/介质/切换" in unquote(r.url) and r.status == 200,
                        timeout=15000) as ri:
                    target.get_by_role("button", name="切到这张").click()
                ri.value
                name_lit = json.dumps(card_name, ensure_ascii=False)
                page.wait_for_function(
                    "[...document.querySelectorAll('section.sheet table tbody tr')].some(tr => "
                    f"tr.innerText.includes({name_lit}) && "
                    "tr.querySelectorAll('td')[3]?.innerText.trim()==='是')",
                    timeout=10000)
                after_row = page.locator("section.sheet table tbody tr").filter(has_text=card_name).first
                after = cell_text(page, after_row, 3)
                expect(cid, f"UI 点击切换到 {card_name} 成功（当前列 否→是）",
                       after == "是", f"{card_name} 当前列 before={before} after={after}")

            # U1 盘面（初始=主存卡，归档库终态）：Face 是 .grid .cell 卡片
            goto("/")
            n_face = page.locator("section.sheet .grid .cell").count()
            shot = shoot("ui-01-盘面-主存卡.png")
            record("U1 盘面（主存卡）", base + "/", shot, {"盘面卡片数": n_face, "文本摘录": sheet_text()[:600]})
            expect("U1", "盘面渲染主卡16个物理块卡片(12数据+4备)", n_face == 16, f"cells={n_face}")

            # U2 介质页切前
            goto("/media")
            n_media = tbody_rows().count()
            main_current = cell_text(page, page.locator("tbody tr").filter(has_text="主存卡").first, 3)
            shot = shoot("ui-02-介质-切前-主存卡当前.png")
            record("U2 介质页切前", base + "/media", shot,
                   {"介质行数": n_media, "主存卡当前列": main_current, "文本摘录": sheet_text()[:800]})
            expect("U2", "介质页两张卡且主存卡当前=是", n_media == 2 and main_current == "是",
                   f"rows={n_media} 主当前={main_current}")

            # U3 在途切前确认：主卡逻辑5错位
            goto("/inflight")
            page.wait_for_selector("section.sheet table tbody tr", timeout=10000)
            inf_pre = sheet_text()
            n_inf_pre = tbody_rows().count()
            cells_pre = row_cells_list(n_inf_pre)
            shot = shoot("ui-03-在途-切前确认-主卡逻辑5.png")
            record("U3 在途切前确认（主卡逻5）", base + "/inflight", shot,
                   {"在途行数": n_inf_pre, "行单元格": cells_pre, "列表文本": inf_pre})
            expect("U3", "UI 在途切前显示且仅显示逻辑号5错位行(5/13/2/错位)",
                   n_inf_pre == 1 and cells_pre == [["5", "13", "2", "错位"]],
                   json.dumps(cells_pre, ensure_ascii=False))

            # U4 介质页真实点击切到副卡
            switch_card("副卡", "U4")
            shot = shoot("ui-04-介质-已切到副卡.png")
            record("U4 介质点击切到副卡", base + "/media", shot, {"切换后": "副卡当前列=是"})

            # U5 ★切到副卡当下在途列表（终态归档库口径：副卡自有逻3，不得串主卡逻5）
            goto("/inflight", 800)
            n_inf_fu = tbody_rows().count()
            cells_fu = row_cells_list(n_inf_fu)
            inf_fu = sheet_text()
            api_cur_fu = api_get("/介质/当前")
            api_inf_fu = api_get("/在途")
            shot = shoot("ui-05-在途-切到副卡当下-自有逻3不串主卡逻5.png")
            record("U5 ★切到副卡当下在途（终态口径：自有逻3不串主卡）", base + "/inflight", shot,
                   {"在途行数": n_inf_fu, "行单元格": cells_fu,
                    "API当前卡": api_cur_fu, "API在途": api_inf_fu, "列表文本": inf_fu})
            fu_api_ok = (all(r.get("media_id") == 2 for r in api_inf_fu)
                         and not any(r.get("lba") == 5 or r.get("phys_no") == 13
                                    or r.get("id") == 6 for r in api_inf_fu))
            expect("U5", "★UI+API 切到副卡当下只见副卡自有逻3(3/8/2/错位)，无主卡逻5(5/13/map6)串卡",
                   n_inf_fu == 1 and cells_fu == [["3", "8", "2", "错位"]] and fu_api_ok,
                   f"cells={json.dumps(cells_fu, ensure_ascii=False)} api={json.dumps(api_inf_fu, ensure_ascii=False)}")

            # U6 映射页随当前卡：副卡 8 行
            goto("/map", 700)
            page.wait_for_selector("section.sheet table tbody tr", timeout=10000)
            n_map_fu = tbody_rows().count()
            map_fu = sheet_text()
            shot = shoot("ui-06-映射-副卡8行.png")
            record("U6 映射过滤（副卡）", base + "/map", shot,
                   {"映射行数": n_map_fu, "列表文本": map_fu[:1200]})
            expect("U6", "UI 映射页在副卡下只显示8行", n_map_fu == 8, f"rows={n_map_fu}")

            # U7 读写同屏：切换瞬间插入短串（Io 载荷 input 无 type 属性，用 form-line 第2个 input）
            goto("/io", 500)
            form_inputs = page.locator("section.sheet .form-line input")
            form_inputs.nth(0).fill("0")   # type=number 的逻辑号输入
            form_inputs.nth(1).fill("短串UI")  # 无 type 的载荷输入
            with page.expect_response(lambda r: "/api/读写/写入" in unquote(r.url) and r.status == 200,
                                      timeout=15000) as ri:
                page.get_by_role("button", name="写入", exact=True).click()
            write_resp = ri.value.json()
            page.locator(".tag", has_text="短串UI").wait_for(timeout=8000)
            io_text = sheet_text()
            shot = shoot("ui-07-读写-切换瞬间短串同屏.png")
            record("U7 读写同屏插入短串", base + "/io", shot,
                   {"写入响应": write_resp, "面板文本": io_text[:600]})
            expect("U7", "UI 短串写入落在当前副卡 lba0→物0 对齐(media_id=2)",
                   write_resp.get("media_id") == 2 and write_resp.get("lba") == 0
                   and write_resp.get("phys_no") == 0 and write_resp.get("payload") == "短串UI"
                   and write_resp.get("align") == "对齐",
                   json.dumps(write_resp, ensure_ascii=False))

            # U8 切回主卡
            switch_card("主存卡", "U8")
            shot = shoot("ui-08-介质-切回主卡.png")
            record("U8 介质点击切回主存卡", base + "/media", shot, {"切换后": "主存卡当前列=是"})

            # U9 ★切回主卡后逻辑5错位有无（验收最后一格）
            goto("/inflight", 800)
            page.wait_for_selector("section.sheet table tbody tr", timeout=10000)
            n_inf_back = tbody_rows().count()
            cells_back = row_cells_list(n_inf_back)
            inf_back = sheet_text()
            api_cur_back = api_get("/介质/当前")
            api_inf_back = api_get("/在途")
            shot = shoot("ui-09-在途-切回主卡-逻辑5仍在-验收格.png")
            record("U9 ★切回主卡后逻辑号5错位（验收格）", base + "/inflight", shot,
                   {"在途行数": n_inf_back, "行单元格": cells_back,
                    "API当前卡": api_cur_back, "API在途": api_inf_back,
                    "列表文本": inf_back})
            expect("U9", "★UI+API 切回主卡后逻辑号5错位原样仍在(5/13/2/错位, map_id=6, media1)",
                   n_inf_back == 1 and cells_back == [["5", "13", "2", "错位"]]
                   and any(r.get("id") == 6 and r.get("media_id") == 1 and r.get("lba") == 5
                           and r.get("phys_no") == 13 and r.get("generation") == 2
                           and r.get("align") == "错位" for r in api_inf_back)
                   and api_cur_back.get("name") == "主存卡",
                   f"cells={json.dumps(cells_back, ensure_ascii=False)} api={json.dumps(api_inf_back, ensure_ascii=False)}")

            # U10 映射过滤：主卡 12 行
            goto("/map", 700)
            page.wait_for_selector("section.sheet table tbody tr", timeout=10000)
            n_map_main = tbody_rows().count()
            map_main = sheet_text()
            shot = shoot("ui-10-映射-切回主卡-12行.png")
            record("U10 映射过滤（切回主卡）", base + "/map", shot,
                   {"映射行数": n_map_main, "列表文本": map_main[:1600]})
            expect("U10", "UI 映射页切回主卡后显示12行且含逻5错位→物13",
                   n_map_main == 12 and "错位" in map_main and "13" in map_main,
                   f"rows={n_map_main}")

            # U11 核读刷新（夹在切回之后）
            goto("/verify", 600)
            n_verify_before = tbody_rows().count()
            with page.expect_response(lambda r: "/api/核读/刷新" in unquote(r.url) and r.status == 200,
                                      timeout=20000) as ri:
                page.get_by_role("button", name="刷新投影").click()
            ri.value
            page.wait_for_timeout(1200)
            n_verify_after = tbody_rows().count()
            verify_text = sheet_text()
            shot = shoot("ui-11-核读-切回后刷新不串卡.png")
            record("U11 核读刷新（切回主卡之后）", base + "/verify", shot,
                   {"刷新前行数": n_verify_before, "刷新后行数": n_verify_after,
                    "表格文本摘录": verify_text[:1500]})
            expect("U11", "UI 核读刷新成功且投影表有行（当前主卡，册面投影）",
                   n_verify_after >= 12 and "册面" in verify_text,
                   f"before={n_verify_before} after={n_verify_after}")

            # U12 回盘面（切回主卡后）
            goto("/", 600)
            n_face_back = page.locator("section.sheet .grid .cell").count()
            shot = shoot("ui-12-盘面-切回主卡.png")
            record("U12 盘面（切回主卡后）", base + "/", shot, {"盘面卡片数": n_face_back})
            expect("U12", "切回主卡后盘面仍渲染16个物理块卡片", n_face_back == 16,
                   f"cells={n_face_back}")

            browser.close()
            browser = None
    except Exception as e:
        hard_fail.append(repr(e))
        print("UI 走查异常:", repr(e))
        try:
            if page is not None:
                page.screenshot(path=str(SHOTS / "ui-ERROR.png"), full_page=True)
        except Exception:
            pass
    finally:
        try:
            if browser is not None:
                browser.close()
        except Exception:
            pass
        proxy.shutdown()
        srv.stop()
        result["all_ok"] = all(a["ok"] for a in asserts) and not hard_fail
        result["shots"] = sorted(str(p.relative_to(HERE)) for p in SHOTS.glob("*.png"))
        write_json(UI_DIR / "ui_result.json", result)
        write_json(UI_DIR / "ui_flow.json", flow)
        print(f"\nUI 断言 {len(asserts)} 项，失败 {sum(1 for a in asserts if not a['ok'])}；"
              f"硬异常 {len(hard_fail)}；截图 {len(result['shots'])} 张")
        print("UI 总判定:", "OK" if result["all_ok"] else "FAILED")
    return 0 if result["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
