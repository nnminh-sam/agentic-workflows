#!/usr/bin/env python3
"""One-pass declarative compiler for kaneki-doc (v4 Calm 90/10 Edition).

Compiles a compact JSON document spec (micro-markdown prose + semantic blocks +
declarative grey-baseline SVG charts) directly into a self-contained offline
HTML file using assets/template.html, embeds raster images, runs check_doc
validation in-process, and auto-places / registers in kaneki-library when
present — all in one <40ms pass.

Usage:
  python build_doc.py --spec <spec.json | -> [--out <file.html>]
                      [--kind <k>] [--series <id>] [--supersedes <old-id>] [--summary "..."]
                      [--from <dir>] [--no-lib] [--base <img_dir>] [--force] [--rm-spec]
"""
import argparse
import datetime as dt
import html
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "assets" / "template.html"
LIB_SCRIPTS = HERE.parent.parent / "kaneki-library" / "scripts"

sys.path.insert(0, str(HERE))
from new_doc import LABELS  # noqa: E402
import check_doc  # noqa: E402

LIB = None
if (LIB_SCRIPTS / "library.py").is_file():
    sys.path.insert(0, str(LIB_SCRIPTS))
    try:
        import library as LIB  # noqa: E402
    except ImportError:
        LIB = None


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


# ---------- Inline Micro-Markdown Compiler ----------
#   `code`                       -> <code>code</code>
#   [[translated|ja:原語]]        -> <strong class="kw">translated</strong> <span class="orig" lang="ja">(原語)</span>
#   ==focus text==               -> <strong class="hi">focus text</strong>
#   !!risk text!!                -> <strong class="risk">risk text</strong>
#   **bold**                     -> <strong>bold</strong>
#   *italic*                     -> <em>italic</em>
#   [S1] or [S1,S2]              -> <a class="cite" href="#src-1">S1</a>...
#   [C-0001] or [C-0001,C-0002]  -> <span data-claim="C-0001,C-0002"></span> (kaneki-research)
#   [VERIFIED] / [CHẮC CHẮN]     -> <span class="tag">VERIFIED</span>
#   [INFERRED: why] / [SUY RA:…] -> <span class="tag">INFERRED · why</span>
#   [OPEN] / [NOT CONFIRMED] / [CHƯA XÁC NHẬN] -> <span class="tag open">…</span>

_CODE_RE = re.compile(r"`([^`]+)`")
_KW_RE = re.compile(r"\[\[([^\]|]+)\|([a-z]{2}):([^\]]+)\]\]")
_FOCUS_RE = re.compile(r"==(.+?)==")
_RISK_RE = re.compile(r"!!(.+?)!!")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITAL_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_CITE_RE = re.compile(r"\[(S\d+(?:\s*,\s*S\d+)*)\]")
_CLAIM_RE = re.compile(r"\[(C-\d{4,}(?:\s*,\s*C-\d{4,})*)\]")
_TAG_RE = re.compile(r"\[(VERIFIED|INFERRED|OPEN|NOT CONFIRMED|CHẮC CHẮN|SUY RA|CHƯA XÁC NHẬN)(?::\s*([^\]]+))?\]")
_OPEN_TAGS = {"OPEN", "NOT CONFIRMED", "CHƯA XÁC NHẬN"}


def md(raw) -> str:
    if raw is None:
        return ""
    s = str(raw)
    stash = []

    def hold(fragment: str) -> str:
        idx = len(stash)
        stash.append(fragment)
        return f"\x00H{idx}\x00"

    s = _CODE_RE.sub(lambda m: hold(f"<code>{esc(m.group(1))}</code>"), s)
    s = esc(s)

    s = _KW_RE.sub(
        lambda m: hold(
            f'<strong class="kw">{m.group(1).strip()}</strong> '
            f'<span class="orig" lang="{m.group(2)}">({m.group(3).strip()})</span>'
        ),
        s,
    )
    s = _CITE_RE.sub(
        lambda m: hold(
            "".join(
                f'<a class="cite" href="#src-{tok.strip()[1:]}">{tok.strip()}</a>'
                for tok in m.group(1).split(",")
            )
        ),
        s,
    )
    s = _CLAIM_RE.sub(
        lambda m: hold(f'<span data-claim="{",".join(t.strip() for t in m.group(1).split(","))}"></span>'),
        s,
    )

    def _tag_rep(m):
        kind, note = m.group(1), (m.group(2) or "").strip()
        cls = "tag open" if kind in _OPEN_TAGS else "tag"
        label = f"{kind} · {note}" if note else kind
        return hold(f'<span class="{cls}">{label}</span>')

    s = _TAG_RE.sub(_tag_rep, s)
    s = _FOCUS_RE.sub(r'<strong class="hi">\1</strong>', s)
    s = _RISK_RE.sub(r'<strong class="risk">\1</strong>', s)
    s = _BOLD_RE.sub(r"<strong>\1</strong>", s)
    s = _ITAL_RE.sub(r"<em>\1</em>", s)
    s = s.replace("\n", "<br>")

    for i, frag in enumerate(stash):
        s = s.replace(f"\x00H{i}\x00", frag)
    return s


