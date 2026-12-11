# -*- coding: utf-8 -*-
"""Render IMPLEMENTATION_PLAN.md to an Arabic (RTL) PDF.

Usage:  python tools/plan_to_pdf.py [FILE.md]
Reads   IMPLEMENTATION_PLAN.md  (project root), or FILE.md if given (e.g. DATA_DICTIONARY.md)
Writes  the same name with .pdf

Markdown subset handled: #/##/### headings, > quotes, --- rules, tables,
ordered / unordered lists, paragraphs, **bold**, `code`, [text](link).
The PDF is printed by headless Edge (or Chrome) so Arabic shaping is correct.
"""
from __future__ import annotations

import html
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "IMPLEMENTATION_PLAN.md"
DST = ROOT / "IMPLEMENTATION_PLAN.pdf"

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]

CSS = """
@page { size: A4; margin: 14mm 12mm 16mm 12mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", Tahoma, Arial, sans-serif; font-size: 11pt; line-height: 1.7; color: #111827; margin: 0; }
h1 { font-size: 21pt; color: #0F6B30; margin: 0 0 6pt; border-bottom: 3px solid #137A38; padding-bottom: 6pt; }
h2 { font-size: 15pt; color: #FFFFFF; background: #137A38; padding: 4pt 10pt; border-radius: 5px; margin: 20pt 0 8pt; break-after: avoid; }
h3 { font-size: 12.5pt; color: #0F6B30; margin: 13pt 0 5pt; break-after: avoid; }
p { margin: 5pt 0; }
ul, ol { margin: 4pt 0; padding-right: 20pt; }
li { margin: 3pt 0; }
code { font-family: Consolas, "Segoe UI", Tahoma, monospace; font-size: 9.5pt; background: #EEF3F0; padding: 0 4px; border-radius: 3px; unicode-bidi: isolate; direction: ltr; }
a { color: #0F6B30; text-decoration: none; font-weight: 600; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 10pt; font-size: 10pt; }
th, td { border: 1px solid #C9D6CE; padding: 4pt 6pt; vertical-align: top; text-align: right; }
th { background: #137A38; color: #FFFFFF; font-weight: 700; }
tbody tr:nth-child(even) td { background: #F4F9F6; }
td.c, th.c { text-align: center; }
tr { break-inside: avoid; }
thead { display: table-header-group; }
blockquote { margin: 8pt 0; padding: 7pt 12pt; background: #E8F5EC; border-right: 5px solid #137A38; border-radius: 4px; }
blockquote p { margin: 2pt 0; }
hr { border: none; border-top: 1px solid #C9D6CE; margin: 12pt 0; }
h2 code, th code { background: transparent; color: #FFFFFF; font-size: 12pt; }
.st { display: inline-block; width: 11pt; height: 11pt; line-height: 10pt; border-radius: 3px; text-align: center; font-size: 9pt; font-weight: 700; vertical-align: middle; }
.st.todo { border: 1.5px solid #9CA3AF; background: #FFFFFF; }
.st.done { border: 1.5px solid #137A38; background: #137A38; color: #FFFFFF; }
.st.wait { border: 1.5px solid #D99A00; background: #FFF4D1; color: #7A5600; }
"""

STATUS_MARKS = {
    "⬜": '<span class="st todo"></span>',
    "✅": '<span class="st done">✓</span>',
    "⏳": '<span class="st wait">…</span>',
}


