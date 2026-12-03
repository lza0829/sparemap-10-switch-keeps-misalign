# -*- coding: utf-8 -*-
"""
无 root 供给 Playwright/Chromium 运行库：
  下载 Debian bookworm 包索引 -> 解析种子包依赖闭包 -> 下载 .deb -> dpkg-deb -x
  解包到 /tmp/pwlibs/root，生成 pw_env.sh（LD_LIBRARY_PATH / FONTCONFIG_FILE）。
仅用于本机取证截图；不触碰 /workspace 产品代码与系统目录。
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

BASE = Path(os.environ.get("PWLIB_PREFIX", "/tmp/pwlibs"))
DEBS = BASE / "debs"
ROOT = BASE / "root"
INDEX = BASE / "Packages.gz"
MIRROR = "https://deb.debian.org/debian"
INDEX_URL = f"{MIRROR}/dists/bookworm/main/binary-amd64/Packages.gz"

SEED = [
    # Playwright/Chromium 运行库（Debian 12 名称）
    "libatomic1", "libglib2.0-0", "libgobject-2.0-0", "libgio-2.0-0",
    "libnss3", "libnspr4", "libnssutil3", "libsmime3",
    "libatk1.0-0", "libatk-bridge2.0-0", "libatspi2.0-0",
    "libasound2", "libcups2", "libdbus-1-3",
    "libdrm2", "libgbm1", "libxkbcommon0",
    "libx11-6", "libx11-data", "libxcb1", "libxau6", "libxdmcp6",
    "libxcomposite1", "libxdamage1", "libxfixes3", "libxext6",
    "libxrandr2", "libxrender1",
    "libxi6", "libxtst6", "libxinerama1",
    "libcairo2", "libpango-1.0-0", "libpangocairo-1.0-0", "libpangoft2-1.0-0",
    "libharfbuzz0b", "libharfbuzz-subset0", "libthai0", "libdatrie1",
    "libpixman-1-0", "libpng16-16", "libjpeg62-turbo", "libwebp7", "libwebpdemux2",
    "libfontconfig1", "fontconfig", "fontconfig-config",
    "libfreetype6", "libexpat1", "libuuid1",
    "libgtk-3-0", "libgdk-pixbuf-2.0-0", "libpangoxft-1.0-0",
    "libevent-2.1-7", "libnotify4", "libsecret-1-0",
    "libgcrypt20", "libgpg-error0", "liblzma5", "libzstd1", "libffi8",
    "libpcre2-8-0", "libsystemd0", "libcap2", "libudev1", "libblkid1",
    "libmount1", "libselinux1", "libsepol2", "libattr1", "libacl1",
    "libtinfo6", "libncursesw6", "libstdc++6", "libgcc-s1",
    "libxml2", "libxslt1.1", "libsqlite3-0", "zlib1g",
    # 中文字体 + 基础字体（截图里的中文不能豆腐块）
    "fonts-wqy-microhei", "fonts-wqy-zenhei", "fonts-dejavu-core",
    "fonts-liberation", "fontconfig",
]


def fetch_index() -> dict[str, dict]:
    if not INDEX.exists() or INDEX.stat().st_size < 1_000_000:
        print("下载包索引 ...")
        urllib.request.urlretrieve(INDEX_URL, INDEX)
    data = gzip.open(INDEX, "rt", encoding="utf-8", errors="replace").read()
    pkgs: dict[str, dict] = {}
    for stanza in data.split("\n\n"):
        if not stanza.strip():
            continue
        name = fn = dep = None
        for line in stanza.splitlines():
            if line.startswith("Package: "):
                name = line[9:].strip()
            elif line.startswith("Filename: "):
                fn = line[10:].strip()
            elif line.startswith("Depends: "):
                dep = line[9:].strip()
        if name and fn:
            pkgs[name] = {"filename": fn, "depends": dep or ""}
    return pkgs


def dep_names(spec: str, pkgs: dict[str, dict]) -> list[str]:
    out = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        #  alternatives: a | b
        alts = [a.strip() for a in item.split("|")]
        chosen = None
        for a in alts:
            n = re.split(r"[\s(:]", a)[0].strip()
            n = n.replace(":amd64", "")
            if n in pkgs:
                chosen = n
                break
        if chosen:
            out.append(chosen)
    return out


def resolve(pkgs: dict[str, dict]) -> list[str]:
    seen: set[str] = set()
    queue = [p for p in SEED if p in pkgs]
    skipped = [p for p in SEED if p not in pkgs]
    if skipped:
        print("种子中索引未命中（可能是虚拟包/改名），跳过:", skipped)
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        for d in dep_names(pkgs[name]["depends"], pkgs):
            if d not in seen:
                queue.append(d)
    return sorted(seen)


def download_extract(names: list[str], pkgs: dict[str, dict]) -> None:
    DEBS.mkdir(parents=True, exist_ok=True)
    ROOT.mkdir(parents=True, exist_ok=True)
    for i, name in enumerate(names, 1):
        fn = pkgs[name]["filename"]
        deb = DEBS / Path(fn).name
        if not deb.exists():
            url = f"{MIRROR}/{fn}"
            print(f"[{i}/{len(names)}] 下载 {name} <- {Path(fn).name}")
            try:
                urllib.request.urlretrieve(url, deb)
            except Exception as e:
                print(f"  !! 下载失败 {name}: {e}")
                continue
        print(f"[{i}/{len(names)}] 解包 {name}")
        subprocess.run(["dpkg-deb", "-x", str(deb), str(ROOT)], check=True)


def write_env() -> Path:
    lib_dirs = [
        ROOT / "usr" / "lib" / "x86_64-linux-gnu",
        ROOT / "lib" / "x86_64-linux-gnu",
        ROOT / "usr" / "lib",
    ]
    ld = ":".join(str(p) for p in lib_dirs if p.exists())
    fonts_dir = ROOT / "usr" / "share" / "fonts"
    conf = BASE / "fonts.conf"
    conf.write_text(f"""<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
  <dir>{fonts_dir}</dir>
  <dir>/usr/share/fonts</dir>
  <cachedir>{BASE}/fontcache</cachedir>
  <config></config>
</fontconfig>
""", encoding="utf-8")
    env_sh = BASE / "pw_env.sh"
    env_sh.write_text(
        f'export LD_LIBRARY_PATH="{ld}:$LD_LIBRARY_PATH"\n'
        f'export FONTCONFIG_FILE="{conf}"\n'
        f'export PLAYWRIGHT_NODEJS_PATH="/usr/local/bin/node"\n'
        f'export FONTCONFIG_PATH="{ROOT}/etc/fonts"\n',
        encoding="utf-8")
    print("\nLD_LIBRARY_PATH=", ld)
    print("env file:", env_sh)
    return env_sh


def main() -> int:
    pkgs = fetch_index()
    names = resolve(pkgs)
    print(f"闭包共 {len(names)} 个包")
    download_extract(names, pkgs)
    write_env()
    return 0


if __name__ == "__main__":
    sys.exit(main())