# ---------- Deterministic 90/10 Grey-Baseline SVG Builders ----------

def _wrap_fig(svg_inner: str, w: int, h: int, aria: str, caption: str) -> str:
    cap_html = f"\n    <figcaption>{md(caption)}</figcaption>" if caption else ""
    return (
        f'  <figure class="fig">\n'
        f'    <svg viewBox="0 0 {w} {h}" role="img" aria-label="{esc(aria)}">\n'
        f"{svg_inner}\n"
        f"    </svg>{cap_html}\n"
        f"  </figure>"
    )


def _box_style(tone: str):
    if tone == "focus":
        return 'fill="var(--focus-soft)" stroke="var(--focus)" stroke-width="1.8"', 'fill="var(--focus)" font-weight="700"'
    if tone == "risk":
        return 'fill="var(--risk-soft)" stroke="var(--risk)" stroke-width="1.8"', 'fill="var(--risk)" font-weight="700"'
    if tone == "paused":
        return 'fill="var(--subtle)" stroke="var(--line-strong)" stroke-dasharray="4 4"', 'fill="var(--muted)"'
    if tone == "panel":
        return 'fill="var(--panel)" stroke="var(--line-strong)"', 'fill="var(--ink)" font-weight="600"'
    return 'fill="var(--subtle)" stroke="var(--line-strong)"', 'fill="var(--ink)" font-weight="600"'


def build_chart_bars(b: dict, uid: int) -> str:
    items = b.get("items", [])
    max_v = float(b.get("max") or max(
        [float(x.get("value", 0)) for x in items]
        + [float(sub.get("value", 0)) for x in items for sub in x.get("bars", [])]
        + [1]
    ))
    title = b.get("title", "")
    label_x = int(b.get("label_width", 235))
    bar_x = label_x + 14
    plot_w = int(b.get("plot_width", 420))
    y = 26 if title else 14
    out = ['      <g font-size="12" fill="var(--ink)">']
    if title:
        out.append(f'        <text x="16" y="18" font-weight="600" font-size="13">{esc(title)}</text>')
        y += 12

    for it in items:
        bars = it.get("bars")
        if not bars:
            val = float(it.get("value", 0))
            tone = it.get("tone", "default")
            w = max(2, round(val / max_v * plot_w))
            fill = "var(--focus)" if tone == "focus" else ("var(--risk)" if tone == "risk" else "var(--line-strong)")
            t_fill = "var(--focus)" if tone == "focus" else ("var(--risk)" if tone == "risk" else "var(--muted)")
            fw = ' font-weight="600"' if tone in ("focus", "risk") else ""
            lbl_fill = "var(--ink)" if tone in ("focus", "risk") else "var(--muted)"
            disp = it.get("display", str(it.get("value", "")))
            out.append(f'        <text x="{label_x}" y="{y + 12}" text-anchor="end" fill="{lbl_fill}"{fw}>{esc(it.get("label", ""))}</text>')
            out.append(f'        <rect x="{bar_x}" y="{y}" width="{w}" height="15" rx="3" fill="{fill}"/>')
            out.append(f'        <text x="{bar_x + w + 8}" y="{y + 12}" fill="{t_fill}"{fw}>{esc(disp)}</text>')
            y += 28
        else:
            hi = it.get("highlight", False)
            sub = it.get("sub", "")
            group_h = len(bars) * 15 + 14
            if hi:
                out.append(f'        <rect x="12" y="{y - 6}" width="856" height="{group_h + 8}" rx="6" fill="var(--focus-soft)" stroke="var(--focus)" stroke-width="1.5"/>')
            lbl_fill = "var(--focus)" if hi else "var(--ink-2)"
            lbl_fw = "700" if hi else "500"
            out.append(f'        <text x="{label_x}" y="{y + 12}" text-anchor="end" fill="{lbl_fill}" font-weight="{lbl_fw}">{esc(it.get("label", ""))}</text>')
            if sub:
                out.append(f'        <text x="{label_x}" y="{y + 27}" text-anchor="end" font-size="11" fill="var(--muted)">{esc(sub)}</text>')
            for bi, sb in enumerate(bars):
                by = y + bi * 15 + 2
                val = float(sb.get("value", 0))
                w = max(2, round(val / max_v * plot_w))
                tone = sb.get("tone", "focus" if hi else "default")
                fill = "var(--focus)" if tone == "focus" else ("var(--risk)" if tone == "risk" else "var(--line-strong)")
                t_fill = "var(--focus)" if tone == "focus" else ("var(--risk)" if tone == "risk" else "var(--muted)")
                fw = ' font-weight="600"' if tone in ("focus", "risk") else ""
                op = f' opacity="{sb["opacity"]}"' if "opacity" in sb else ""
                disp = sb.get("display", str(sb.get("value", "")))
                out.append(f'        <rect x="{bar_x}" y="{by}" width="{w}" height="10" rx="2" fill="{fill}"{op}/>')
                out.append(f'        <text x="{bar_x + w + 7}" y="{by + 9}" font-size="11" fill="{t_fill}"{fw}>{esc(disp)}</text>')
            y += group_h + 12

    out.append("      </g>")
    return _wrap_fig("\n".join(out), 880, max(90, y + 6), b.get("aria") or title or "Bar comparison chart", b.get("caption", ""))


