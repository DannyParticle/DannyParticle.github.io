#!/usr/bin/env python3
"""
indexnow.py —— 站点更新后，主动通知 Bing / Yandex 等搜索引擎来抓。

IndexNow 要求：
  1. 在站点根目录放一个 <key>.txt，内容就是 key 本身
  2. POST 到 https://api.indexnow.org/indexnow，带上 host / key / keyLocation / urlList

key 文件已经放在 public/ 里（随站点发布），这个脚本负责读 dist 里的 sitemap
拿到全部 URL，然后提交。

用法：python tools/indexnow.py [--dry-run]
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.abspath(os.path.join(HERE, ".."))
DIST = os.path.join(WEB, "dist")
HOST = "dannyparticle.github.io"
SITE = f"https://{HOST}"

def load_key() -> str:
    """IndexNow 要求 key 文件就叫 <key>.txt 放在站点根目录 ——
    所以不能叫 indexnow-key.txt，要按 32 位十六进制名去找。"""
    import glob as _glob
    for f in _glob.glob(os.path.join(WEB, "public", "*.txt")):
        name = os.path.basename(f)[:-4]
        if len(name) == 32 and all(c in "0123456789abcdef" for c in name):
            body = open(f, encoding="utf-8").read().strip()
            if body == name:
                return name
    raise SystemExit("找不到 <key>.txt（32 位十六进制文件名，内容与文件名一致）")


def collect_urls() -> list[str]:
    urls: list[str] = []
    for f in glob.glob(os.path.join(DIST, "sitemap-*.xml")):
        t = open(f, encoding="utf-8").read()
        urls += re.findall(r"<loc>([^<]+)</loc>", t)
    # 去重保序
    return list(dict.fromkeys(urls))


def main() -> int:
    key = load_key()
    urls = collect_urls()
    print(f"IndexNow key: {key[:6]}…  待提交 URL: {len(urls)} 条")
    if not urls:
        raise SystemExit("dist 里没有 sitemap，先 npm run build")

    payload = {
        "host": HOST,
        "key": key,
        "keyLocation": f"{SITE}/{key}.txt",
        "urlList": urls,
    }
    if "--dry-run" in sys.argv:
        print(json.dumps(payload, ensure_ascii=False)[:400])
        return 0

    req = urllib.request.Request(
        "https://api.indexnow.org/indexnow",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json; charset=utf-8",
                 "User-Agent": "DannyParticle.github.io indexnow script"},
        method="POST",
    )
    try:
        r = urllib.request.urlopen(req, timeout=30)
        print(f"提交完成：HTTP {r.status}")
        if r.status == 200:
            print("  ✓ 已接收")
        elif r.status == 202:
            print("  ✓ 已接收（索引中）")
    except urllib.error.HTTPError as e:
        print(f"提交失败：HTTP {e.code} {e.read().decode('utf-8', 'replace')[:200]}")
        return 1
    except Exception as e:  # noqa: BLE001
        print(f"提交失败：{type(e).__name__} {str(e)[:120]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
