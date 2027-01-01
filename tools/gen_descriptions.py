#!/usr/bin/env python3
"""
gen_descriptions.py —— 给资料站每页生成一段 description，写进 frontmatter。

为什么：29 个 wiki 页全都没有 description，Starlight 会退回站点级那句
「个人博客 —— 随笔、折腾记，以及一个 MBTI 动画频道的资料站。」，
等于 29 个页面在搜索结果里挂着同一段摘要 —— 既没法吸引点击，
搜索引擎也可能当成重复内容。

生成规则：
  · 角色页：用信息框里的「简介」+「原名」+「花名」，这几个字段本来就是给读者看的一句话
  · 其它页：取正文第一段像样的文字，截到约 90 字
  · 已有 description 的页面不动
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = "src/content/docs/wiki"
MAXLEN = 120


def strip_md(text: str) -> str:
    """去掉 Markdown / HTML 标记，留下纯文字。"""
    text = re.sub(r"<table.*?</table>", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)          # 图片
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)        # 链接留文字
    text = re.sub(r"\*\*|\*|__|~~", "", text)
    text = re.sub(r"（\d{4}年\d{1,2}月\d{1,2}日新增）", "", text)   # 「（2025年7月25日新增）」
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def infobox_fields(body: str) -> dict[str, str]:
    """从 wiki-infobox 里捞出「简介 / 原名 / 花名 / 配音」等字段。"""
    m = re.search(r"<table class=\"wiki-infobox\".*?</table>", body, re.S)
    if not m:
        return {}
    fields = {}
    for row in re.findall(r"<tr><th>(.*?)</th><td>(.*?)</td></tr>", m.group(0), re.S):
        key = strip_md(row[0]).strip()
        val = strip_md(row[1]).strip()
        if key and val:
            fields[key] = val
    return fields


NOISE = ("斧正", "AI辅助", "ai辅助", "更新中，请见谅", "动态内容", "点击展开",
         "表格较宽", "像素", "可左右滑动", "##", "（这是链接）", "链接在此")


def first_sentence(body: str) -> str:
    """取正文第一句像样的话，跳过标题行和编者按之类的噪音。"""
    # 逐行处理：丢掉标题行、表格提示、图片说明
    lines = []
    for ln in body.split("\n"):
        s = ln.strip()
        if (not s or s.startswith("#") or s.startswith("|---")
                or s.startswith("|") or s.startswith("- ") or s.startswith("* ")):
            continue
        if s.startswith("<div class="):
            continue
        lines.append(s)
    text = strip_md(" ".join(lines))
    parts = re.split(r"(?<=[。！？])", text)
    for p in parts:
        p = p.strip()
        if len(p) >= 8 and not any(n in p for n in NOISE):
            return p
    return ""


def summary(title: str, body: str) -> str:
    sent = first_sentence(body)
    if not sent:
        return ""
    # 句子本身就以标题开头时不要重复
    if sent.startswith(title) or title in sent[:len(title) + 2]:
        return sent
    return f"{title}：{sent}"


def truncate(s: str, n: int = MAXLEN) -> str:
    return s if len(s) <= n else s[: n - 1].rstrip("，。；、 ") + "…"


# 手工覆盖：这几页自动提取不理想（提示语、目录、图片说明都在第一段之前）
OVERRIDES = {
    "about.md": "关于王维诗里的MBTI 资料站：站点说明、最近更改与资料来源。",
    "index.md": "王维诗里的MBTI 资料站 —— 频道百科：角色档案、作品设定、荣格八维理论与视频列表。",
    "pairings.md": "王维诗里的MBTI 十六型人格两两配对表，含官配标记。",
    "studio.md": "王维诗里的工作室 —— 王维诗里的MBTI 的工作室账号，更新混剪、直播片段与人格小剧场。",
    "works/buqi.md": "《不器》—— 王维诗里的MBTI 频道下的动画番剧，民国末年十六位元素持有者对抗大荒族的故事。",
    "works/bilibili-fanworks.md": "王维诗里的MBTI B站二创精选作品链接表。",
    "theory/jung-eight-functions.md": "荣格分析心理学与八维认知功能整理 —— 面向新接触荣格理论读者的入门框架。",
    "people/guge.md": "骨哥说，MBTI 博主与 MBTI 认证施测师，王维诗里的MBTI 合作夥伴之一。",
    "people/hulishuashua.md": "狐狸刷刷，MBTI 博主，王维诗里的MBTI 合作夥伴及配角之一。",
    "people/viki.md": "维基（Vicky），王维诗里的MBTI 频道运营者之一。",
    "people/wangyuanyuan.md": "王元元，王维诗里的MBTI 频道运营者之一。",
}


def make_description(path: str, title: str, body: str) -> str:
    key = os.path.relpath(path, ROOT).replace("\\", "/")
    if key in OVERRIDES:
        return OVERRIDES[key]
    fields = infobox_fields(body)
    is_character = "/characters/" in path.replace("\\", "/")

    if is_character and fields.get("简介"):
        intro = fields["简介"].rstrip("。.！!？?；; ")
        bits = [intro]
        if fields.get("原名"):
            bits.append("原名：" + fields["原名"])
        if fields.get("花名"):
            bits.append("花名：" + fields["花名"])
        desc = f"{title}，王维诗里的MBTI 角色档案。" + "；".join(bits) + "。"
    else:
        desc = summary(title, body) or title
    return truncate(desc)


def main() -> int:
    dry = "--dry-run" in sys.argv
    files = sorted(glob.glob(os.path.join(ROOT, "**/*.md"), recursive=True))
    changed = 0

    for f in files:
        text = open(f, encoding="utf-8").read()
        m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
        if not m:
            print(f"  ! 没有 frontmatter：{f}")
            continue
        fm, body = m.group(1), text[m.end():]

        if re.search(r"^description:", fm, re.M):
            continue

        tm = re.search(r'^title:\s*(.+)$', fm, re.M)
        title = tm.group(1).strip().strip('"').strip("'") if tm else os.path.basename(f)[:-3]

        desc = make_description(f, title, body)
        if dry:
            print(f"  {os.path.relpath(f, ROOT):<42} {desc[:110]}")
            changed += 1
            continue

        new_fm = fm + "\ndescription: " + json.dumps(desc, ensure_ascii=False)
        new_text = "---\n" + new_fm + "\n---\n" + body
        open(f, "w", encoding="utf-8").write(new_text)
        changed += 1
        print(f"  {os.path.relpath(f, ROOT):<42} {desc[:100]}")

    print(f"\n{'将写入' if dry else '已写入'} {changed} 个页面")
    return 0


if __name__ == "__main__":
    sys.exit(main())