def build_chart_flow(b: dict, uid: int) -> str:
    cols = b.get("columns", [])
    if not cols:
        return ""
    W = 880
    ncols = len(cols)
    pad_x = 18
    gap_x = 64 if ncols > 1 else 0
    box_w = int((W - 2 * pad_x - gap_x * (ncols - 1)) / ncols)

    col_meta = []
    max_col_h = 0
    for ci, col in enumerate(cols):
        cx = pad_x + ci * (box_w + gap_x)
        nodes = col.get("nodes", [])
        n_specs = []
        total_h = 0
        for ni, nd in enumerate(nodes):
            bullets = nd.get("bullets", [])
            sub = nd.get("sub", "")
            nh = 38 + (16 if sub else 0) + len(bullets) * 18 + (10 if bullets else 0)
            n_specs.append((nd, nh))
            total_h += nh + (10 if ni > 0 else 0)
        col_meta.append((cx, col.get("header", ""), n_specs, total_h))
        max_col_h = max(max_col_h, total_h)

    top_y = 30
    H = top_y + max_col_h + 18
    mid_id = f"arr-f{uid}"
    out = [
        f'      <defs><marker id="{mid_id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
        f'<path d="M0,0 L10,5 L0,10 z" fill="var(--muted)"/></marker></defs>',
        '      <g font-size="12" fill="var(--ink)">',
    ]

    coords = {}
    col_ids = []
    for ci, (cx, hdr, n_specs, total_h) in enumerate(col_meta):
        if hdr:
            out.append(f'        <text x="{cx + box_w // 2}" y="18" text-anchor="middle" font-size="11" font-weight="600" fill="var(--muted)">{esc(hdr)}</text>')
        cy = top_y + (max_col_h - total_h) // 2
        ids_here = []
        for ni, (nd, nh) in enumerate(n_specs):
            nid = nd.get("id") or f"c{ci}n{ni}"
            ids_here.append(nid)
            coords[nid] = (cx, cy, box_w, nh)
            tone = nd.get("tone", "panel" if ci == ncols - 1 and ncols >= 3 else "default")
            b_attr, t_attr = _box_style(tone)
            out.append(f'        <rect x="{cx}" y="{cy}" width="{box_w}" height="{nh}" rx="6" {b_attr}/>')
            ty = cy + 23
            out.append(f'        <text x="{cx + box_w // 2}" y="{ty}" text-anchor="middle" {t_attr}>{esc(nd.get("title", ""))}</text>')
            if nd.get("sub"):
                ty += 16
                out.append(f'        <text x="{cx + box_w // 2}" y="{ty}" text-anchor="middle" font-size="11" fill="var(--muted)">{esc(nd["sub"])}</text>')
            for bul in nd.get("bullets", []):
                ty += 18
                out.append(f'        <text x="{cx + box_w // 2}" y="{ty}" text-anchor="middle" font-size="11.5">• {esc(bul)}</text>')
            cy += nh + 10
        col_ids.append(ids_here)

    edges = b.get("edges")
    if edges is None:
        edges = []
        for ci in range(ncols - 1):
            for s_id in col_ids[ci]:
                for t_id in col_ids[ci + 1]:
                    edges.append([s_id, t_id])

    for e in edges:
        s_id, t_id = e[0], e[1]
        if s_id not in coords or t_id not in coords:
            continue
        sx, sy, sw, sh = coords[s_id]
        tx, ty, tw, th = coords[t_id]
        x1, y1 = sx + sw, sy + sh // 2
        x2, y2 = tx - 3, ty + th // 2
        out.append(f'        <line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="var(--muted)" stroke-width="1.3" marker-end="url(#{mid_id})"/>')

    out.append("      </g>")
    return _wrap_fig("\n".join(out), W, H, b.get("aria") or "Architecture flow diagram", b.get("caption", ""))


