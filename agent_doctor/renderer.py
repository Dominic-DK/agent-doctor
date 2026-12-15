"""Render v4.0 self-contained HTML dashboards (Full + NDA), Markdown report, and SVG share card."""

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


def _radar_svg(axes: dict[str, float]) -> str:
    cx, cy, r = 135, 130, 88
    n = len(AXIS_LABELS)
    grid_lines: list[str] = []
    for ring in (0.25, 0.5, 0.75, 1.0):
        pts = [
            f"{cx + r * ring * math.cos(-math.pi / 2 + 2 * math.pi * i / n):.1f},{cy + r * ring * math.sin(-math.pi / 2 + 2 * math.pi * i / n):.1f}"
            for i in range(n)
        ]
        grid_lines.append(f'<polygon points="{" ".join(pts)}" fill="none" stroke="#2d3748" stroke-width="1"/>')

    spokes, labels, data_pts = [], [], []
    for i, (key, label) in enumerate(AXIS_LABELS):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        spokes.append(f'<line x1="{cx}" y1="{cy}" x2="{cx + r * math.cos(ang):.1f}" y2="{cy + r * math.sin(ang):.1f}" stroke="#2d3748" stroke-width="1"/>')
        val = axes.get(key, 0.0)
        labels.append(
            f'<text x="{cx + (r + 24) * math.cos(ang):.1f}" y="{cy + (r + 18) * math.sin(ang):.1f}" text-anchor="middle" fill="#cbd5e1" font-size="11" font-weight="600">{html.escape(label)} ({val:.1f})</text>'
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
    s = audit["summary"]
    rel = s["relative"]
    mode_badge = "NDA 익명 모드 (사외 공유 가능)" if is_nda else "로컬 전체 모드 (개인 확인용)"
    badge_bg = "#065f46" if is_nda else "#1e3a8a"
    judge_badge = "에이전트 2차 의미 판정 완료" if s.get("judged_by_agent") else "오프라인 결정론 판정"

    kind_pills = "".join(
        f'<div class="kpi"><small>{html.escape(k["label"])}</small><strong>{k["count"]}개 <span style="font-size:0.82rem;color:#94a3b8;">(평균 {k["avg_score"]})</span></strong></div>'
        for k in s.get("kinds", [])
    )

    archetype_rows = []
    for a in s.get("archetypes", []):
        archetype_rows.append(
            f"""
            <div class="arch-row">
              <div class="arch-meta">
                <strong>{html.escape(a['label'])}</strong>
                <span>{a['count']}개 에이전트 · 평균 {a['avg_score']}점 (최고 {a['max_score']} / 최저 {a['min_score']})</span>
              </div>
              <div class="bar-bg"><div class="bar-fill" style="width:{min(100, int(a['avg_score']))}%"></div></div>
            </div>
            """
        )

    repo_groups = []
    for grp in audit.get("repos", []):
        agent_rows = []
        for ag in grp.get("agents", []):
            sc = ag["score"]
            checks_html = "".join(
                f'<li class="chk-{c["status"].lower().replace("/", "")}"><span>{html.escape(c["status"])}</span> {html.escape(c["label"])} — {html.escape(c["detail"])}</li>'
                for c in sc.get("checks", [])
            )
            path_line = "" if is_nda else f'<div class="ag-path">{html.escape(ag["rel_path"])}</div>'
            commits = ag.get("file_git", {}).get("commits", 0)
            agent_rows.append(
                f"""
                <details class="sub-agent">
                  <summary>
                    <div class="ag-head">
                      <div>
                        <span class="tier tier-{html.escape(sc['tier'])}">{html.escape(sc['tier'])}</span>
                        <strong>{html.escape(ag['agent_name'])}</strong>
                        <span class="tag">{html.escape(ag['kind_label'])}</span>
                        <span class="ag-type">{html.escape(ag['archetype_label'])}</span>
                      </div>
                      <div class="ag-score"><strong>{sc['total']}</strong><span>/100</span></div>
                    </div>
                    <p class="ag-purpose">{html.escape(ag.get('role_summary', ''))}</p>
                    {path_line}
                    <div class="ag-meta">
                      <span>상태: {html.escape(ag.get('usage_status', ''))}</span>
                      <span>규모: {ag.get('lines', 0)}줄</span>
                      <span>파일 커밋: {commits}회</span>
                      <span>테스트: {'있음' if ag.get('has_unit_test') else '없음'}</span>
                    </div>
                  </summary>
                  <ul class="chk-list">{checks_html}</ul>
                </details>
                """
            )

        kind_badges = "".join(f'<span class="tag">{html.escape(k)}: {v}</span>' for k, v in grp.get("kinds", {}).items())
        repo_groups.append(
            f"""
            <details class="repo-card" open>
              <summary class="repo-sum">
                <div>
                  <strong style="font-size:1.08rem;">{html.escape(grp['repo_name'])}</strong>
                  <span style="color:#38bdf8;margin-left:10px;font-weight:700;">에이전트 {grp['agent_count']}개</span>
                  <span style="margin-left:10px;">{kind_badges}</span>
                </div>
                <div style="color:#94a3b8;font-size:0.9rem;">평균 <strong style="color:#f8fafc;">{grp['avg_score']}</strong> · 최고 {grp['max_score']}</div>
              </summary>
              <div class="repo-body">{''.join(agent_rows)}</div>
            </details>
            """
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

    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>agent-doctor v4.0 — 개별 에이전트 바텀업 진단</title>
<style>
  :root {{ color-scheme: dark; --bg: #0b1120; --panel: #111827; --border: #1f2937; --text: #e5e7eb; --muted: #94a3b8; --accent: #38bdf8; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }}
  .wrap {{ max-width: 1100px; margin: 0 auto; padding: 32px 20px 64px; }}
  header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 26px; }}
  h1 {{ margin: 0; font-size: 1.7rem; }}
  .mode-badge {{ background: {badge_bg}; color: #f8fafc; padding: 6px 12px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; }}
  .hero {{ display: grid; grid-template-columns: 1.25fr 1fr; gap: 20px; margin-bottom: 22px; }}
  @media (max-width: 780px) {{ .hero {{ grid-template-columns: 1fr; }} }}
  .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 22px; margin-bottom: 20px; }}
  .score-big {{ font-size: 3.4rem; font-weight: 800; color: var(--accent); line-height: 1.05; }}
  .score-sub {{ color: var(--muted); font-size: 0.9rem; margin-top: 6px; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-top: 16px; }}
  .kpi {{ background: #0f172a; border: 1px solid var(--border); border-radius: 10px; padding: 12px; }}
  .kpi small {{ display: block; color: var(--muted); font-size: 0.78rem; }}
  .kpi strong {{ font-size: 1.15rem; }}
  .radar-wrap {{ display: flex; align-items: center; justify-content: center; }}
  h2 {{ font-size: 1.15rem; margin: 0 0 14px; }}
  .arch-row {{ margin-bottom: 11px; }}
  .arch-meta {{ display: flex; justify-content: space-between; font-size: 0.9rem; margin-bottom: 4px; }}
  .bar-bg {{ height: 9px; background: #1e293b; border-radius: 999px; overflow: hidden; }}
  .bar-fill {{ height: 100%; background: linear-gradient(90deg, #0284c7, #38bdf8); }}
  .repo-card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; margin-bottom: 14px; }}
  .repo-sum {{ cursor: pointer; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; list-style: none; }}
  .repo-body {{ margin-top: 14px; display: flex; flex-direction: column; gap: 10px; }}
  .sub-agent {{ background: #0f172a; border: 1px solid #1e293b; border-radius: 10px; padding: 12px 14px; }}
  .sub-agent summary {{ cursor: pointer; list-style: none; }}
  .ag-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .tier {{ display: inline-block; width: 24px; height: 24px; line-height: 24px; text-align: center; border-radius: 6px; font-weight: 800; margin-right: 6px; font-size: 0.82rem; }}
  .tier-S {{ background: #0284c7; color: #fff; }}
  .tier-A {{ background: #059669; color: #fff; }}
  .tier-B {{ background: #d97706; color: #fff; }}
  .tier-C {{ background: #dc2626; color: #fff; }}
  .tier-D {{ background: #4b5563; color: #fff; }}
  .tag {{ background: #1e293b; color: #93c5fd; padding: 2px 7px; border-radius: 6px; font-size: 0.74rem; margin-left: 6px; }}
  .ag-type {{ color: var(--accent); font-size: 0.82rem; margin-left: 6px; }}
  .ag-score strong {{ font-size: 1.2rem; }}
  .ag-purpose {{ margin: 6px 0 4px; color: #cbd5e1; font-size: 0.88rem; }}
  .ag-path {{ font-family: ui-monospace, SFMono-Regular, monospace; font-size: 0.76rem; color: #64748b; margin-bottom: 4px; }}
  .ag-meta {{ display: flex; flex-wrap: wrap; gap: 12px; color: var(--muted); font-size: 0.78rem; }}
  .chk-list {{ margin: 10px 0 2px; padding-left: 18px; font-size: 0.82rem; border-top: 1px solid #1e293b; padding-top: 8px; }}
  .chk-pass span {{ color: #34d399; font-weight: 700; margin-right: 5px; }}
  .chk-warn span {{ color: #fbbf24; font-weight: 700; margin-right: 5px; }}
  .chk-fail span {{ color: #f87171; font-weight: 700; margin-right: 5px; }}
  pre {{ background: #0f172a; padding: 14px; border-radius: 10px; overflow-x: auto; font-size: 0.82rem; border: 1px solid var(--border); }}
  button {{ background: #0284c7; color: #fff; border: 0; padding: 9px 14px; border-radius: 8px; font-weight: 600; cursor: pointer; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>agent-doctor v4.0 — 개별 에이전트 진단 대시보드</h1>
      <div class="score-sub">스캔 시각: {html.escape(audit['scanned_at'])} · {judge_badge}</div>
    </div>
    <span class="mode-badge">{mode_badge}</span>
  </header>

  <section class="hero">
    <div class="card" style="margin-bottom:0;">
      <div class="score-sub">바텀업 종합 절대점수 (Tier {html.escape(s['overall_tier'])})</div>
      <div class="score-big">{s['overall_score']}<span style="font-size:1.3rem;color:#94a3b8">/100</span></div>
      <div class="score-sub">
        주력 유형: <strong>{html.escape(s['primary_archetype_label'])}</strong> ·
        전체 상위 <strong>{rel['overall_top_percent']}%</strong> ·
        동일 유형 내 상위 <strong>{rel['archetype_top_percent']}%</strong>
      </div>
      <div class="kpi-grid">
        <div class="kpi"><small>식별된 개별 에이전트</small><strong>{s['total_agents_count']}개</strong></div>
        <div class="kpi"><small>에이전트 보유 프로젝트</small><strong>{s['repos_with_agents_count']}개</strong></div>
        <div class="kpi"><small>홈 하네스 보너스</small><strong>+{s['home_ecosystem_bonus']}점</strong></div>
      </div>
    </div>
    <div class="card radar-wrap" style="margin-bottom:0;">
      {_radar_svg(s['overall_axes'])}
    </div>
  </section>

  <section class="card">
    <h2>에이전트 형태(Kind)별 분포</h2>
    <div class="kpi-grid">{kind_pills}</div>
  </section>

  <section class="card">
    <h2>바텀업 유형(Archetype)별 집계</h2>
    {''.join(archetype_rows)}
  </section>

  <section>
    <h2>프로젝트별 개별 에이전트 목록 ({s['repos_with_agents_count']}개 프로젝트 · 총 {s['total_agents_count']}개 에이전트)</h2>
    {''.join(repo_groups)}
  </section>

  <section class="card">
    <h2>결과 점수 공개하기 (Opt-in, 선택 사항)</h2>
    <pre id="optin-json">{opt_in_payload}</pre>
    <button onclick="navigator.clipboard.writeText(document.getElementById('optin-json').textContent); this.textContent='익명 JSON 복사 완료!';">익명 점수 JSON 복사</button>
  </section>
</div>
</body>
</html>
"""


def render_report_md(audit: dict[str, Any]) -> str:
    s = audit["summary"]
    rel = s["relative"]
    lines = [
        "# agent-doctor v4.0 개별 에이전트 바텀업 리포트",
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
            role = ag.get("role_summary", "").replace("|", "/")[:65]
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
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="220" viewBox="0 0 640 220" role="img" aria-label="agent-doctor score card">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#172554"/>
    </linearGradient>
  </defs>
  <rect width="640" height="220" rx="16" fill="url(#bg)" stroke="#1e3a8a" stroke-width="2"/>
  <text x="32" y="42" fill="#38bdf8" font-family="-apple-system,Segoe UI,sans-serif" font-size="15" font-weight="700">AGENT-DOCTOR v4 · NDA VERIFIED PROFILE</text>
  <text x="32" y="108" fill="#f8fafc" font-family="-apple-system,Segoe UI,sans-serif" font-size="56" font-weight="800">{s['overall_score']}</text>
  <text x="160" y="108" fill="#94a3b8" font-family="-apple-system,Segoe UI,sans-serif" font-size="22" font-weight="600">/100 · Tier {html.escape(s['overall_tier'])}</text>
  <text x="32" y="146" fill="#e2e8f0" font-family="-apple-system,Segoe UI,sans-serif" font-size="16" font-weight="600">Primary: {html.escape(s['primary_archetype_label'])} ({s['total_agents_count']} agents / {s['repos_with_agents_count']} repos)</text>
  <text x="32" y="176" fill="#94a3b8" font-family="-apple-system,Segoe UI,sans-serif" font-size="14">Overall Top {rel['overall_top_percent']}% · Archetype Top {rel['archetype_top_percent']}%</text>
  <text x="608" y="196" text-anchor="end" fill="#64748b" font-family="-apple-system,Segoe UI,sans-serif" font-size="12">100% Local Audit · Zero Code Uploaded</text>
</svg>
"""
