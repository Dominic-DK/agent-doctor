"""Render self-contained HTML dashboards (Full + NDA), Markdown report, and SVG share card."""

from __future__ import annotations

import html
import json
import math
from typing import Any

AXIS_LABELS: list[tuple[str, str]] = [
    ("contract_determinism", "계약·결정성"),
    ("control_safety", "통제·안전"),
    ("observability_recovery", "관측·복구"),
    ("harness_modularity", "하네스 설계"),
    ("maturity_usage", "실사용·완성도"),
]


def _radar_svg(axes: dict[str, float]) -> str:
    cx, cy, r = 135, 130, 88
    n = len(AXIS_LABELS)
    grid_lines: list[str] = []
    for ring in (0.25, 0.5, 0.75, 1.0):
        pts = []
        for i in range(n):
            ang = -math.pi / 2 + 2 * math.pi * i / n
            pts.append(f"{cx + r * ring * math.cos(ang):.1f},{cy + r * ring * math.sin(ang):.1f}")
        grid_lines.append(f'<polygon points="{" ".join(pts)}" fill="none" stroke="#2d3748" stroke-width="1"/>')

    spokes = []
    labels = []
    data_pts = []
    for i, (key, label) in enumerate(AXIS_LABELS):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        x_end = cx + r * math.cos(ang)
        y_end = cy + r * math.sin(ang)
        spokes.append(f'<line x1="{cx}" y1="{cy}" x2="{x_end:.1f}" y2="{y_end:.1f}" stroke="#2d3748" stroke-width="1"/>')

        lx = cx + (r + 24) * math.cos(ang)
        ly = cy + (r + 18) * math.sin(ang)
        val = axes.get(key, 0.0)
        labels.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" fill="#cbd5e1" font-size="11" font-weight="600">{html.escape(label)} ({val:.1f})</text>'
        )

        ratio = max(0.0, min(1.0, val / 20.0))
        data_pts.append(f"{cx + r * ratio * math.cos(ang):.1f},{cy + r * ratio * math.sin(ang):.1f}")

    return (
        '<svg viewBox="0 0 270 265" width="270" height="265" role="img" aria-label="5-axis score radar">'
        + "".join(grid_lines)
        + "".join(spokes)
        + f'<polygon points="{" ".join(data_pts)}" fill="rgba(56,189,248,0.28)" stroke="#38bdf8" stroke-width="2.2"/>'
        + "".join(labels)
        + "</svg>"
    )


