"""Render v4.1 clean editorial HTML dashboards (Full + NDA), Markdown report, and SVG share card.

Follows UI_DESIGN.md:
- Clean editorial light default + dark theme toggle
- 3-second executive summary + Top 5 Aces / Top 5 Needs-Attention cards
- Interactive search, kind/status filters, sort, and 3-view tabs (Projects / Table / Archetypes)
- Collapsed accordions by default for effortless scanning across 100+ agents
"""

from __future__ import annotations

import html
import json
import math
from typing import Any

AXIS_LABELS: list[tuple[str, str]] = [
    ("contract_determinism", "계약·결정성"),
    ("control_safety", "통제·안전"),
    ("observability_recovery", "관측·복구"),
    ("harness_modularity", "구조·완성도"),
    ("maturity_usage", "실사용·진화"),
]


KIND_PALETTE: dict[str, tuple[str, str]] = {
    "code-agent": ("#2563eb", "#93c5fd"),
    "declarative-agent": ("#059669", "#6ee7b7"),
    "mcp-server": ("#7c3aed", "#c4b5fd"),
    "hook-mod": ("#d97706", "#fcd34d"),
    "daemon-agent": ("#e11d48", "#fda4af"),
}


def _bot_avatar_svg(name: str, kind: str, tier: str, status: str, size: int = 34) -> str:
    """Generate a deterministic cute 8x8 symmetric pixel-bot SVG avatar (zero external deps)."""
    h = 2166136261
    for ch in f"{name}:{kind}":
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    body, accent = KIND_PALETTE.get(kind, ("#334155", "#94a3b8"))

    rects: list[str] = []
    # Top accessory by kind
    if kind == "code-agent":
        rects.append(f'<rect x="3" y="0" width="2" height="1" fill="{accent}"/>')
        rects.append(f'<rect x="3.5" y="1" width="1" height="1" fill="{body}"/>')
    elif kind == "declarative-agent":
        rects.append(f'<rect x="2" y="0" width="1" height="1" fill="{accent}"/>')
        rects.append(f'<rect x="3.5" y="0" width="1" height="1" fill="{accent}"/>')
        rects.append(f'<rect x="5" y="0" width="1" height="1" fill="{accent}"/>')
        rects.append(f'<rect x="2" y="1" width="4" height="1" fill="{accent}"/>')
    elif kind == "mcp-server":
        rects.append(f'<rect x="1" y="1" width="1" height="2" fill="{accent}"/>')
        rects.append(f'<rect x="6" y="1" width="1" height="2" fill="{accent}"/>')
    else:
        rects.append(f'<rect x="2" y="0" width="4" height="1" fill="{accent}"/>')

    # Symmetric 4x4 face/body matrix (cols 1..4 mirrored to 6..3, rows 2..6)
    for r in range(2, 7):
        for c in range(1, 4):
            bit = (h >> ((r - 2) * 3 + (c - 1))) & 1
            always_core = (r in (3, 4, 5) and c in (2, 3))
            if bit or always_core:
                rects.append(f'<rect x="{c}" y="{r}" width="1" height="1" fill="{body}"/>')
                rects.append(f'<rect x="{7 - c}" y="{r}" width="1" height="1" fill="{body}"/>')

    # Feet
    rects.append(f'<rect x="2" y="7" width="1" height="1" fill="{accent}"/>')
    rects.append(f'<rect x="5" y="7" width="1" height="1" fill="{accent}"/>')

    # Eyes / expression by status & tier
    if status == "Dormant":
        rects.append('<rect x="2" y="4" width="1.2" height="0.45" fill="#ffffff"/>')
        rects.append('<rect x="4.8" y="4" width="1.2" height="0.45" fill="#ffffff"/>')
        rects.append('<text x="6.4" y="2.2" font-size="2.1" font-weight="800" fill="#94a3b8">z</text>')
    elif tier in ("S", "A"):
        rects.append('<rect x="2.1" y="3.5" width="1.1" height="1.1" rx="0.2" fill="#ffffff"/>')
        rects.append('<rect x="4.8" y="3.5" width="1.1" height="1.1" rx="0.2" fill="#ffffff"/>')
        rects.append('<rect x="3" y="5.3" width="2" height="0.5" rx="0.2" fill="#ffffff"/>')
    else:
        rects.append('<rect x="2.2" y="3.6" width="1" height="1" fill="#ffffff"/>')
        rects.append('<rect x="4.8" y="3.6" width="1" height="1" fill="#ffffff"/>')
        rects.append('<rect x="3.2" y="5.4" width="1.6" height="0.45" fill="#ffffff"/>')

    return f'<svg viewBox="0 0 8 8" width="{size}" height="{size}" shape-rendering="crispEdges" aria-hidden="true">{"".join(rects)}</svg>'


def _radar_svg(axes: dict[str, float]) -> str:
    cx, cy, r = 145, 132, 86
    n = len(AXIS_LABELS)
    grid_lines: list[str] = []
    for ring in (0.25, 0.5, 0.75, 1.0):
        pts = [
            f"{cx + r * ring * math.cos(-math.pi / 2 + 2 * math.pi * i / n):.1f},{cy + r * ring * math.sin(-math.pi / 2 + 2 * math.pi * i / n):.1f}"
            for i in range(n)
        ]
        grid_lines.append(f'<polygon points="{" ".join(pts)}" fill="none" class="radar-grid" stroke-width="1"/>')

    spokes, labels, data_pts = [], [], []
    for i, (key, label) in enumerate(AXIS_LABELS):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        spokes.append(
            f'<line x1="{cx}" y1="{cy}" x2="{cx + r * math.cos(ang):.1f}" y2="{cy + r * math.sin(ang):.1f}" class="radar-grid" stroke-width="1"/>'
        )
        val = axes.get(key, 0.0)
        labels.append(
            f'<text x="{cx + (r + 28) * math.cos(ang):.1f}" y="{cy + (r + 18) * math.sin(ang):.1f}" text-anchor="middle" class="radar-label" font-size="11.5" font-weight="600">{html.escape(label)} {val:.1f}</text>'
        )
        ratio = max(0.0, min(1.0, val / 20.0))
        data_pts.append(f"{cx + r * ratio * math.cos(ang):.1f},{cy + r * ratio * math.sin(ang):.1f}")

    return (
        '<svg viewBox="0 0 290 268" width="290" height="268" role="img" aria-label="5-axis score radar">'
        + "".join(grid_lines)
        + "".join(spokes)
        + f'<polygon points="{" ".join(data_pts)}" class="radar-area" stroke-width="2.2"/>'
        + "".join(labels)
        + "</svg>"
    )


