# -*- coding: utf-8 -*-
"""
关键时刻真实浏览器截图（题面主路径的两个核心口径格）：

用一个『只在主卡制造了逻辑号5错位、副卡干净』的规范库 canonical.db
（复现 run_scenario 主场景 M1 之后、M3 切换之前的状态），
驱动真实构建的前端 + 真实后端，真实点击切卡：
  KEY-00 切前主卡在途：5 | 13 | 2 | 错位
  KEY-01 ★切到副卡当下在途：空列表 + 空态文案（截屏口径，当场截取）
  KEY-02 副卡映射：8 行
  KEY-03 ★切回主卡后在途：5 | 13 | 2 | 错位 仍在（验收最后一格）
  KEY-04 切回主卡映射：12 行
产物：evidence/ui/key/*.png、evidence/ui/key_result.json
"""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from urllib.parse import unquote

from serverkit import EVID, Recorder, Server, free_port, now_iso, write_json
from shot_ui import FRONTEND_DIST, make_proxy, setup_browser_env

KEY_DIR = EVID / "ui" / "key"
SHOTS = KEY_DIR / "shots"
CANON_DB = KEY_DIR / "canonical.db"
L5_PAYLOAD = "切卡错位逻辑5"


def row_cells(page, idx: int = 0):
    row = page.locator("section.sheet table tbody tr").nth(idx)
    return [row.locator("td").nth(i).inner_text().strip() for i in range(4)]


def main() -> int:
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    if CANON_DB.exists():
        CANON_DB.unlink()
    for suf in ("-wal", "-shm"):
        p = Path(str(CANON_DB) + suf)
        if p.exists():
            p.unlink()

    # 1) 构造规范早期状态：全新库 + 主卡半截逻5
    setup_port = free_port(12727)
    setup_srv = Server(CANON_DB, setup_port, "key-setup")
    setup_srv.start()
    rec = Recorder(setup_srv, KEY_DIR)
    try:
        r, _ = rec.post("KEY-造逻5", "/读写/半截", {"lba": 5, "payload": L5_PAYLOAD},
                        snap="key_setup_l5")
        assert r.status_code == 200, r.text
        r, _ = rec.inflight("KEY-造后确认", snap="key_setup_inflight")
        assert any(x["lba"] == 5 and x["align"] == "错位" for x in r.json())
    finally:
        rec.close()
        setup_srv.stop()

    # 2) 起只读该规范库的后端 + 静态代理
    api_port = free_port(12728)
    srv = Server(CANON_DB, api_port, "key-backend")
    srv.start(fresh=False)
    proxy = make_proxy(f"http://127.0.0.1:{api_port}", FRONTEND_DIST)
    proxy_port = proxy.server_address[1]
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{proxy_port}"
    print(f"KEY UI: {base} -> {srv.base}")

    result = {"at": now_iso(), "base": base, "shots": [], "asserts": []}

    def check(cid, name, cond, detail=""):
        ok = bool(cond)
        result["asserts"].append({"id": cid, "name": name, "ok": ok, "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] KEY-{cid} {name} | {detail}")
        return ok

    setup_browser_env()
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True,
                                        args=["--no-sandbox", "--disable-dev-shm-usage",
                                              "--disable-gpu", "--force-color-profile=srgb"])
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
            page.set_default_timeout(20000)

            def shoot(name):
                path = SHOTS / name
                page.screenshot(path=str(path), full_page=True)
                rel = str(path.relative_to(EVID.parent))
                result["shots"].append(rel)
                print("shot:", rel)

            def goto(path, wait=700):
                page.goto(base + path, wait_until="networkidle")
                page.wait_for_timeout(wait)

            def switch_to(card):
                goto("/media", 400)
                target = page.locator("section.sheet table tbody tr").filter(has_text=card).first
                with page.expect_response(
                        lambda r: "/api/介质/切换" in unquote(r.url) and r.status == 200) as ri:
                    target.get_by_role("button", name="切到这张").click()
                ri.value
                import json as _json
                page.wait_for_function(
                    "[...document.querySelectorAll('section.sheet table tbody tr')].some(tr => "
                    f"tr.innerText.includes({_json.dumps(card, ensure_ascii=False)}) && "
                    "tr.querySelectorAll('td')[3]?.innerText.trim()==='是')", timeout=10000)

            # KEY-00 切前：主卡在途逻5
            goto("/inflight", 800)
            page.wait_for_selector("section.sheet table tbody tr")
            cells_pre = row_cells(page)
            n_pre = page.locator("section.sheet table tbody tr").count()
            shoot("KEY-00-切前-主卡在途-逻辑5.png")
            check("00", "切前主卡在途唯一行=5/13/2/错位",
                  n_pre == 1 and cells_pre == ["5", "13", "2", "错位"], str(cells_pre))

            # 切到副卡 → KEY-01 当下空列表
            switch_to("副卡")
            goto("/inflight", 900)
            try:
                page.locator("text=现在没有错位的映射。").wait_for(timeout=8000)
                empty_visible = True
            except Exception:
                empty_visible = False
            n_fu = page.locator("section.sheet table tbody tr").count()
            fu_text = page.locator("section.sheet").first.inner_text()
            shoot("KEY-01-切到副卡当下-在途为空-截屏口径.png")
            check("01", "★切到副卡当下在途0行+空态文案（听原卡）",
                  n_fu == 0 and empty_visible, f"rows={n_fu} empty={empty_visible} text={fu_text[:120]!r}")

            # KEY-02 副卡映射 8 行
            goto("/map", 700)
            page.wait_for_selector("section.sheet table tbody tr")
            n_fu_map = page.locator("section.sheet table tbody tr").count()
            shoot("KEY-02-副卡映射-8行.png")
            check("02", "副卡映射只显示副卡8行", n_fu_map == 8, f"rows={n_fu_map}")

            # 切回主卡 → KEY-03 逻5仍在
            switch_to("主存卡")
            goto("/inflight", 900)
            page.wait_for_selector("section.sheet table tbody tr")
            cells_back = row_cells(page)
            n_back = page.locator("section.sheet table tbody tr").count()
            shoot("KEY-03-切回主卡-逻辑5仍在-验收格.png")
            check("03", "★切回主卡后逻辑5错位仍在且逐格一致=5/13/2/错位",
                  n_back == 1 and cells_back == ["5", "13", "2", "错位"], str(cells_back))

            # KEY-04 切回主卡映射 12 行
            goto("/map", 700)
            page.wait_for_selector("section.sheet table tbody tr")
            n_main_map = page.locator("section.sheet table tbody tr").count()
            shoot("KEY-04-切回主卡-映射12行.png")
            check("04", "切回主卡映射过滤显示12行", n_main_map == 12, f"rows={n_main_map}")

            browser.close()
        result["all_ok"] = all(a["ok"] for a in result["asserts"])
        write_json(KEY_DIR / "key_result.json", result)
        print(f"\nKEY 截图断言 {len(result['asserts'])} 项，全部通过={result['all_ok']}")
        return 0 if result["all_ok"] else 1
    finally:
        proxy.shutdown()
        srv.stop()


if __name__ == "__main__":
    sys.exit(main())
