# -*- coding: utf-8 -*-
"""切卡错位逻辑5 —— 夹具共享工具。

只驱动 /workspace/backend 既有实现（真实 uvicorn + 真实 SQLite），
不修改任何切换/在途/映射产品代码。
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
ACCEPT = HERE.parent
WORKSPACE = ACCEPT.parent
BACKEND = WORKSPACE / "backend"
VENV_PY = WORKSPACE / ".venv" / "bin" / "python"
EVID = HERE / "evidence"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def free_port(preferred: int) -> int:
    """返回一个可用端口：优先 preferred，被占则让内核分配。"""
    import socket

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", preferred))
        return preferred
    except OSError:
        s.close()
        s2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s2.bind(("127.0.0.1", 0))
        port = s2.getsockname()[1]
        s2.close()
        return port
    finally:
        try:
            s.close()
        except Exception:
            pass


class Server:
    """启动一个指向隔离 DB 的真实 uvicorn 进程。"""

    def __init__(self, db_path: Path, port: int, tag: str):
        self.db_path = Path(db_path)
        self.port = port
        self.tag = tag
        self.base = f"http://127.0.0.1:{port}/api"
        self.proc: subprocess.Popen | None = None
        self.log_path = EVID / f"server-{tag}.log"

    def _fresh_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        for p in (self.db_path, Path(str(self.db_path) + "-wal"), Path(str(self.db_path) + "-shm")):
            if p.exists():
                p.unlink()

    def start(self, fresh: bool = True) -> "Server":
        EVID.mkdir(parents=True, exist_ok=True)
        if fresh:
            self._fresh_db()
        env = os.environ.copy()
        env["SPAREMAP_DB"] = str(self.db_path)
        env["PYTHONUNBUFFERED"] = "1"
        log_f = open(self.log_path, "wb")
        self._log_f = log_f
        self.proc = subprocess.Popen(
            [str(VENV_PY), "-m", "uvicorn", "app.main:app",
             "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=str(BACKEND),
            env=env,
            stdout=log_f,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 40
        last = None
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"uvicorn {self.tag} 提前退出，见 {self.log_path}")
            try:
                r = httpx.get(f"{self.base}/健康", timeout=2)
                if r.status_code == 200:
                    return self
            except Exception as e:  # 启动中
                last = e
            time.sleep(0.4)
        raise TimeoutError(f"uvicorn {self.tag} 40s 内未就绪: {last}; log={self.log_path}")

    def stop(self) -> None:
        if self.proc is None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)
        try:
            self._log_f.close()
        except Exception:
            pass
        self.proc = None
        # 干净关闭后把 WAL 并入主库，便于归档/复制
        try:
            checkpoint(self.db_path)
        except Exception:
            pass

    def __enter__(self) -> "Server":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


def checkpoint(db_path: Path) -> None:
    con = sqlite3.connect(str(db_path), timeout=10)
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.commit()
    finally:
        con.close()


def copy_db(src: Path, dst: Path) -> None:
    """把 WAL 库一致性复制到 dst（先 checkpoint 再拷三个文件中的主库）。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    checkpoint(src)
    shutil.copy2(src, dst)
    for suf in ("-wal", "-shm"):
        p = Path(str(src) + suf)
        if p.exists():
            shutil.copy2(p, Path(str(dst) + suf))


def db_snapshot(db_path: Path) -> dict:
    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    out: dict[str, list[dict]] = {}
    try:
        for table in ("media", "blocks", "map_rows", "io_log", "trail_events",
                      "erase_jobs", "verify_proj", "block_rules"):
            rows = con.execute(f"SELECT * FROM {table}").fetchall()
            out[table] = [dict(r) for r in rows]
    finally:
        con.close()
    return out


def db_query(db_path: Path, sql: str, args: tuple = ()) -> list[dict]:
    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def render_inflight_text(rows: list[dict]) -> str:
    """按前端 Inflight.jsx 的列口径渲染在途列表（逻辑号/物理号/代次/对齐）。"""
    lines = ["逻辑号\t物理号\t代次\t对齐"]
    if not rows:
        lines.append("（0 行）")
        return "\n".join(lines)
    for r in sorted(rows, key=lambda x: x["lba"]):
        lines.append(f"{r['lba']}\t{r['phys_no']}\t{r['generation']}\t{r['align']}")
    return "\n".join(lines)


def render_map_text(rows: list[dict]) -> str:
    lines = ["逻辑号\t物理号\t代次\t对齐"]
    for r in sorted(rows, key=lambda x: x["lba"]):
        lines.append(f"{r['lba']}\t{r['phys_no']}\t{r['generation']}\t{r['align']}")
    return "\n".join(lines)


