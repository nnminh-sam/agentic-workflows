#!/usr/bin/env python3
"""Scaffold a kaneki doc from the shared v4 calm template.

Fills language, title, date, date label and legend footer. Content tokens
({{EYEBROW}}, {{SUBTITLE}}, {{SECTIONS}}) stay in place until replaced with
real content, enforced by check_doc.py. Prefer scripts/build_doc.py for
one-pass declarative compilation.

Usage:
  python new_doc.py --out <file.html> --title "<title>" [--lang en|vi] [--date YYYY-MM-DD] [--force]
"""
import argparse
import datetime as dt
import html
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "assets" / "template.html"

LABELS = {
    "en": {
        "L_DATE": "Updated",
        "FOOTER": ('Tags: <span class="tag">VERIFIED</span> confirmed in cited source · '
                   '<span class="tag">INFERRED</span> reasoned from evidence · '
                   '<span class="tag open">OPEN</span> unresolved blocker. '
                   'Press <code>/</code> to search · Click any chart to zoom · Press ⟳ to reload updates in place.'),
    },
    "vi": {
        "L_DATE": "Cập nhật",
        "FOOTER": ('Nhãn: <span class="tag">CHẮC CHẮN</span> xác nhận trực tiếp từ nguồn dẫn · '
                   '<span class="tag">SUY RA</span> suy luận từ bằng chứng · '
                   '<span class="tag open">OPEN</span> chưa có lời giải. '
                   'Nhấn <code>/</code> để tìm kiếm · Nhấn vào biểu đồ để phóng to · Nhấn ⟳ để tải lại tại chỗ.'),
    },
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--lang", default="en", choices=sorted(LABELS))
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--force", action="store_true", help="overwrite an existing file")
    a = ap.parse_args()

    if not a.out.strip() or not a.out.lower().endswith(".html"):
        print(f"ERROR: --out must be a .html file path (got {a.out!r})", file=sys.stderr)
        return 2
    out = pathlib.Path(a.out)
    if out.exists() and not a.force:
        print(f"ERROR: {out} already exists (use --force to overwrite)", file=sys.stderr)
        return 2

    text = TEMPLATE.read_text(encoding="utf-8")
    fills = dict(LABELS[a.lang])
    fills.update({"LANG": a.lang, "TITLE": html.escape(a.title), "DATE": a.date})
    for k, v in fills.items():
        text = text.replace("{{" + k + "}}", v)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"OK scaffolded {out} (lang={a.lang})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