def inline(text: str) -> str:
    """Escape, then apply code / bold / link markup."""
    parts = re.split(r"(`[^`]*`)", text)
    out = []
    for part in parts:
        if len(part) >= 2 and part.startswith("`") and part.endswith("`"):
            out.append('<code dir="ltr">%s</code>' % html.escape(part[1:-1]))
            continue
        s = html.escape(part, quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
        for mark, span in STATUS_MARKS.items():
            s = s.replace(mark, span)
        out.append(s)
    return "".join(out)


def split_row(line: str) -> list[str]:
    cells = re.split(r"(?<!\\)\|", line.strip().strip("|"))
    return [c.strip() for c in cells]


def convert(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if re.fullmatch(r"-{3,}", stripped):
            out.append("<hr>")
            i += 1
            continue
        m = re.match(r"(#{1,3})\s+(.*)", stripped)
        if m:
            level = len(m.group(1))
            out.append("<h%d>%s</h%d>" % (level, inline(m.group(2)), level))
            i += 1
            continue
        if stripped.startswith(">"):
            block = []
            while i < n and lines[i].strip().startswith(">"):
                block.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote>%s</blockquote>" % "".join("<p>%s</p>" % inline(b) for b in block if b))
            continue
        if stripped.startswith("|") and i + 1 < n and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = split_row(lines[i])
            aligns = ["c" if c.startswith(":") and c.endswith(":") else "" for c in split_row(lines[i + 1])]
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1

            def cell(tag: str, value: str, col: int) -> str:
                cls = aligns[col] if col < len(aligns) else ""
                return '<%s%s>%s</%s>' % (tag, ' class="c"' if cls else "", inline(value), tag)

            out.append("<table><thead><tr>%s</tr></thead><tbody>" % "".join(cell("th", h, k) for k, h in enumerate(header)))
            for row in rows:
                out.append("<tr>%s</tr>" % "".join(cell("td", v, k) for k, v in enumerate(row)))
            out.append("</tbody></table>")
            continue
        m_ol = re.match(r"\d+\.\s+(.*)", stripped)
        m_ul = re.match(r"[-*]\s+(.*)", stripped)
        if m_ol or m_ul:
            tag = "ol" if m_ol else "ul"
            pattern = r"\d+\.\s+(.*)" if m_ol else r"[-*]\s+(.*)"
            items = []
            while i < n:
                mm = re.match(pattern, lines[i].strip())
                if not mm:
                    break
                items.append(mm.group(1))
                i += 1
            out.append("<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % inline(x) for x in items), tag))
            continue
        para = [stripped]
        i += 1
        while i < n and lines[i].strip() and not re.match(r"(#{1,3}\s|>|\||\d+\.\s|[-*]\s|-{3,}$)", lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        out.append("<p>%s</p>" % inline(" ".join(para)))
    return "\n".join(out)


def main() -> int:
    global SRC, DST
    if len(sys.argv) > 1:
        SRC = (ROOT / sys.argv[1]).resolve()
        DST = SRC.with_suffix(".pdf")
    md = SRC.read_text(encoding="utf-8")
    title = next((l[2:].strip() for l in md.splitlines() if l.startswith("# ")), "خطة التنفيذ")
    page = (
        '<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><title>%s</title>'
        "<style>%s</style></head><body>%s</body></html>" % (html.escape(title), CSS, convert(md))
    )
    browser = next((b for b in BROWSERS if os.path.exists(b)), None)
    if browser is None:
        print("No Edge/Chrome found to print the PDF.", file=sys.stderr)
        return 1
    before = DST.stat().st_mtime if DST.exists() else None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        page_path = Path(tmp) / "plan.html"
        page_path.write_text(page, encoding="utf-8")
        subprocess.run(
            [
                browser, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                "--user-data-dir=" + str(Path(tmp) / "profile"),
                "--print-to-pdf=" + str(DST), page_path.as_uri(),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
        )
        # المتصفّح قد يعود قبل أن يكتب الملف (عملية في الخلفية)؛ فننتظر الملف الجديد
        # قبل حذف المجلّد المؤقّت (وإلا لا يجد الصفحة فلا يُكتب شيء).
        deadline = time.monotonic() + 120
        last_size = -1
        while time.monotonic() < deadline:
            if DST.exists() and DST.stat().st_mtime != before:
                size = DST.stat().st_size
                if size > 0 and size == last_size:
                    break
                last_size = size
            time.sleep(1)
        else:
            print("لم يُكتب ملف PDF خلال المهلة.", file=sys.stderr)
            return 1
    print("written:", DST)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