def _safe_json_for_script(data: Any) -> str:
    """Escape closing script tags so embedded JSON is always XSS-safe."""
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def render_dashboard_html(audit: dict[str, Any], is_nda: bool = False) -> str:
    s = audit["summary"]
    rel = s["relative"]
    axes = s["overall_axes"]
    best_axis_key = max(axes, key=axes.get) if axes else "contract_determinism"
    worst_axis_key = min(axes, key=axes.get) if axes else "maturity_usage"
    axis_name_map = dict(AXIS_LABELS)

    mode_badge = "NDA 익명 모드" if is_nda else "로컬 전체 모드"
    mode_class = "badge-nda" if is_nda else "badge-local"
    judge_note = "에이전트 2차 의미 판정" if s.get("judged_by_agent") else "오프라인 결정론 판정"

    # Build compact client payload (only fields needed by UI)
    ui_agents = []
    for ag in audit.get("agents", []):
        ui_agents.append(
            {
                "name": ag["agent_name"],
                "repo": ag["repo_name"],
                "path": "" if is_nda else ag.get("rel_path", ""),
                "kind": ag["kind"],
                "kind_label": ag["kind_label"],
                "arch": ag["archetype"],
                "arch_label": ag["archetype_label"],
                "role": ag.get("role_summary", ""),
                "status": ag.get("usage_status", "Experimental"),
                "lines": ag.get("lines", 0),
                "commits": ag.get("file_git", {}).get("commits", 0),
                "has_test": bool(ag.get("has_unit_test")),
                "score": ag["score"]["total"],
                "tier": ag["score"]["tier"],
                "checks": ag["score"].get("checks", []),
            }
        )

    top_aces = ui_agents[:5]
    needs_attention = sorted(ui_agents, key=lambda x: (x["score"], x["name"]))[:5]

    def _mini_list(items: list[dict[str, Any]], empty_msg: str) -> str:
        if not items:
            return f'<p class="muted">{html.escape(empty_msg)}</p>'
        rows = []
        for it in items:
            avatar = _bot_avatar_svg(it["name"], it["kind"], it["tier"], it["status"], size=32)
            rows.append(
                f"""<div class="mini-row">
                  <div class="mini-left">
                    <span class="bot-avatar-inline">{avatar}</span>
                    <span class="tier tier-{html.escape(it['tier'])}">{html.escape(it['tier'])}</span>
                    <div style="min-width:0;">
                      <div class="mini-title">{html.escape(it['name'])} <span class="mini-repo">{html.escape(it['repo'])}</span></div>
                      <div class="mini-sub">{html.escape(it['kind_label'])} · {html.escape(it['status'])}</div>
                    </div>
                  </div>
                  <div class="mini-score">{it['score']}</div>
                </div>"""
            )
        return "".join(rows)

    kind_chips = "".join(
        f'<div class="stat-pill"><span class="stat-lbl">{html.escape(k["label"])}</span><strong>{k["count"]}개</strong><span class="stat-avg">평균 {k["avg_score"]}</span></div>'
        for k in s.get("kinds", [])
    )

    opt_in_payload = html.escape(
        json.dumps(
            {
                "overall_score": s["overall_score"],
                "overall_tier": s["overall_tier"],
                "primary_archetype": s["primary_archetype"],
                "total_agents_count": s["total_agents_count"],
                "overall_axes": s["overall_axes"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )

    embedded_data = _safe_json_for_script({"agents": ui_agents, "archetypes": s.get("archetypes", []), "is_nda": is_nda})

    return f"""<!doctype html>
<html lang="ko" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>agent-doctor — 개별 에이전트 진단 대시보드</title>
<style>
  :root {{
    --bg: #f6f8fa;
    --surface: #ffffff;
    --surface-sub: #f1f5f9;
    --border: #e2e8f0;
    --border-strong: #cbd5e1;
    --text: #0f172a;
    --muted: #475569;
    --subtle: #64748b;
    --accent: #1d4ed8;
    --accent-soft: #eff6ff;
    --pass: #059669;
    --pass-bg: #ecfdf5;
    --warn: #b45309;
    --warn-bg: #fffbeb;
    --fail: #dc2626;
    --fail-bg: #fef2f2;
    --radar-grid: #cbd5e1;
    --radar-area: rgba(29, 78, 216, 0.18);
    --radar-stroke: #1d4ed8;
    --shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
  }}
  [data-theme="dark"] {{
    --bg: #0b1120;
    --surface: #111827;
    --surface-sub: #1e293b;
    --border: #1f2937;
    --border-strong: #334155;
    --text: #f1f5f9;
    --muted: #94a3b8;
    --subtle: #64748b;
    --accent: #38bdf8;
    --accent-soft: rgba(56, 189, 248, 0.12);
    --pass: #34d399;
    --pass-bg: rgba(16, 185, 129, 0.14);
    --warn: #fbbf24;
    --warn-bg: rgba(245, 158, 11, 0.14);
    --fail: #f87171;
    --fail-bg: rgba(239, 68, 68, 0.14);
    --radar-grid: #334155;
    --radar-area: rgba(56, 189, 248, 0.24);
    --radar-stroke: #38bdf8;
    --shadow: none;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Pretendard", "Segoe UI", sans-serif;
    background: var(--bg);
    color: var(--text);
    font-size: 14.5px;
    line-height: 1.55;
    font-variant-numeric: tabular-nums;
  }}
  .wrap {{ max-width: 1140px; margin: 0 auto; padding: 24px 20px 72px; }}

  /* Top Compact Masthead */
  .topbar {{
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap;
    gap: 12px; padding-bottom: 18px; border-bottom: 1px solid var(--border); margin-bottom: 22px;
  }}
  .brand {{ display: flex; align-items: baseline; gap: 10px; }}
  .brand h1 {{ margin: 0; font-size: 1.45rem; letter-spacing: -0.025em; font-weight: 800; }}
  .brand-meta {{ color: var(--muted); font-size: 0.85rem; }}
  .top-actions {{ display: flex; align-items: center; gap: 8px; }}
  .badge-local {{ background: var(--accent-soft); color: var(--accent); border: 1px solid var(--border-strong); padding: 5px 11px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; }}
  .badge-nda {{ background: var(--pass-bg); color: var(--pass); border: 1px solid var(--pass); padding: 5px 11px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; }}
  .btn-ghost {{
    background: var(--surface); color: var(--text); border: 1px solid var(--border-strong);
    padding: 6px 12px; border-radius: 8px; font-size: 0.82rem; font-weight: 600; cursor: pointer;
  }}
  .btn-ghost:hover {{ background: var(--surface-sub); }}

  /* Cards & Grid */
  .card {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 20px 22px; box-shadow: var(--shadow); margin-bottom: 18px;
  }}
  .exec-grid {{ display: grid; grid-template-columns: 1.3fr 1fr; gap: 18px; margin-bottom: 18px; }}
  .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-bottom: 18px; }}
  @media (max-width: 820px) {{ .exec-grid, .two-col {{ grid-template-columns: 1fr; }} }}

  .score-row {{ display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap; }}
  .score-num {{ font-size: 3.1rem; font-weight: 800; letter-spacing: -0.03em; color: var(--accent); line-height: 1; }}
  .score-denom {{ font-size: 1.1rem; color: var(--muted); font-weight: 600; }}
  .tier-pill {{
    display: inline-flex; align-items: center; justify-content: center;
    width: auto; height: auto; padding: 5px 12px; border-radius: 999px;
    font-weight: 800; font-size: 0.86rem; white-space: nowrap; line-height: 1.2;
  }}
  .insight-line {{
    margin: 14px 0 16px; padding: 11px 14px; background: var(--surface-sub);
    border-left: 3px solid var(--accent); border-radius: 0 8px 8px 0; font-size: 0.9rem; color: var(--text);
  }}
  .stat-strip {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; }}
  .stat-pill {{
    background: var(--surface-sub); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px;
    display: flex; flex-direction: column; gap: 2px;
  }}
  .stat-lbl {{ font-size: 0.8rem; color: var(--muted); }}
  .stat-pill strong {{ font-size: 1.15rem; }}
  .stat-avg {{ font-size: 0.78rem; color: var(--subtle); }}

  .radar-box {{ display: flex; flex-direction: column; align-items: center; justify-content: center; }}
  .radar-grid {{ stroke: var(--radar-grid); }}
  .radar-area {{ fill: var(--radar-area); stroke: var(--radar-stroke); }}
  .radar-label {{ fill: var(--text); }}

  /* Highlights (Top 5) */
  h2 {{ margin: 0 0 14px; font-size: 1.05rem; font-weight: 700; letter-spacing: -0.01em; }}
  .mini-row {{
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
    padding: 9px 0; border-bottom: 1px solid var(--border);
  }}
  .mini-row:last-child {{ border-bottom: 0; padding-bottom: 0; }}
  .mini-left {{ display: flex; align-items: center; gap: 10px; min-width: 0; }}
  .mini-title {{ font-weight: 600; font-size: 0.92rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .mini-repo {{ color: var(--muted); font-weight: 400; font-size: 0.82rem; margin-left: 4px; }}
  .mini-sub {{ color: var(--subtle); font-size: 0.8rem; }}
  .mini-score {{ font-weight: 800; font-size: 1rem; color: var(--text); }}

  /* Roster Gallery */
  .roster-grid {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
    gap: 10px;
  }}
  .bot-tile {{
    background: var(--surface-sub); border: 1px solid var(--border); border-radius: 12px;
    padding: 10px 8px; text-align: center; cursor: pointer;
    transition: transform .12s, border-color .12s, background .12s;
  }}
  .bot-tile:hover {{ transform: translateY(-2px); border-color: var(--accent); background: var(--surface); }}
  .bot-tile-name {{
    font-size: 0.78rem; font-weight: 700; margin-top: 6px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .bot-tile-sub {{ font-size: 0.72rem; color: var(--muted); }}
  .bot-avatar-inline {{ display: inline-flex; align-items: center; flex-shrink: 0; }}

  /* Tier Badges */
  .tier {{
    display: inline-flex; align-items: center; justify-content: center;
    width: 26px; height: 26px; border-radius: 7px; font-weight: 800; font-size: 0.82rem; flex-shrink: 0;
  }}
  .tier-S {{ background: #1d4ed8; color: #fff; }}
  .tier-A {{ background: #059669; color: #fff; }}
  .tier-B {{ background: #d97706; color: #fff; }}
  .tier-C {{ background: #dc2626; color: #fff; }}
  .tier-D {{ background: #64748b; color: #fff; }}

  /* Workbench Controls */
  .controls {{ display: flex; flex-direction: column; gap: 12px; margin-bottom: 16px; }}
  .controls-top {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; }}
  .tabs {{ display: inline-flex; background: var(--surface-sub); padding: 4px; border-radius: 10px; border: 1px solid var(--border); }}
  .tab {{
    border: 0; background: transparent; color: var(--muted); padding: 7px 14px; border-radius: 7px;
    font-weight: 600; font-size: 0.86rem; cursor: pointer;
  }}
  .tab.active {{ background: var(--surface); color: var(--text); box-shadow: var(--shadow); }}
  .search-row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
  .search-input {{
    flex: 1; min-width: 220px; padding: 9px 13px; border-radius: 9px;
    border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); font-size: 0.9rem;
  }}
  select {{
    padding: 9px 12px; border-radius: 9px; border: 1px solid var(--border-strong);
    background: var(--surface); color: var(--text); font-size: 0.86rem; font-weight: 500;
  }}
  .filter-bar {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
  .chip {{
    border: 1px solid var(--border-strong); background: var(--surface); color: var(--muted);
    padding: 5px 11px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; cursor: pointer;
  }}
  .chip.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  .count-note {{ font-size: 0.84rem; color: var(--muted); margin-left: auto; }}

  /* Project Accordion (Collapsed by default!) */
  .repo-acc {{
    border: 1px solid var(--border); border-radius: 12px; background: var(--surface);
    margin-bottom: 10px; overflow: hidden;
  }}
  .repo-acc > summary {{
    cursor: pointer; list-style: none; padding: 14px 18px;
    display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
    background: var(--surface); transition: background .12s;
  }}
  .repo-acc > summary:hover {{ background: var(--surface-sub); }}
  .repo-acc[open] > summary {{ border-bottom: 1px solid var(--border); background: var(--surface-sub); }}
  .repo-title {{ font-weight: 700; font-size: 1rem; }}
  .repo-cnt {{ color: var(--accent); font-weight: 700; font-size: 0.88rem; margin-left: 8px; }}
  .repo-list {{ padding: 12px 16px; display: flex; flex-direction: column; gap: 8px; }}

  /* Individual Agent Row */
  .ag-item {{
    border: 1px solid var(--border); border-radius: 10px; background: var(--bg);
    padding: 11px 14px;
  }}
  .ag-item > summary {{ cursor: pointer; list-style: none; }}
  .ag-top {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .ag-name-wrap {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .ag-name {{ font-weight: 700; font-size: 0.94rem; }}
  .pill {{
    background: var(--surface); border: 1px solid var(--border); color: var(--muted);
    padding: 2px 8px; border-radius: 6px; font-size: 0.78rem; font-weight: 600;
  }}
  .pill-active {{ background: var(--pass-bg); color: var(--pass); border-color: transparent; }}
  .pill-dormant {{ background: var(--fail-bg); color: var(--fail); border-color: transparent; }}
  .ag-role {{ margin: 6px 0 4px; font-size: 0.88rem; color: var(--text); max-width: 72ch; }}
  .ag-meta {{ display: flex; flex-wrap: wrap; gap: 12px; font-size: 0.8rem; color: var(--subtle); }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.78rem; color: var(--subtle); }}
  .chk-list {{ margin: 10px 0 0; padding: 10px 0 0 18px; border-top: 1px solid var(--border); font-size: 0.84rem; }}
  .chk-list li {{ margin-bottom: 4px; }}
  .st-pass {{ color: var(--pass); font-weight: 700; margin-right: 6px; }}
  .st-warn {{ color: var(--warn); font-weight: 700; margin-right: 6px; }}
  .st-fail {{ color: var(--fail); font-weight: 700; margin-right: 6px; }}

  /* Data Table View */
  .tbl-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
  th, td {{ text-align: left; padding: 11px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }}
  th {{ color: var(--muted); font-weight: 700; background: var(--surface-sub); }}
  tr:hover td {{ background: var(--surface-sub); }}

  /* Archetype Bars */
  .arch-row {{ margin-bottom: 14px; }}
  .arch-head {{ display: flex; justify-content: space-between; font-size: 0.92rem; margin-bottom: 5px; }}
  .bar-bg {{ height: 10px; background: var(--surface-sub); border-radius: 999px; overflow: hidden; }}
  .bar-fill {{ height: 100%; background: var(--accent); border-radius: 999px; }}

  /* Opt-in Share */
  .share-details summary {{ cursor: pointer; font-weight: 700; font-size: 0.95rem; }}
  pre {{ background: var(--surface-sub); padding: 14px; border-radius: 10px; overflow-x: auto; font-size: 0.82rem; border: 1px solid var(--border); }}
  .btn-primary {{ background: var(--accent); color: #fff; border: 0; padding: 8px 14px; border-radius: 8px; font-weight: 600; cursor: pointer; font-size: 0.86rem; }}
  .muted {{ color: var(--muted); }}
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div class="brand">
      <h1>agent-doctor</h1>
      <span class="brand-meta">{html.escape(audit['scanned_at'][:10])} · {judge_note}</span>
    </div>
    <div class="top-actions">
      <span class="{mode_class}">{mode_badge}</span>
      <button id="theme-toggle" class="btn-ghost" type="button">다크 모드</button>
    </div>
  </header>

  <!-- 1층: 3초 요약 -->
  <section class="exec-grid">
    <div class="card" style="margin-bottom:0;">
      <div class="score-row">
        <span class="score-num">{s['overall_score']}</span>
        <span class="score-denom">/ 100</span>
        <span class="tier-{html.escape(s['overall_tier'])} tier-pill">Tier {html.escape(s['overall_tier'])}</span>
        <span class="muted" style="font-size:0.9rem;">전체 상위 <strong>{rel['overall_top_percent']}%</strong> · {html.escape(s['primary_archetype_label'])} 내 상위 <strong>{rel['archetype_top_percent']}%</strong></span>
      </div>
      <div class="insight-line">
        <strong>핵심 진단:</strong> 총 <strong>{s['repos_with_agents_count']}개 프로젝트</strong>에서 <strong>{s['total_agents_count']}개 개별 에이전트</strong>를 찾았습니다.
        가장 강한 축은 <strong>{html.escape(axis_name_map.get(best_axis_key, best_axis_key))} ({axes.get(best_axis_key, 0.0)}/20)</strong>,
        우선 보강할 축은 <strong>{html.escape(axis_name_map.get(worst_axis_key, worst_axis_key))} ({axes.get(worst_axis_key, 0.0)}/20)</strong>입니다.
      </div>
      <div class="stat-strip">
        {kind_chips}
      </div>
    </div>
    <div class="card radar-box" style="margin-bottom:0;">
      {_radar_svg(axes)}
    </div>
  </section>

  <!-- 2층: 내 에이전트 군단 캐릭터 갤러리 (클릭 시 바로 탐색) -->
  <section class="card">
    <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:12px;">
      <h2 style="margin:0;">내 에이전트 군단 (상위 24개 캐릭터 · 클릭하면 바로 필터링)</h2>
      <span class="muted" style="font-size:0.8rem;">파랑: 코드 · 초록: 선언형 · 보라: MCP · 주황: 훅/모드 · 로즈: 상시 데몬</span>
    </div>
    <div id="roster-grid" class="roster-grid"></div>
  </section>

  <!-- 2.5층: 행동 우선순위 Top 5 -->
  <section class="two-col">
    <div class="card" style="margin-bottom:0;">
      <h2>가장 잘 만든 에이전트 Top 5</h2>
      {_mini_list(top_aces, '식별된 에이전트가 없습니다.')}
    </div>
    <div class="card" style="margin-bottom:0;">
      <h2>우선 보강 · 정리 검토 Top 5</h2>
      {_mini_list(needs_attention, '식별된 에이전트가 없습니다.')}
    </div>
  </section>

  <!-- 3층: 인터랙티브 탐색 워크벤치 -->
  <section class="card">
    <div class="controls">
      <div class="controls-top">
        <div class="tabs" role="tablist">
          <button class="tab active" data-view="projects" type="button">프로젝트별 보기</button>
          <button class="tab" data-view="table" type="button">전체 에이전트 표</button>
          <button class="tab" data-view="archetypes" type="button">유형별 분포</button>
        </div>
        <div style="display:flex;gap:8px;align-items:center;">
          <button id="expand-all" class="btn-ghost" type="button">모두 펼치기</button>
          <button id="collapse-all" class="btn-ghost" type="button">모두 접기</button>
        </div>
      </div>

      <div class="search-row">
        <input id="search-input" class="search-input" type="search" placeholder="에이전트 이름, 프로젝트, 역할로 검색...">
        <select id="sort-select" aria-label="정렬 기준">
          <option value="score-desc">점수 높은 순</option>
          <option value="score-asc">점수 낮은 순</option>
          <option value="commits-desc">커밋 많은 순</option>
          <option value="name-asc">이름순</option>
        </select>
      </div>

      <div class="filter-bar" id="kind-filters">
        <button class="chip active" data-kind="all" type="button">전체 형태</button>
        <button class="chip" data-kind="code-agent" type="button">코드 에이전트</button>
        <button class="chip" data-kind="declarative-agent" type="button">선언형 (.md/.toml)</button>
        <button class="chip" data-kind="mcp-server" type="button">MCP 서버</button>
        <button class="chip" data-kind="hook-mod" type="button">실행형 훅/모드</button>
        <button class="chip" data-kind="daemon-agent" type="button">상시 데몬/스케줄</button>
        <span style="width:1px;height:18px;background:var(--border-strong);margin:0 4px;"></span>
        <button class="chip active" data-status="all" type="button">전체 상태</button>
        <button class="chip" data-status="Active" type="button">Active</button>
        <button class="chip" data-status="Used" type="button">Used</button>
        <button class="chip" data-status="Experimental" type="button">Experimental</button>
        <button class="chip" data-status="Dormant" type="button">Dormant</button>
        <span class="count-note" id="match-count"></span>
      </div>
    </div>

    <div id="stage"></div>
  </section>

  <!-- Opt-in 공유 (접힘) -->
  <section class="card">
    <details class="share-details">
      <summary>익명 점수 공개하기 (Opt-in, 선택 사항)</summary>
      <p class="muted" style="font-size:0.86rem;margin:10px 0;">
        모든 진단은 로컬에서만 완료됩니다. 상대점수 리더보드에 참여하고 싶을 때만 아래 익명 숫자 JSON(경로·레포명·코드 미포함)을 복사해 공개 페이지에 제출하세요.
      </p>
      <pre id="optin-json">{opt_in_payload}</pre>
      <button class="btn-primary" type="button" onclick="navigator.clipboard.writeText(document.getElementById('optin-json').textContent); this.textContent='복사 완료!';">익명 JSON 복사</button>
    </details>
  </section>
</div>

<script type="application/json" id="audit-data">{embedded_data}</script>
<script>
(() => {{
  const DATA = JSON.parse(document.getElementById('audit-data').textContent);
  const state = {{ view: 'projects', kind: 'all', status: 'all', q: '', sort: 'score-desc' }};

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, m => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m]));

  const KIND_COLORS = {{
    'code-agent': ['#2563eb', '#93c5fd'],
    'declarative-agent': ['#059669', '#6ee7b7'],
    'mcp-server': ['#7c3aed', '#c4b5fd'],
    'hook-mod': ['#d97706', '#fcd34d'],
    'daemon-agent': ['#e11d48', '#fda4af'],
  }};

  function botSvg(name, kind, tier, status, size = 34) {{
    let h = 2166136261 >>> 0;
    const seed = name + ':' + kind;
    for (let i = 0; i < seed.length; i++) {{
      h = Math.imul(h ^ seed.charCodeAt(i), 16777619) >>> 0;
    }}
    const [body, accent] = KIND_COLORS[kind] || ['#334155', '#94a3b8'];
    let r = '';
    if (kind === 'code-agent') {{
      r += `<rect x="3" y="0" width="2" height="1" fill="${{accent}}"/><rect x="3.5" y="1" width="1" height="1" fill="${{body}}"/>`;
    }} else if (kind === 'declarative-agent') {{
      r += `<rect x="2" y="0" width="1" height="1" fill="${{accent}}"/><rect x="3.5" y="0" width="1" height="1" fill="${{accent}}"/><rect x="5" y="0" width="1" height="1" fill="${{accent}}"/><rect x="2" y="1" width="4" height="1" fill="${{accent}}"/>`;
    }} else if (kind === 'mcp-server') {{
      r += `<rect x="1" y="1" width="1" height="2" fill="${{accent}}"/><rect x="6" y="1" width="1" height="2" fill="${{accent}}"/>`;
    }} else {{
      r += `<rect x="2" y="0" width="4" height="1" fill="${{accent}}"/>`;
    }}
    for (let row = 2; row < 7; row++) {{
      for (let col = 1; col < 4; col++) {{
        const bit = (h >>> ((row - 2) * 3 + (col - 1))) & 1;
        if (bit || (row >= 3 && row <= 5 && col >= 2)) {{
          r += `<rect x="${{col}}" y="${{row}}" width="1" height="1" fill="${{body}}"/><rect x="${{7 - col}}" y="${{row}}" width="1" height="1" fill="${{body}}"/>`;
        }}
      }}
    }}
    r += `<rect x="2" y="7" width="1" height="1" fill="${{accent}}"/><rect x="5" y="7" width="1" height="1" fill="${{accent}}"/>`;
    if (status === 'Dormant') {{
      r += `<rect x="2" y="4" width="1.2" height="0.45" fill="#fff"/><rect x="4.8" y="4" width="1.2" height="0.45" fill="#fff"/><text x="6.4" y="2.2" font-size="2.1" font-weight="800" fill="#94a3b8">z</text>`;
    }} else if (tier === 'S' || tier === 'A') {{
      r += `<rect x="2.1" y="3.5" width="1.1" height="1.1" rx="0.2" fill="#fff"/><rect x="4.8" y="3.5" width="1.1" height="1.1" rx="0.2" fill="#fff"/><rect x="3" y="5.3" width="2" height="0.5" rx="0.2" fill="#fff"/>`;
    }} else {{
      r += `<rect x="2.2" y="3.6" width="1" height="1" fill="#fff"/><rect x="4.8" y="3.6" width="1" height="1" fill="#fff"/><rect x="3.2" y="5.4" width="1.6" height="0.45" fill="#fff"/>`;
    }}
    return `<svg viewBox="0 0 8 8" width="${{size}}" height="${{size}}" shape-rendering="crispEdges" aria-hidden="true">${{r}}</svg>`;
  }}

  // Render interactive Roster Gallery (top 24 agents)
  const rosterEl = document.getElementById('roster-grid');
  if (rosterEl) {{
    rosterEl.innerHTML = DATA.agents.slice(0, 24).map(a => `
      <button class="bot-tile" type="button" data-pick="${{esc(a.name)}}" title="${{esc(a.repo)}} · ${{esc(a.role)}}">
        <div>${{botSvg(a.name, a.kind, a.tier, a.status, 42)}}</div>
        <div class="bot-tile-name">${{esc(a.name)}}</div>
        <div class="bot-tile-sub">${{a.score}}점 · ${{esc(a.tier)}}</div>
      </button>
    `).join('');
    rosterEl.querySelectorAll('.bot-tile').forEach(btn => {{
      btn.addEventListener('click', () => {{
        const input = document.getElementById('search-input');
        input.value = btn.dataset.pick;
        state.q = btn.dataset.pick.toLowerCase();
        render();
        input.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
      }});
    }});
  }}

  // Theme toggle
  const themeBtn = document.getElementById('theme-toggle');
  themeBtn.addEventListener('click', () => {{
    const cur = document.documentElement.getAttribute('data-theme');
    const next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    themeBtn.textContent = next === 'dark' ? '라이트 모드' : '다크 모드';
  }});

  // View tabs
  document.querySelectorAll('.tab').forEach(btn => {{
    btn.addEventListener('click', () => {{
      document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.view = btn.dataset.view;
      render();
    }});
  }});

  // Filter chips
  document.querySelectorAll('[data-kind]').forEach(btn => {{
    btn.addEventListener('click', () => {{
      document.querySelectorAll('[data-kind]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.kind = btn.dataset.kind;
      render();
    }});
  }});
  document.querySelectorAll('[data-status]').forEach(btn => {{
    btn.addEventListener('click', () => {{
      document.querySelectorAll('[data-status]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.status = btn.dataset.status;
      render();
    }});
  }});

  document.getElementById('search-input').addEventListener('input', (e) => {{ state.q = e.target.value.trim().toLowerCase(); render(); }});
  document.getElementById('sort-select').addEventListener('change', (e) => {{ state.sort = e.target.value; render(); }});
  document.getElementById('expand-all').addEventListener('click', () => document.querySelectorAll('#stage details').forEach(d => d.open = true));
  document.getElementById('collapse-all').addEventListener('click', () => document.querySelectorAll('#stage details').forEach(d => d.open = false));

  function filtered() {{
    let list = DATA.agents.filter(a => {{
      if (state.kind !== 'all' && a.kind !== state.kind) return false;
      if (state.status !== 'all' && a.status !== state.status) return false;
      if (state.q) {{
        const hay = (a.name + ' ' + a.repo + ' ' + a.role + ' ' + a.path + ' ' + a.arch_label).toLowerCase();
        if (!hay.includes(state.q)) return false;
      }}
      return true;
    }});
    list.sort((a, b) => {{
      if (state.sort === 'score-desc') return b.score - a.score || a.name.localeCompare(b.name);
      if (state.sort === 'score-asc') return a.score - b.score || a.name.localeCompare(b.name);
      if (state.sort === 'commits-desc') return b.commits - a.commits || b.score - a.score;
      return a.name.localeCompare(b.name);
    }});
    return list;
  }}

  function statusClass(st) {{
    if (st === 'Active') return 'pill pill-active';
    if (st === 'Dormant') return 'pill pill-dormant';
    return 'pill';
  }}

  function renderAgentItem(a) {{
    const checks = (a.checks || []).map(c =>
      `<li><span class="st-${{c.status.toLowerCase().replace('/','')}}">${{esc(c.status)}}</span>${{esc(c.label)}} — ${{esc(c.detail)}}</li>`
    ).join('');
    const pathHtml = a.path ? `<div class="mono">${{esc(a.path)}}</div>` : '';
    return `
      <details class="ag-item">
        <summary>
          <div class="ag-top">
            <div class="ag-name-wrap">
              <span class="bot-avatar-inline">${{botSvg(a.name, a.kind, a.tier, a.status, 28)}}</span>
              <span class="tier tier-${{esc(a.tier)}}">${{esc(a.tier)}}</span>
              <span class="ag-name">${{esc(a.name)}}</span>
              <span class="pill">${{esc(a.kind_label)}}</span>
              <span class="pill">${{esc(a.arch_label)}}</span>
              <span class="${{statusClass(a.status)}}">${{esc(a.status)}}</span>
            </div>
            <div><strong>${{a.score}}</strong><span class="muted"> / 100</span></div>
          </div>
          <p class="ag-role">${{esc(a.role)}}</p>
          ${{pathHtml}}
          <div class="ag-meta">
            <span>규모 ${{a.lines}}줄</span>
            <span>파일 커밋 ${{a.commits}}회</span>
            <span>테스트 ${{a.has_test ? '있음' : '없음'}}</span>
          </div>
        </summary>
        <ul class="chk-list">${{checks}}</ul>
      </details>
    `;
  }}

  function render() {{
    const list = filtered();
    document.getElementById('match-count').textContent = `표시 중: ${{list.length}} / ${{DATA.agents.length}}개`;
    const stage = document.getElementById('stage');

    if (list.length === 0) {{
      stage.innerHTML = '<p class="muted" style="padding:24px 0;text-align:center;">조건에 맞는 에이전트가 없습니다.</p>';
      return;
    }}

    if (state.view === 'projects') {{
      const groups = new Map();
      for (const a of list) {{
        if (!groups.has(a.repo)) groups.set(a.repo, []);
        groups.get(a.repo).push(a);
      }}
      const sortedGroups = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
      // Collapsed by default unless user is actively searching
      const autoOpen = state.q.length > 0 ? ' open' : '';
      stage.innerHTML = sortedGroups.map(([repo, items]) => {{
        const avg = (items.reduce((s, x) => s + x.score, 0) / items.length).toFixed(1);
        const max = Math.max(...items.map(x => x.score));
        return `
          <details class="repo-acc"${{autoOpen}}>
            <summary>
              <div>
                <span class="repo-title">${{esc(repo)}}</span>
                <span class="repo-cnt">에이전트 ${{items.length}}개</span>
              </div>
              <div class="muted" style="font-size:0.86rem;">평균 <strong>${{avg}}</strong> · 최고 ${{max}}</div>
            </summary>
            <div class="repo-list">${{items.map(renderAgentItem).join('')}}</div>
          </details>
        `;
      }}).join('');
    }} else if (state.view === 'table') {{
      const rows = list.map(a => `
        <tr>
          <td><span class="tier tier-${{esc(a.tier)}}">${{esc(a.tier)}}</span></td>
          <td><div style="display:flex;align-items:center;gap:8px;"><span class="bot-avatar-inline">${{botSvg(a.name, a.kind, a.tier, a.status, 26)}}</span><div><strong>${{esc(a.name)}}</strong>${{a.path ? `<div class="mono">${{esc(a.path)}}</div>` : ''}}</div></div></td>
          <td>${{esc(a.repo)}}</td>
          <td><span class="pill">${{esc(a.kind_label)}}</span></td>
          <td><span class="${{statusClass(a.status)}}">${{esc(a.status)}}</span></td>
          <td><strong>${{a.score}}</strong></td>
          <td style="max-width:340px;">${{esc(a.role)}}</td>
        </tr>
      `).join('');
      stage.innerHTML = `
        <div class="tbl-wrap">
          <table>
            <thead><tr><th>등급</th><th>에이전트</th><th>프로젝트</th><th>형태</th><th>상태</th><th>점수</th><th>역할</th></tr></thead>
            <tbody>${{rows}}</tbody>
          </table>
        </div>
      `;
    }} else {{
      const byArch = new Map();
      for (const a of list) {{
        if (!byArch.has(a.arch_label)) byArch.set(a.arch_label, []);
        byArch.get(a.arch_label).push(a);
      }}
      const rows = [...byArch.entries()].sort((a, b) => b[1].length - a[1].length).map(([label, items]) => {{
        const avg = (items.reduce((s, x) => s + x.score, 0) / items.length).toFixed(1);
        const top3 = items.slice(0, 4).map(x => `${{esc(x.name)}}(${{x.score}})`).join(', ');
        return `
          <div class="arch-row">
            <div class="arch-head"><strong>${{esc(label)}}</strong><span class="muted">${{items.length}}개 · 평균 ${{avg}}점</span></div>
            <div class="bar-bg"><div class="bar-fill" style="width:${{Math.min(100, Math.round(avg))}}%"></div></div>
            <div class="muted" style="font-size:0.8rem;margin-top:4px;">대표: ${{top3}}</div>
          </div>
        `;
      }}).join('');
      stage.innerHTML = rows;
    }}
  }}

  render();
}})();
</script>
</body>
</html>
"""


def render_report_md(audit: dict[str, Any]) -> str:
    s = audit["summary"]
    rel = s["relative"]
    lines = [
        "# agent-doctor v4.1 개별 에이전트 바텀업 리포트",
        "",
        f"- 스캔 장비: {', '.join(m.get('label', 'unknown') for m in audit.get('machines', [audit.get('machine', {})]))}",
        f"- 식별된 개별 에이전트: **{s['total_agents_count']}개** ({s['repos_with_agents_count']}개 프로젝트 · 필터링 제외 {s.get('excluded_candidates_count', 0)}건)",
        f"- 종합 절대점수: **{s['overall_score']} / 100 (Tier {s['overall_tier']})** (홈 하네스 보너스 +{s['home_ecosystem_bonus']})",
        f"- 상대점수: 전체 **상위 {rel['overall_top_percent']}%** / 주력 유형({s['primary_archetype_label']}) 내 **상위 {rel['archetype_top_percent']}%**",
        "",
        "## 1. 에이전트 형태(Kind)별 집계",
        "",
        "| 형태 | 개수 | 평균 점수 |",
        "| --- | ---: | ---: |",
    ]
    for k in s.get("kinds", []):
        lines.append(f"| {k['label']} | {k['count']} | {k['avg_score']} |")

    lines.extend(["", "## 2. 바텀업 유형(Archetype)별 집계", "", "| 유형 | 개수 | 평균 점수 | 최고 | 최저 |", "| --- | ---: | ---: | ---: | ---: |"])
    for a in s.get("archetypes", []):
        lines.append(f"| {a['label']} | {a['count']} | {a['avg_score']} | {a['max_score']} | {a['min_score']} |")

    lines.extend(["", "## 3. 프로젝트별 내부 에이전트 목록", ""])
    for grp in audit.get("repos", []):
        lines.append(f"### {grp['repo_name']} ({grp['agent_count']}개 에이전트 · 평균 {grp['avg_score']}점)")
        lines.append("")
        lines.append("| 에이전트 | 형태 | 유형 | 점수 | 등급 | 상태 | 파일 경로 | 역할 |")
        lines.append("| --- | --- | --- | ---: | :---: | --- | --- | --- |")
        for ag in grp.get("agents", []):
            role = ag.get("role_summary", "").replace("|", "/")[:70]
            lines.append(
                f"| `{ag['agent_name']}` | {ag['kind_label']} | {ag['archetype_label']} | {ag['score']['total']} | {ag['score']['tier']} | {ag['usage_status']} | `{ag['rel_path']}` | {role} |"
            )
        lines.append("")

    if audit.get("home_ecosystem"):
        he = audit["home_ecosystem"]
        lines.extend(
            [
                "## 4. 전역 홈 에이전트 생태계",
                "",
                f"- 생태계: {', '.join(he.get('present_ecosystems', []))} · 스킬 {he.get('skills_count', 0)}개 · 훅 {he.get('hooks_count', 0)}개 · MCP {he.get('mcp_configs', 0)}개 · 세션 로그 {he.get('session_logs_count', 0)}개",
            ]
        )

    return "\n".join(lines) + "\n"


def render_share_card_svg(nda_audit: dict[str, Any]) -> str:
    s = nda_audit["summary"]
    rel = s["relative"]
    mascot = _bot_avatar_svg(s["primary_archetype"], "code-agent", s["overall_tier"], "Active", size=88)
    # Strip outer svg wrapper to embed cleanly as a nested <g>
    mascot_inner = mascot.split(">", 1)[1].rsplit("</svg>", 1)[0]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="220" viewBox="0 0 640 220" role="img" aria-label="agent-doctor score card">
  <rect width="640" height="220" rx="16" fill="#ffffff" stroke="#e2e8f0" stroke-width="2"/>
  <rect x="0" y="0" width="8" height="220" rx="4" fill="#1d4ed8"/>
  <text x="34" y="42" fill="#1d4ed8" font-family="-apple-system,Segoe UI,sans-serif" font-size="14" font-weight="700">AGENT-DOCTOR · NDA VERIFIED PROFILE</text>
  <text x="34" y="108" fill="#0f172a" font-family="-apple-system,Segoe UI,sans-serif" font-size="56" font-weight="800">{s['overall_score']}</text>
  <text x="164" y="108" fill="#475569" font-family="-apple-system,Segoe UI,sans-serif" font-size="22" font-weight="600">/100 · Tier {html.escape(s['overall_tier'])}</text>
  <text x="34" y="148" fill="#0f172a" font-family="-apple-system,Segoe UI,sans-serif" font-size="16" font-weight="600">Primary: {html.escape(s['primary_archetype_label'])} ({s['total_agents_count']} agents / {s['repos_with_agents_count']} projects)</text>
  <text x="34" y="178" fill="#475569" font-family="-apple-system,Segoe UI,sans-serif" font-size="14">Overall Top {rel['overall_top_percent']}% · Archetype Top {rel['archetype_top_percent']}%</text>
  <g transform="translate(508, 48) scale(11)" shape-rendering="crispEdges">{mascot_inner}</g>
  <text x="608" y="198" text-anchor="end" fill="#64748b" font-family="-apple-system,Segoe UI,sans-serif" font-size="12">100% Local Audit · Zero Code Uploaded</text>
</svg>
"""