def render_dashboard_html(audit: dict[str, Any], is_nda: bool = False) -> str:
    """Render a zero-dependency self-contained HTML dashboard."""
    s = audit["summary"]
    rel = s["relative"]
    mode_badge = "NDA 익명 모드 (사외 공유 가능)" if is_nda else "로컬 전체 모드 (개인 확인용)"
    badge_bg = "#065f46" if is_nda else "#1e3a8a"
    seed_note = "시드 기준 분포" if rel.get("benchmark_is_seed", True) else f"실측 표본 N={rel.get('sample_size', 0)}"

    archetype_rows = []
    for a in s.get("archetypes", []):
        pct_width = min(100, int(a["avg_score"]))
        archetype_rows.append(
            f"""
            <div class="arch-row">
              <div class="arch-meta">
                <strong>{html.escape(a['label'])}</strong>
                <span>{a['count']}개 · 평균 {a['avg_score']}점 (최고 {a['max_score']} / 최저 {a['min_score']})</span>
              </div>
              <div class="bar-bg"><div class="bar-fill" style="width:{pct_width}%"></div></div>
            </div>
            """
        )

    agent_cards = []
    for ag in audit.get("agents", []):
        sc = ag["score"]
        caps_html = "".join(f'<span class="tag">{html.escape(c)}</span>' for c in ag.get("capabilities", []))
        checks_html = "".join(
            f'<li class="chk-{c["status"].lower().replace("/", "")}"><span>{html.escape(c["status"])}</span> {html.escape(c["label"])} — {html.escape(c["detail"])}</li>'
            for c in sc.get("checks", [])
        )
        recs_html = "".join(f"<li>{html.escape(r)}</li>" for r in sc.get("recommendations", []))
        commits = ag.get("commit_count", ag.get("git", {}).get("commit_count", 0))
        units = ag.get("agent_units", [])
        units_html = ""
        if units:
            u_items = "".join(
                f'<span class="tag" style="background:#0f2942;color:#7dd3fc;">{html.escape(u["unit_name"])} · {html.escape(u.get("kind_label", u.get("kind", "")))}</span>'
                for u in units[:8]
            )
            units_html = f'<div class="ag-meta" style="margin-bottom:6px;"><span>내부 에이전트 단위 ({len(units)}개):</span></div><div class="tags" style="margin-bottom:8px;">{u_items}</div>'

        ev_paths = ag.get("evidence_paths", [])
        ev_html = (
            f'<div class="ag-meta"><span>코드 근거: {html.escape(", ".join(ev_paths[:3]))}</span></div>'
            if (not is_nda and ev_paths)
            else ""
        )
        agent_cards.append(
            f"""
            <details class="agent-card">
              <summary>
                <div class="ag-head">
                  <div>
                    <span class="tier tier-{html.escape(sc['tier'])}">{html.escape(sc['tier'])}</span>
                    <strong class="ag-name">{html.escape(ag['name'])}</strong>
                    <span class="ag-type">{html.escape(ag['archetype_label'])}</span>
                  </div>
                  <div class="ag-score">
                    <strong>{sc['total']}</strong><span>/100</span>
                    <small>유형 내 상위 {sc.get('archetype_top_percent', 50)}%</small>
                  </div>
                </div>
                <p class="ag-purpose">{html.escape(ag.get('inferred_purpose', ''))}</p>
                {units_html}
                {ev_html}
                <div class="ag-meta">
                  <span>상태: {html.escape(ag.get('usage_status', ''))}</span>
                  <span>성숙도: {html.escape(ag.get('maturity_stage', ''))}</span>
                  <span>커밋: {commits}회</span>
                  <span>도메인: {html.escape(ag.get('purpose_domain', ''))}</span>
                </div>
                <div class="tags">{caps_html}</div>
              </summary>
              <div class="ag-body">
                <h4>진단 체크리스트</h4>
                <ul class="chk-list">{checks_html}</ul>
                {f'<h4>우선 개선 포인트</h4><ul class="rec-list">{recs_html}</ul>' if recs_html else ''}
              </div>
            </details>
            """
        )

    opt_in_payload = html.escape(
        json.dumps(
            {
                "overall_score": s["overall_score"],
                "overall_tier": s["overall_tier"],
                "primary_archetype": s["primary_archetype"],
                "agent_projects_count": s["agent_projects_count"],
                "overall_axes": s["overall_axes"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )

    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>agent-doctor — 에이전트 자가 진단 리포트</title>
<style>
  :root {{ color-scheme: dark; --bg: #0b1120; --panel: #111827; --border: #1f2937; --text: #e5e7eb; --muted: #94a3b8; --accent: #38bdf8; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }}
  .wrap {{ max-width: 1080px; margin: 0 auto; padding: 32px 20px 64px; }}
  header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 28px; }}
  h1 {{ margin: 0; font-size: 1.7rem; letter-spacing: -0.02em; }}
  .mode-badge {{ background: {badge_bg}; color: #f8fafc; padding: 6px 12px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; }}
  .hero {{ display: grid; grid-template-columns: 1.2fr 1fr; gap: 20px; margin-bottom: 24px; }}
  @media (max-width: 780px) {{ .hero {{ grid-template-columns: 1fr; }} }}
  .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 22px; }}
  .score-big {{ font-size: 3.4rem; font-weight: 800; color: var(--accent); line-height: 1.05; }}
  .score-sub {{ color: var(--muted); font-size: 0.92rem; margin-top: 6px; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-top: 18px; }}
  .kpi {{ background: #0f172a; border: 1px solid var(--border); border-radius: 10px; padding: 12px; }}
  .kpi small {{ display: block; color: var(--muted); font-size: 0.78rem; }}
  .kpi strong {{ font-size: 1.2rem; }}
  .radar-wrap {{ display: flex; flex-direction: column; align-items: center; justify-content: center; }}
  h2 {{ font-size: 1.15rem; margin: 0 0 14px; }}
  .arch-row {{ margin-bottom: 12px; }}
  .arch-meta {{ display: flex; justify-content: space-between; font-size: 0.9rem; margin-bottom: 5px; }}
  .bar-bg {{ height: 9px; background: #1e293b; border-radius: 999px; overflow: hidden; }}
  .bar-fill {{ height: 100%; background: linear-gradient(90deg, #0284c7, #38bdf8); }}
  .agent-card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; margin-bottom: 12px; }}
  .agent-card summary {{ cursor: pointer; list-style: none; }}
  .ag-head {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }}
  .tier {{ display: inline-block; width: 26px; height: 26px; line-height: 26px; text-align: center; border-radius: 6px; font-weight: 800; margin-right: 8px; font-size: 0.85rem; }}
  .tier-S {{ background: #0284c7; color: #fff; }}
  .tier-A {{ background: #059669; color: #fff; }}
  .tier-B {{ background: #d97706; color: #fff; }}
  .tier-C {{ background: #dc2626; color: #fff; }}
  .tier-D {{ background: #4b5563; color: #fff; }}
  .ag-type {{ color: var(--accent); font-size: 0.84rem; margin-left: 8px; }}
  .ag-score strong {{ font-size: 1.35rem; }}
  .ag-score small {{ display: block; color: var(--muted); font-size: 0.76rem; text-align: right; }}
  .ag-purpose {{ margin: 8px 0; color: #cbd5e1; font-size: 0.92rem; }}
  .ag-meta {{ display: flex; flex-wrap: wrap; gap: 14px; color: var(--muted); font-size: 0.82rem; margin-bottom: 8px; }}
  .tags {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .tag {{ background: #1e293b; color: #93c5fd; padding: 2px 8px; border-radius: 6px; font-size: 0.75rem; }}
  .ag-body {{ margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--border); }}
  .chk-list, .rec-list {{ margin: 6px 0 12px; padding-left: 18px; font-size: 0.86rem; }}
  .chk-list li {{ margin-bottom: 4px; }}
  .chk-pass span {{ color: #34d399; font-weight: 700; margin-right: 6px; }}
  .chk-warn span {{ color: #fbbf24; font-weight: 700; margin-right: 6px; }}
  .chk-fail span {{ color: #f87171; font-weight: 700; margin-right: 6px; }}
  .chk-na span {{ color: #94a3b8; font-weight: 700; margin-right: 6px; }}
  .share-box {{ margin-top: 28px; }}
  pre {{ background: #0f172a; padding: 14px; border-radius: 10px; overflow-x: auto; font-size: 0.82rem; border: 1px solid var(--border); }}
  button {{ background: #0284c7; color: #fff; border: 0; padding: 9px 14px; border-radius: 8px; font-weight: 600; cursor: pointer; }}
  button:hover {{ background: #0369a1; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>agent-doctor 진단 대시보드</h1>
      <div class="score-sub">스캔 시각: {html.escape(audit['scanned_at'])} · 기준 분포: {html.escape(seed_note)}</div>
    </div>
    <span class="mode-badge">{mode_badge}</span>
  </header>

  <section class="hero">
    <div class="card">
      <div class="score-sub">바텀업 종합 절대점수 (Tier {html.escape(s['overall_tier'])})</div>
      <div class="score-big">{s['overall_score']}<span style="font-size:1.3rem;color:#94a3b8">/100</span></div>
      <div class="score-sub">
        주력 유형: <strong>{html.escape(s['primary_archetype_label'])}</strong> ·
        전체 상위 <strong>{rel['overall_top_percent']}%</strong> ·
        동일 유형 내 상위 <strong>{rel['archetype_top_percent']}%</strong>
      </div>
      <div class="kpi-grid">
        <div class="kpi"><small>에이전트 보유 레포</small><strong>{s['agent_projects_count']}개</strong></div>
        <div class="kpi"><small>내부 에이전트 단위</small><strong>{s.get('total_agent_units', s['agent_projects_count'])}개</strong></div>
        <div class="kpi"><small>홈 하네스 보너스</small><strong>+{s['home_ecosystem_bonus']}점</strong></div>
      </div>
    </div>
    <div class="card radar-wrap">
      {_radar_svg(s['overall_axes'])}
    </div>
  </section>

  <section class="card" style="margin-bottom:24px;">
    <h2>바텀업 유형(Archetype)별 집계</h2>
    {''.join(archetype_rows) if archetype_rows else '<p class="score-sub">식별된 에이전트가 없습니다.</p>'}
  </section>

  <section>
    <h2>개별 에이전트 상세 분석 (클릭하여 체크리스트 펼치기)</h2>
    {''.join(agent_cards) if agent_cards else '<p class="score-sub">식별된 에이전트가 없습니다.</p>'}
  </section>

  <section class="card share-box">
    <h2>결과 점수 공개하기 (Opt-in, 선택 사항)</h2>
    <p class="score-sub">
      기본적으로 모든 분석은 로컬에서만 완료됩니다. 상대점수 리더보드에 참여하고 싶을 때만 아래 익명 숫자 페이로드(경로·레포명·코드 미포함)를 복사해 프로젝트 GitHub Pages에 제출하세요.
    </p>
    <pre id="optin-json">{opt_in_payload}</pre>
    <button onclick="navigator.clipboard.writeText(document.getElementById('optin-json').textContent); this.textContent='익명 JSON 복사 완료!';">익명 점수 JSON 복사</button>
  </section>
</div>
</body>
</html>
"""


def render_report_md(audit: dict[str, Any]) -> str:
    """Render a clean Korean Markdown bottom-up report."""
    s = audit["summary"]
    rel = s["relative"]
    lines = [
        "# agent-doctor 바텀업 진단 리포트",
        "",
        f"- 스캔 시각: `{audit['scanned_at']}`",
        f"- 스캔 장비: {', '.join(m.get('label', 'unknown') for m in audit.get('machines', [audit.get('machine', {})]))}",
        f"- 에이전트 보유 레포: **{s['agent_projects_count']}개** · 내부 식별 에이전트 단위: **{s.get('total_agent_units', s['agent_projects_count'])}개**",
        f"- 종합 절대점수: **{s['overall_score']} / 100 (Tier {s['overall_tier']})** (홈 하네스 보너스 +{s['home_ecosystem_bonus']})",
        f"- 상대점수: 전체 **상위 {rel['overall_top_percent']}%** / 주력 유형({s['primary_archetype_label']}) 내 **상위 {rel['archetype_top_percent']}%**",
        "",
        "## 1. 5축 평균 점수",
        "",
        "| 축 | 점수 (20점 만점) |",
        "| --- | ---: |",
    ]
    for key, label in AXIS_LABELS:
        lines.append(f"| {label} | {s['overall_axes'].get(key, 0.0)} |")

    lines.extend(["", "## 2. 바텀업 유형(Archetype)별 집계", "", "| 유형 | 개수 | 평균 점수 | 최고 | 최저 | 포함 에이전트 |", "| --- | ---: | ---: | ---: | ---: | --- |"])
    for a in s.get("archetypes", []):
        names = ", ".join(f"{x['name']}({x['score']})" for x in a["agents"])
        lines.append(f"| {a['label']} | {a['count']} | {a['avg_score']} | {a['max_score']} | {a['min_score']} | {names} |")

    lines.extend(["", "## 3. 프로젝트별 내부 에이전트 전수조사 목록", "", "| 프로젝트(레포) | 내부 식별 에이전트 단위 | 유형 | 점수 | 등급 | 상태 | 추정 목적 |", "| --- | --- | --- | ---: | :---: | --- | --- |"])
    for ag in audit.get("agents", []):
        purpose = ag.get("inferred_purpose", "").replace("|", "/")[:65]
        units = ag.get("agent_units", [])
        unit_str = ", ".join(f"`{u['unit_name']}`({u.get('kind_label', u['kind'])})" for u in units[:4])
        if len(units) > 4:
            unit_str += f" 외 {len(units) - 4}개"
        lines.append(
            f"| {ag['name']} | {unit_str or '-'} | {ag['archetype_label']} | {ag['score']['total']} | {ag['score']['tier']} | {ag['usage_status']} | {purpose} |"
        )

    if audit.get("home_ecosystem"):
        he = audit["home_ecosystem"]
        lines.extend(
            [
                "",
                "## 4. 전역 홈 에이전트 생태계",
                "",
                f"- 감지된 생태계: {', '.join(he.get('present_ecosystems', []))}",
                f"- 전역 스킬: {he.get('skills_count', 0)}개 · 훅: {he.get('hooks_count', 0)}개 · MCP 설정: {he.get('mcp_configs', 0)}개 · 세션 로그: {he.get('session_logs_count', 0)}개",
            ]
        )

    return "\n".join(lines) + "\n"


def render_share_card_svg(nda_audit: dict[str, Any]) -> str:
    """Render an NDA-safe SVG share card for GitHub README or social sharing."""
    s = nda_audit["summary"]
    rel = s["relative"]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="220" viewBox="0 0 640 220" role="img" aria-label="agent-doctor score card">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#172554"/>
    </linearGradient>
  </defs>
  <rect width="640" height="220" rx="16" fill="url(#bg)" stroke="#1e3a8a" stroke-width="2"/>
  <text x="32" y="42" fill="#38bdf8" font-family="-apple-system,Segoe UI,sans-serif" font-size="15" font-weight="700">AGENT-DOCTOR · NDA VERIFIED PROFILE</text>
  <text x="32" y="108" fill="#f8fafc" font-family="-apple-system,Segoe UI,sans-serif" font-size="56" font-weight="800">{s['overall_score']}</text>
  <text x="160" y="108" fill="#94a3b8" font-family="-apple-system,Segoe UI,sans-serif" font-size="22" font-weight="600">/100 · Tier {html.escape(s['overall_tier'])}</text>
  <text x="32" y="146" fill="#e2e8f0" font-family="-apple-system,Segoe UI,sans-serif" font-size="16" font-weight="600">Primary: {html.escape(s['primary_archetype_label'])} ({s['agent_projects_count']} agents)</text>
  <text x="32" y="176" fill="#94a3b8" font-family="-apple-system,Segoe UI,sans-serif" font-size="14">Overall Top {rel['overall_top_percent']}% · Archetype Top {rel['archetype_top_percent']}%</text>
  <text x="608" y="196" text-anchor="end" fill="#64748b" font-family="-apple-system,Segoe UI,sans-serif" font-size="12">100% Local Audit · Zero Code Uploaded</text>
</svg>
"""