def html_snapshot(title: str, rows: list[dict], columns: list[str],
                  empty_text: str, meta: dict, out_path: Path) -> Path:
    """生成与前端表格同列的静态『列表截屏口径卡』HTML（可直接浏览器打开/截图）。"""
    import html as _html

    def cell(r, k):
        v = r.get(k, "")
        return _html.escape("" if v is None else str(v))

    head = "".join(f"<th>{_html.escape(c)}</th>" for c in columns)
    if rows:
        body = "\n".join(
            "<tr>" + "".join(f"<td>{cell(r, k)}</td>" for k in
                             ("lba", "phys_no", "generation", "align") if k in r or True)
            + "</tr>"
            for r in sorted(rows, key=lambda x: x.get("lba", 0))
        )
        # 上面的列映射对映射/在途四列足够；若列不同则按 columns 顺序取键
        keys = {"逻辑号": "lba", "物理号": "phys_no", "代次": "generation",
                "对齐": "align", "介质id": "media_id"}
        body = "\n".join(
            "<tr>" + "".join(f"<td>{cell(r, keys.get(c, c))}</td>" for c in columns) + "</tr>"
            for r in sorted(rows, key=lambda x: x.get("lba", 0))
        )
        empty = ""
    else:
        body = ""
        empty = f'<p class="empty">{_html.escape(empty_text)}</p>'
    meta_rows = "".join(f"<tr><th>{_html.escape(k)}</th><td>{_html.escape(str(v))}</td></tr>"
                        for k, v in meta.items())
    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{_html.escape(title)}</title>
<style>
body{{font-family:"Noto Sans CJK SC","Microsoft YaHei",sans-serif;background:#14181f;color:#e6e6e6;margin:32px;}}
.card{{background:#1d232d;border:1px solid #33404f;border-radius:10px;padding:22px 26px;max-width:900px;}}
h2{{margin:0 0 4px;font-size:22px;}}
.sub{{color:#9fb0c3;font-size:13px;margin-bottom:14px;}}
table{{border-collapse:collapse;width:100%;margin-top:10px;background:#171c24;}}
th,td{{border:1px solid #33404f;padding:8px 12px;text-align:left;font-size:15px;}}
th{{background:#243040;color:#cfe3ff;}}
tr:nth-child(even) td{{background:#1a2029;}}
.empty{{color:#ffd479;font-size:15px;padding:10px 2px;}}
.meta{{margin-top:18px;font-size:13px;}}
.meta th{{width:160px;background:#202836;}}
.badge{{display:inline-block;background:#3a2f12;color:#ffd479;border:1px solid #6b5520;border-radius:6px;padding:2px 10px;font-size:12px;margin-left:8px;}}
</style></head>
<body><div class="card">
<h2>{_html.escape(title)}<span class="badge">实时列表口径快照 · 非事后记忆</span></h2>
<div class="sub">sparemap / 备块楔 · 切卡错位逻辑5 纸面夹具取证</div>
{empty}
<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>
<table class="meta"><tbody>{meta_rows}</tbody></table>
</div></body></html>"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path


class Recorder:
    """记录每一次 HTTP 调用，并可把关键响应落盘为快照。"""

    def __init__(self, server: Server, fixture_dir: Path):
        self.srv = server
        self.c = httpx.Client(base_url=server.base, timeout=30)
        self.fixture_dir = fixture_dir
        self.snap_dir = fixture_dir / "snap"
        self.snap_dir.mkdir(parents=True, exist_ok=True)
        self.steps: list[dict] = []
        self.seq = 0

    def close(self) -> None:
        self.c.close()

    def call(self, phase: str, method: str, path: str, body=None,
             snap: str | None = None, note: str = "") -> tuple[httpx.Response, dict]:
        self.seq += 1
        t0 = time.time()
        try:
            r = self.c.request(method, path, json=body)
        except Exception as e:
            rec = {"seq": self.seq, "phase": phase, "method": method, "path": path,
                   "req_body": body, "error": repr(e), "at": now_iso(), "note": note}
            self.steps.append(rec)
            raise
        try:
            data = r.json()
        except Exception:
            data = {"_raw": r.text}
        rec = {
            "seq": self.seq, "phase": phase, "method": method, "path": path,
            "req_body": body, "status": r.status_code, "resp": data,
            "elapsed_ms": round((time.time() - t0) * 1000, 1),
            "at": now_iso(), "note": note,
        }
        self.steps.append(rec)
        if snap:
            payload = {
                "captured_at": rec["at"], "phase": phase, "note": note,
                "request": {"method": method, "path": path, "body": body},
                "status": r.status_code, "data": data,
            }
            (self.snap_dir / f"{snap}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return r, rec

    def get(self, phase: str, path: str, **kw):
        return self.call(phase, "GET", path, **kw)

    def post(self, phase: str, path: str, body=None, **kw):
        return self.call(phase, "POST", path, body=body or {}, **kw)

    def current_name(self) -> str:
        r, _ = self.get("当前卡", "/介质/当前")
        return r.json()["name"]

    def media_by_name(self) -> dict:
        r, _ = self.get("介质清单", "/介质")
        return {m["name"]: m for m in r.json()}

    def inflight(self, phase: str, snap: str | None = None, note: str = ""):
        return self.get(phase, "/在途", snap=snap, note=note)

    def mapping(self, phase: str, snap: str | None = None, note: str = ""):
        return self.get(phase, "/映射", snap=snap, note=note)


def write_json(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return path


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