def build_chart_sequence(b: dict, uid: int) -> str:
    actors = b.get("actors", [])
    msgs = b.get("messages", [])
    if not actors:
        return ""
    W = 880
    n = len(actors)
    xs = [int(110 + i * (660 / max(1, n - 1))) for i in range(n)] if n > 1 else [440]
    H = 68 + len(msgs) * 42 + 16
    m_norm, m_foc, m_rsk = f"as-n{uid}", f"as-f{uid}", f"as-r{uid}"
    out = [
        "      <defs>",
        f'        <marker id="{m_norm}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="var(--ink-2)"/></marker>',
        f'        <marker id="{m_foc}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="var(--focus)"/></marker>',
        f'        <marker id="{m_rsk}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="var(--risk)"/></marker>',
        "      </defs>",
        '      <g font-size="12" fill="var(--ink)">',
    ]
    for i, act in enumerate(actors):
        cx = xs[i]
        out.append(f'        <rect x="{cx - 62}" y="12" width="124" height="30" rx="5" fill="var(--subtle)" stroke="var(--line-strong)"/>')
        out.append(f'        <text x="{cx}" y="31" text-anchor="middle" font-weight="600">{esc(act)}</text>')
        out.append(f'        <line x1="{cx}" y1="42" x2="{cx}" y2="{H - 12}" stroke="var(--line-strong)" stroke-dasharray="4 4"/>')

    for mi, m in enumerate(msgs):
        y = 78 + mi * 42
        x1, x2 = xs[int(m["from"])], xs[int(m["to"])]
        dx = -4 if x2 > x1 else 4
        tone = m.get("tone", "default")
        stroke = "var(--focus)" if tone == "focus" else ("var(--risk)" if tone == "risk" else "var(--ink-2)")
        mk = m_foc if tone == "focus" else (m_rsk if tone == "risk" else m_norm)
        dash = ' stroke-dasharray="6 4"' if m.get("dashed") else ""
        fw = ' font-weight="600"' if tone in ("focus", "risk") else ""
        out.append(f'        <line x1="{x1}" y1="{y}" x2="{x2 + dx}" y2="{y}" stroke="{stroke}" stroke-width="1.5"{dash} marker-end="url(#{mk})"/>')
        out.append(f'        <text x="{(x1 + x2) // 2}" y="{y - 7}" text-anchor="middle" font-size="11.5" fill="{stroke}"{fw}>{esc(m.get("label", ""))}</text>')

    out.append("      </g>")
    return _wrap_fig("\n".join(out), W, H, b.get("aria") or "Sequence diagram", b.get("caption", ""))


def _parse_hr(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    pts = str(v).split(":")
    return float(pts[0]) + (float(pts[1]) / 60.0 if len(pts) > 1 else 0.0)


def build_chart_timeline(b: dict, uid: int) -> str:
    t0, t1 = _parse_hr(b.get("start", "08:30")), _parse_hr(b.get("end", "17:30"))
    span = max(0.5, t1 - t0)
    x0, plot_w = 25, 830
    curve = b.get("curve")
    H = 210 if curve else 140
    out = [
        '      <g font-size="11.5" fill="var(--ink)">',
        f'        <line x1="{x0}" y1="104" x2="{x0 + plot_w}" y2="104" stroke="var(--line-strong)"/>',
    ]
    ticks = b.get("ticks") or [b.get("start", "08:30"), b.get("end", "17:30")]
    for tk in ticks:
        tx = round(x0 + (_parse_hr(tk) - t0) / span * plot_w)
        is_end = (tk == ticks[-1] and b.get("focus_end"))
        fill = "var(--focus)" if is_end else "var(--muted)"
        fw = ' font-weight="600"' if is_end else ""
        out.append(f'        <text x="{tx}" y="120" text-anchor="middle" fill="{fill}"{fw}>{esc(tk)}</text>')

    for sl in b.get("slots", []):
        sx = round(x0 + (_parse_hr(sl["from"]) - t0) / span * plot_w) + 1
        ex = round(x0 + (_parse_hr(sl["to"]) - t0) / span * plot_w) - 1
        sw = max(24, ex - sx)
        tone = sl.get("tone", "default")
        b_attr, t_attr = _box_style(tone)
        out.append(f'        <rect x="{sx}" y="24" width="{sw}" height="68" rx="4" {b_attr}/>')
        out.append(f'        <text x="{sx + sw // 2}" y="54" text-anchor="middle" {t_attr}>{esc(sl.get("label", ""))}</text>')
        if sl.get("sub"):
            s_fill = "var(--focus)" if tone == "focus" else "var(--muted)"
            out.append(f'        <text x="{sx + sw // 2}" y="71" text-anchor="middle" font-size="10.5" fill="{s_fill}">{esc(sl["sub"])}</text>')

    if curve:
        out.append(f'        <text x="{x0}" y="148" font-size="11.5" fill="var(--muted)">{esc(curve.get("label", ""))}</text>')
        out.append(f'        <line x1="{x0}" y1="194" x2="{x0 + plot_w}" y2="194" stroke="var(--line)" stroke-dasharray="4 4"/>')
        coords = []
        for hr, pct in curve.get("points", []):
            px = round(x0 + (_parse_hr(hr) - t0) / span * plot_w)
            py = round(194 - (float(pct) / 100.0) * 38)
            coords.append((px, py))
        if coords:
            pts_str = " ".join(f"{px},{py}" for px, py in coords)
            out.append(f'        <polyline points="{pts_str}" fill="none" stroke="var(--ink-2)" stroke-width="2"/>')
            out.append(f'        <circle cx="{coords[-1][0]}" cy="{coords[-1][1]}" r="4" fill="var(--focus)"/>')

    out.append("      </g>")
    return _wrap_fig("\n".join(out), 880, H, b.get("aria") or "Timeline diagram", b.get("caption", ""))


def build_chart_gantt(b: dict, uid: int) -> str:
    horizons = b.get("horizons", [])
    lanes = b.get("lanes", [])
    if not horizons or not lanes:
        return ""
    nh = len(horizons)
    x0, total_w = 192, 674
    col_w = total_w // nh
    H = 38 + len(lanes) * 46 + 10
    out = ['      <g font-size="11.5" fill="var(--ink)">']

    for hi, hz in enumerate(horizons):
        h_lbl = hz["label"] if isinstance(hz, dict) else str(hz)
        h_foc = isinstance(hz, dict) and hz.get("tone") == "focus"
        cx = x0 + hi * col_w + col_w // 2
        fill = ' fill="var(--focus)" font-weight="700"' if h_foc else ' font-weight="600"'
        out.append(f'        <text x="{cx}" y="20" text-anchor="middle"{fill}>{esc(h_lbl)}</text>')
        if hi > 0:
            dx = x0 + hi * col_w
            out.append(f'        <line x1="{dx}" y1="28" x2="{dx}" y2="{H - 10}" stroke="var(--line)" stroke-dasharray="4 4"/>')
    out.append(f'        <line x1="{x0 - 4}" y1="28" x2="{x0 + total_w}" y2="28" stroke="var(--line-strong)"/>')

    for li, ln in enumerate(lanes):
        ly = 38 + li * 46
        out.append(f'        <text x="{x0 - 12}" y="{ly + 22}" text-anchor="end" font-weight="600">{esc(ln.get("label", ""))}</text>')
        for sp in ln.get("spans", []):
            c_idx = int(sp.get("col", 0))
            c_span = int(sp.get("span", 1))
            sx = x0 + c_idx * col_w + 3
            sw = c_span * col_w - 6
            tone = sp.get("tone", "panel")
            b_attr, t_attr = _box_style(tone)
            out.append(f'        <rect x="{sx}" y="{ly}" width="{sw}" height="36" rx="4" {b_attr}/>')
            out.append(f'        <text x="{sx + sw // 2}" y="{ly + 22}" text-anchor="middle" {t_attr}>{esc(sp.get("text", ""))}</text>')

    out.append("      </g>")
    return _wrap_fig("\n".join(out), 880, H, b.get("aria") or "Multi-horizon roadmap", b.get("caption", ""))


def build_chart_week(b: dict, uid: int) -> str:
    days = b.get("days") or ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    focus_days = set(b.get("focus_days", []))
    t0, t1 = _parse_hr(b.get("start", "08:30")), _parse_hr(b.get("end", "22:00"))
    span = max(1.0, t1 - t0)
    x0, col_step, col_w = 76, 112, 104
    y0, plot_h = 36, 304
    H = y0 + plot_h + 18
    out = ['      <g font-size="11.5" fill="var(--ink)">']

    for di, d in enumerate(days):
        cx = x0 + di * col_step + col_w // 2
        attr = ' font-weight="700" fill="var(--focus)"' if di in focus_days else ' font-weight="600"'
        out.append(f'        <text x="{cx}" y="20" text-anchor="middle"{attr}>{esc(d)}</text>')
    out.append(f'        <line x1="68" y1="32" x2="{x0 + len(days) * col_step - 8}" y2="32" stroke="var(--line)"/>')

    for tk in b.get("ticks", []):
        tk_lbl = tk["time"] if isinstance(tk, dict) else str(tk)
        tk_foc = isinstance(tk, dict) and tk.get("tone") == "focus"
        ty = round(y0 + (_parse_hr(tk_lbl) - t0) / span * plot_h)
        fill = "var(--focus)" if tk_foc else "var(--muted)"
        fw = ' font-weight="600"' if tk_foc else ""
        out.append(f'        <text x="62" y="{ty + 4}" text-anchor="end" font-size="10.5" fill="{fill}"{fw}>{esc(tk_lbl)}</text>')

    for blk in b.get("blocks", []):
        d_start, d_end = blk.get("days", [0, 0])
        bx = x0 + int(d_start) * col_step + int(blk.get("inset", 0))
        bw = (int(d_end) - int(d_start)) * col_step + col_w - 2 * int(blk.get("inset", 0))
        by = round(y0 + (_parse_hr(blk["from"]) - t0) / span * plot_h)
        bh = max(18, round((_parse_hr(blk["to"]) - _parse_hr(blk["from"])) / span * plot_h))
        tone = blk.get("tone", "panel")
        if tone == "text-only":
            out.append(f'        <text x="{bx + bw // 2}" y="{by + bh // 2 + 4}" text-anchor="middle" font-size="11" fill="var(--muted)">{esc(blk.get("label", ""))}</text>')
            continue
        if tone == "outline-focus":
            b_attr, t_attr = 'fill="var(--panel)" stroke="var(--focus)"', 'fill="var(--focus)" font-weight="600" font-size="10.5"'
        else:
            b_attr, t_attr = _box_style(tone)
        out.append(f'        <rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="4" {b_attr}/>')
        sub = blk.get("sub", "")
        mid_y = (by + bh // 2 - 3) if sub else (by + min(bh // 2 + 4, 32 if bh > 120 else bh // 2 + 4))
        if blk.get("label_top"):
            mid_y = by + 26
        out.append(f'        <text x="{bx + bw // 2}" y="{mid_y}" text-anchor="middle" {t_attr}>{esc(blk.get("label", ""))}</text>')
        if sub:
            out.append(f'        <text x="{bx + bw // 2}" y="{mid_y + 15}" text-anchor="middle" font-size="10" fill="var(--muted)">{esc(sub)}</text>')

    out.append("      </g>")
    return _wrap_fig("\n".join(out), 880, H, b.get("aria") or "7-day weekly schedule", b.get("caption", ""))


CHART_BUILDERS = {
    "chart:bars": build_chart_bars,
    "chart:flow": build_chart_flow,
    "chart:sequence": build_chart_sequence,
    "chart:timeline": build_chart_timeline,
    "chart:gantt": build_chart_gantt,
    "chart:week": build_chart_week,
}


# ---------- Block & Section Renderer ----------

def render_block(b, uid_box: list) -> str:
    if isinstance(b, str):
        return f"  <p>{md(b)}</p>"
    kind = b.get("type", "p")

    if kind in CHART_BUILDERS:
        uid_box[0] += 1
        return CHART_BUILDERS[kind](b, uid_box[0])

    if kind == "p":
        return f'  <p>{md(b.get("text", ""))}</p>'

    if kind == "h3":
        hid = f' id="{esc(b["id"])}"' if b.get("id") else ""
        return f'  <h3{hid}>{md(b.get("title", ""))}</h3>'

    if kind == "verdict":
        lbl = f'    <span class="label">{esc(b["label"])}</span>\n' if b.get("label") else ""
        return f'  <div class="verdict">\n{lbl}    <p>{md(b.get("text", ""))}</p>\n  </div>'

    if kind == "callout":
        tone = b.get("tone", "")
        cls = "callout focus" if tone in ("focus", "ok") else ("callout bad" if tone in ("bad", "risk", "warn") else "callout")
        kl = f'<span class="kind">{esc(b["kind"])}</span>' if b.get("kind") else ""
        return f'  <div class="{cls}">{kl}{md(b.get("text", ""))}</div>'

    if kind == "stats":
        tiles = []
        for it in b.get("items", []):
            tone = it.get("tone", "")
            cls = "stat primary" if tone in ("primary", "focus", "ok") else ("stat bad" if tone in ("bad", "risk") else "stat")
            tiles.append(f'    <div class="{cls}"><span class="v">{esc(it.get("v", ""))}</span><span class="k">{md(it.get("k", ""))}</span></div>')
        return "  <div class=\"stats\">\n" + "\n".join(tiles) + "\n  </div>"

    if kind in ("bullets", "findings"):
        tag = "ul" if kind == "bullets" else 'ol class="findings"'
        end_tag = "ul" if kind == "bullets" else "ol"
        lis = "\n".join(f"    <li>{md(it)}</li>" for it in b.get("items", []))
        return f"  <{tag}>\n{lis}\n  </{end_tag}>"

    if kind == "steps":
        lis = []
        for it in b.get("items", []):
            if isinstance(it, str):
                lis.append(f"    <li>{md(it)}</li>")
                continue
            tone = it.get("tone", "")
            cls = f' class="{tone}"' if tone in ("focus", "bad", "ok", "warn") else ""
            ex = ""
            if it.get("ex"):
                k, v = it["ex"][0], it["ex"][1]
                ex = f'\n      <div class="ex"><span class="k">{esc(k)}</span><code>{esc(v)}</code></div>'
            body = f' — {md(it["text"])}' if it.get("text") else ""
            lis.append(f'    <li{cls}><strong>{md(it.get("title", ""))}</strong>{body}{ex}</li>')
        return '  <ol class="steps">\n' + "\n".join(lis) + "\n  </ol>"

    if kind == "cards":
        cols = "grid3" if int(b.get("cols", 2)) == 3 else "grid2"
        cards = []
        for it in b.get("items", []):
            tone = it.get("tone", "")
            cls = f"card {tone}" if tone in ("focus", "bad", "ok", "warn") else "card"
            cards.append(f'    <div class="{cls}">\n      <h4>{md(it.get("title", ""))}</h4>\n      <p>{md(it.get("text", ""))}</p>\n    </div>')
        return f'  <div class="{cols}">\n' + "\n".join(cards) + "\n  </div>"

    if kind == "table":
        cap = f'    <p class="cap">{md(b["caption"])}</p>\n' if b.get("caption") else ""
        num_cols = set(b.get("num_cols", []))
        ths = "".join(
            f'<th{" class=\"num\"" if i in num_cols else ""}>{md(h)}</th>'
            for i, h in enumerate(b.get("headers", []))
        )
        trs = [f"      <tr>{ths}</tr>"]
        for r in b.get("rows", []):
            if isinstance(r, dict):
                cells = r.get("cells", [])
                rt = r.get("tone", "")
                rcls = ' class="key-row"' if rt in ("key", "focus") else (' class="risk-row"' if rt in ("risk", "bad") else "")
            else:
                cells, rcls = r, ""
            tds = "".join(
                f'<td{" class=\"num\"" if i in num_cols else ""}>{md(c)}</td>'
                for i, c in enumerate(cells)
            )
            trs.append(f"      <tr{rcls}>{tds}</tr>")
        return f'  <div class="tbl">\n{cap}    <table>\n' + "\n".join(trs) + "\n    </table>\n  </div>"

    if kind == "details":
        inner = []
        if b.get("code"):
            inner.append(f'      <pre><code>{esc(b["code"])}</code></pre>')
        for sub_b in b.get("blocks", []):
            inner.append(render_block(sub_b, uid_box))
        if b.get("items"):
            lis = "\n".join(f"        <li>{md(x)}</li>" for x in b["items"])
            inner.append(f"      <ul>\n{lis}\n      </ul>")
        return (
            f'  <details class="more">\n'
            f'    <summary>{md(b.get("summary", "Details"))}</summary>\n'
            f'    <div class="body">\n' + "\n".join(inner) + "\n    </div>\n  </details>"
        )

    if kind == "image":
        src = b.get("src", "")
        if not src.startswith("data:") and not src.startswith("@@"):
            src = f"@@{src}@@"
        cap = f'\n    <figcaption>{md(b["caption"])}</figcaption>' if b.get("caption") else ""
        return f'  <figure class="fig">\n    <img alt="{esc(b.get("alt", ""))}" src="{esc(src)}">{cap}\n  </figure>'

    if kind == "svg":
        cap = f'\n    <figcaption>{md(b["caption"])}</figcaption>' if b.get("caption") else ""
        return f'  <figure class="fig">\n    {b.get("svg", "")}{cap}\n  </figure>'

    return ""


def compile_spec(spec: dict) -> str:
    lang = spec.get("lang", "en")
    if lang not in LABELS:
        raise ValueError(f"Unsupported lang={lang!r}; must be 'en' or 'vi'")
    title = spec.get("title", "Untitled Document")
    date = spec.get("date") or dt.date.today().isoformat()

    tpl = TEMPLATE.read_text(encoding="utf-8")
    fills = dict(LABELS[lang])
    if spec.get("footer"):
        fills["FOOTER"] = spec["footer"]
    fills.update({
        "LANG": lang,
        "TITLE": esc(title),
        "DATE": esc(date),
        "EYEBROW": md(spec.get("eyebrow", "Document")),
        "SUBTITLE": md(spec.get("subtitle", "")),
    })

    meta_html = [f'    <li><b>{fills["L_DATE"]}</b>{esc(date)}</li>']
    for item in spec.get("meta", []):
        k, v = item[0], item[1]
        meta_html.append(f"    <li><b>{esc(k)}</b>{esc(v)}</li>")

    pin_items = spec.get("pin_summary", [])
    pin_html = ""
    if pin_items:
        p_lbl = f' data-label="{esc(spec["pin_label"])}"' if spec.get("pin_label") else ""
        lis = "\n".join(f"    <li>{md(x)}</li>" for x in pin_items)
        pin_html = f"\n  <ul class=\"pin-summary\"{p_lbl}>\n{lis}\n  </ul>"

    uid_box = [0]
    sec_chunks = []
    for idx, sec in enumerate(spec.get("sections", []), 1):
        sid = sec.get("id") or f"s{idx}"
        gist_attr = f' data-gist="{esc(sec["gist"])}"' if sec.get("gist") else ""
        body_parts = [f'<section id="{esc(sid)}">', f'  <h2>{md(sec.get("title", ""))}</h2>']
        if sec.get("point") or sec.get("gist"):
            pt = md(sec.get("point") or sec.get("gist"))
            body_parts.append(f'  <p class="sec-point"{gist_attr}>{pt}</p>')
        for blk in sec.get("blocks", []):
            rendered = render_block(blk, uid_box)
            if rendered:
                body_parts.append(rendered)
        body_parts.append("</section>")
        sec_chunks.append("\n".join(body_parts))

    if spec.get("glossary"):
        rows = ["      <tr><th>Term</th><th>Original</th><th>Meaning</th></tr>"]
        for row in spec["glossary"]:
            t, orig, m = row[0], row[1], row[2]
            rows.append(f"      <tr><td><strong>{esc(t)}</strong></td><td><code>{esc(orig)}</code></td><td>{md(m)}</td></tr>")
        sec_chunks.append(
            '<section id="glossary">\n  <h2>Glossary</h2>\n  <div class="tbl">\n    <table>\n'
            + "\n".join(rows)
            + "\n    </table>\n  </div>\n</section>"
        )

    if spec.get("sources"):
        src_lis = []
        for i, src in enumerate(spec["sources"], 1):
            raw_id = str(src.get("id") or f"S{i}").lstrip("#")
            num = re.sub(r"^(?:src-|S|s)", "", raw_id)
            li_id = f"src-{num}"
            disp_id = f"S{num}"
            tr = f'\n        <span class="tr">{md(src["translation"])}</span>' if src.get("translation") else ""
            note = f'\n      <div class="src-note">{md(src["note"])}</div>' if src.get("note") else ""
            src_lis.append(
                f'    <li id="{esc(li_id)}">\n'
                f'      <div class="src-head"><span class="src-id">{esc(disp_id)}</span>'
                f'<span class="src-type">{esc(src.get("type", "Doc"))}</span>\n'
                f'        <span class="src-title">{esc(src.get("title", ""))}</span></div>\n'
                f'      <div class="src-loc">{md(src.get("loc", ""))}</div>\n'
                f'      <blockquote class="src-quote">{esc(src.get("quote", ""))}{tr}</blockquote>{note}\n'
                f"    </li>"
            )
        sec_title = "Nguồn tham khảo" if lang == "vi" else "Sources"
        sec_chunks.append(
            f'<section id="sources">\n  <h2>{sec_title}</h2>\n  <ol class="sources">\n'
            + "\n".join(src_lis)
            + "\n  </ol>\n</section>"
        )

    for k, v in fills.items():
        tpl = tpl.replace("{{" + k + "}}", v)

    tpl = re.sub(
        r'<ul class="meta">.*?</ul>',
        "<ul class=\"meta\">\n" + "\n".join(meta_html) + "\n  </ul>" + pin_html,
        tpl,
        count=1,
        flags=re.S,
    )
    tpl = re.sub(
        r"<!-- The outline is chosen per document.*?\{\{SECTIONS\}\}",
        "\n\n".join(sec_chunks),
        tpl,
        count=1,
        flags=re.S,
    )
    return tpl


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, help="JSON spec file path, or '-' for stdin")
    ap.add_argument("--out", help="Output .html path (optional when kaneki-library is installed)")
    ap.add_argument("--kind", help="Library kind: learn|research|eng|fde|analysis|reference|other")
    ap.add_argument("--series", help="Library series id")
    ap.add_argument("--supersedes", help="Library page id this page replaces")
    ap.add_argument("--summary", help="One-line library summary (defaults to spec.summary or spec.subtitle)")
    ap.add_argument("--from", dest="from_", default=".", help="Project folder for library lookup (default: cwd)")
    ap.add_argument("--no-lib", action="store_true", help="Skip kaneki-library placement and registration")
    ap.add_argument("--base", help="Base folder for @@image@@ paths (default: output folder)")
    ap.add_argument("--force", action="store_true", help="Overwrite existing output .html")
    ap.add_argument("--rm-spec", action="store_true", help="Delete --spec file after successful build")
    a = ap.parse_args(argv)

    raw_spec = sys.stdin.read() if a.spec == "-" else pathlib.Path(a.spec).read_text(encoding="utf-8")
    spec = json.loads(raw_spec)

    lang = spec.get("lang", "en")
    title = spec.get("title", "Untitled Document")
    kind = a.kind or spec.get("kind")
    series = a.series if a.series is not None else spec.get("series")
    supersedes = a.supersedes or spec.get("supersedes")
    summary = a.summary or spec.get("summary") or spec.get("subtitle") or ""

    use_lib = (LIB is not None) and (not a.no_lib)
    placed_info = None

    if a.out:
        if not a.out.strip() or not a.out.lower().endswith(".html"):
            print(f"ERROR: --out must end in .html (got {a.out!r})", file=sys.stderr)
            return 2
        out = pathlib.Path(a.out)
    elif use_lib:
        try:
            root, created, outside = LIB.ensure_library(a.from_, lang=lang)
            placed_info = LIB.plan_page(root, LIB.load(root), title, series, kind, "doc", None)
            placed_info["created_library"] = created
            if created:
                placed_info["library_name"] = LIB.load(root)["name"]
                placed_info["pages_outside_library"] = outside
            out = pathlib.Path(placed_info["path"])
        except LIB.LibError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
    else:
        print("ERROR: --out <file.html> is required when kaneki-library is not installed (or --no-lib is set)", file=sys.stderr)
        return 2

    if out.exists() and not a.force:
        print(f"ERROR: {out} already exists (pass --force to overwrite)", file=sys.stderr)
        return 2

    rendered = compile_spec(spec)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rendered, encoding="utf-8", newline="\n")

    if "@@" in rendered:
        cmd = [sys.executable, str(HERE / "embed_images.py"), str(out)]
        if a.base:
            cmd += ["--base", a.base]
        rc = subprocess.call(cmd)
        if rc != 0:
            return rc

    rc = check_doc.validate(out)
    if rc != 0:
        return rc

    if use_lib:
        lib_root = LIB.find_root(out.resolve())
        if lib_root is not None:
            add_args = ["add", str(out.resolve())]
            if kind:
                add_args += ["--kind", kind]
            if summary:
                add_args += ["--summary", summary]
            if series:
                add_args += ["--series", series]
            if supersedes:
                add_args += ["--supersedes", supersedes]
            rc_lib = LIB.main(add_args)
            if rc_lib != 0:
                return rc_lib
            rc_chk = LIB.main(["check", "--from", str(lib_root)])
            if rc_chk != 0:
                return rc_chk
            if placed_info and placed_info.get("created_library"):
                print(f"LIB    created library '{placed_info['library_name']}' at {lib_root} "
                      f"(outside_pages={placed_info.get('pages_outside_library', 0)})")
        else:
            print(f"LIB    standalone page outside any kaneki library: {out.resolve()}")

    if a.rm_spec and a.spec != "-":
        try:
            pathlib.Path(a.spec).unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
