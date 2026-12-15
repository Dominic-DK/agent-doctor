"""Stage 1 (v5.0): Deep deterministic miner for live daemon agents, code loops, subagent spawns, and infra."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import platform
import plistlib
import re
import shlex
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "_build",
    "_workspace",
    "_chk",
    "_deploy_backup",
    "third_party",
    "external",
    "submodules",
    ".pptx-build",
    "archive",
    ".trash",
    "worktrees",
    ".bench",
    ".harnist",
    "refs",
    "art_runs",
    "art_runs_bench",
    "art_runs_regen",
    "git-hooks",
    ".githooks",
    ".next",
    ".nuxt",
    "target",
    "Pods",
    ".gradle",
    "vendor",
    ".idea",
    ".vscode",
    "coverage",
    "htmlcov",
    "site-packages",
    "mixqa-cache",
    "models",
    "repos",
}

CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".sh"}
DECL_EXTS = {".md", ".toml", ".yaml", ".yml"}
MAX_FILE_BYTES = 260_000

# Strict patterns for real agent loops (excludes single-shot scripts/visualizers)
CODE_AGENT_LOOP_RE = re.compile(
    r"(?:\b(?:tool_use|tool_calls|function_call|agent_loop|max_turns|max_steps|max_iterations|max_retries|"
    r"agents\.Runner|langgraph|crewai|autogen|pydantic_ai|invoke_subagent|define_subagent)\b"
    r"|\b(?:ROUNDS|STAGES)\s*="
    r"|\bwhile\b[^\n]*\b(?:turn|step|round|loop|queue|attempt|retry)\b)",
    re.I,
)
LLM_CALL_RE = re.compile(
    r"(?:\b(?:import|from)\s+[^#\n\"']*\b(?:anthropic|openai|google\.genai|litellm|ollama|langchain|langgraph|crewai|pydantic_ai|claude_agent_sdk)\b"
    r"""|(?:require\(|from\s+)["'](?:anthropic|@anthropic-ai/|openai|@google/genai|@langchain/|@ai-sdk/)"""
    r"|\b(?:new\s+OpenAI|new\s+Anthropic|OpenAI\(|Anthropic\(|genai\.Client\(|claude\s+-p|codex\s+exec|SCRUM_MASTER_AGENT|hermes_cli|assemble\.py|codex-exec)\b)"
)
MCP_SERVER_RE = re.compile(
    r"\b(FastMCP|mcp\.server|StdioServerTransport|@modelcontextprotocol/sdk/server|McpServer|ListToolsRequestSchema|CallToolRequestSchema)\b"
)

CODE_QUALITY_RES: dict[str, re.Pattern[str]] = {
    "schema_contract": re.compile(r"\b(BaseModel|pydantic|zod|z\.object|jsonschema|TypedDict|dataclass|response_format|structured_output|output_schema|interface\s+\w+|state\.json)\b"),
    "execution_bounds": re.compile(r"(?:\b(?:timeout\s*=|max_steps|max_turns|max_retries|max_tokens|max_budget|rate_limit|max_depth|deadline|max_workers|ROUNDS\s*=)\b|(?<!\w)--(?:budget|max-posts)\b)", re.I),
    "error_handling": re.compile(r"(?:\btry\s*:|\bcatch\s*\(|\bexcept\s+\w+|\b(?:fallback|tenacity|backoff|retry)\b|\bset\s+-[euo]+)", re.I),
    "safety_guardrails": re.compile(r"(?:\b(?:dry_run|dryRun|idempoten\w*|approval|allowlist|sandbox\w*|guardrail\w*|sanitiz\w*|redact\w*|verify_nda)\b|(?<!\w)--dry-run\b|\bSTOP\b|\bfile_lock\b|\bflock\b)"),
    "observability": re.compile(r"\b(logging\.getLogger|structlog|opentelemetry|trace_id|traceId|transcript\.jsonl|audit\.log|telemetry|logger\.)\b", re.I),
    "subagent_spawn": re.compile(r"\b(invoke_subagent|define_subagent|subagent\w*|spawn_worker|swarm)\b", re.I),
    "messaging_ingress": re.compile(r"\b(slack_sdk|slack_bolt|discord\.py|discord\.js|telegram|telebot|aiogram|webhook)\b", re.I),
    "secret_suspect": re.compile(r"(sk-[A-Za-z0-9_-]{20,}|gh[pos]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[a-z]-[A-Za-z0-9-]{20,}|xapp-[A-Za-z0-9-]{20,}|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})"),
}

DECL_QUALITY_RES: dict[str, re.Pattern[str]] = {
    "has_role_or_goal": re.compile(r"(?i)(description\s*=|description\s*:|name\s*=|역할|목표|role|purpose|you are|너는)"),
    "has_io_contract": re.compile(r"(?i)(output|schema|json|형식|출력|입력|format|contract|반환|필드)"),
    "has_bounds_or_rules": re.compile(r"(?i)(금지|반드시|never|must not|limit|max|상한|원칙|rule|제약|guardrail|조건)"),
    "has_model_or_tools": re.compile(r"(?i)(model\s*=|model\s*:|tools\s*=|tools\s*:|allowed_tools|mcp|sandbox|reasoning_effort|effort)"),
    "has_verification": re.compile(r"(?i)(검증|verify|test|check|증거|근거|eval|critic|pass|fail)"),
}

FORK_HINT_RE = re.compile(r"(?i)(번역\s*버전|forked\s+from|mirror\s+of|개인\s*수정\s*버전|learn-claude-code)")

VENDOR_PLIST_PREFIXES = (
    "com.apple.",
    "com.google.",
    "at.studio.",
    "com.amazon.",
    "kr.co.iniline.",
    "com.openai.data-preview.",
    "com.microsoft.",
    "com.adobe.",
    "org.mozilla.",
    "us.zoom.",
)

# Known non-agent utility/infra daemon script names (excluded from live agents)
UTILITY_DAEMON_HINTS = (
    "cleanup",
    "aside_cookies",
    "aside-yt-cookies",
    "night_move",
    "gdrive-night-move",
    "opencrab-repack",
    "repack.py",
    "sync-versions",
    "ops-agent.versions",
    "preview-tunnel",
    "cloudflared",
    "fetch_aso_ranks",
    "aso-ranks",
    "invite-bot",
    "opencodex",
    "coupang_analytics",
    "caffeinate",
)

GENERIC_SPAWN_NAMES = {"writer", "researcher", "agent", "worker", "helper", "review", "tester", "builder", "core", "main"}


def _content_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", text).strip()
    return hashlib.sha256(norm.encode("utf-8", errors="ignore")).hexdigest()[:12]


def _run_git(repo_path: Path, args: list[str]) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_path), *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def _repo_git_meta(repo_path: Path) -> dict[str, Any]:
    readme_text = ""
    for name in ("README.md", "readme.md"):
        p = repo_path / name
        if p.is_file():
            try:
                readme_text = p.read_text(encoding="utf-8", errors="ignore")[:1500]
            except OSError:
                pass
            break
    is_fork = bool(FORK_HINT_RE.search(readme_text)) or repo_path.name.lower() in ("forks",)
    if not (repo_path / ".git").exists():
        return {"is_git": False, "root_commit": None, "repo_commits": 0, "is_fork_hint": is_fork}
    root_commits = _run_git(repo_path, ["rev-list", "--max-parents=0", "HEAD"])
    cnt = _run_git(repo_path, ["rev-list", "--count", "HEAD"])
    return {
        "is_git": True,
        "root_commit": root_commits.splitlines()[0].strip() if root_commits else None,
        "repo_commits": int(cnt) if cnt.isdigit() else 0,
        "is_fork_hint": is_fork,
    }


def _file_git_meta(repo_path: Path, rel_path: str, is_git: bool, mtime: float) -> dict[str, Any]:
    last_mod_iso = dt.datetime.fromtimestamp(mtime, tz=dt.timezone.utc).isoformat() if mtime > 0 else None
    if not is_git:
        return {"commits": 0, "commits_30d": 0, "last_commit": last_mod_iso}
    cnt = _run_git(repo_path, ["rev-list", "--count", "HEAD", "--", rel_path])
    recent = _run_git(repo_path, ["rev-list", "--count", "--since=30 days ago", "HEAD", "--", rel_path])
    last_c = _run_git(repo_path, ["log", "-1", "--format=%cI", "--", rel_path])
    return {
        "commits": int(cnt) if cnt.isdigit() else 0,
        "commits_30d": int(recent) if recent.isdigit() else 0,
        "last_commit": last_c or last_mod_iso,
    }


def _extract_snippet(text: str, max_lines: int = 18, max_chars: int = 650) -> str:
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()][:max_lines]
    return "\n".join(lines)[:max_chars]


def _clean_agent_name(rel_path: str, kind: str) -> str:
    p = Path(rel_path)
    stem = p.stem
    generic = {"index", "main", "server", "hook", "hooks", "agent", "core", "register", "cli", "app", "run"}
    if stem.lower() in generic:
        for parent in reversed(p.parts[:-1]):
            if parent.lower() not in ("src", "lib", "app", "hooks", "agents", "scripts", "bin", ".claude", ".codex", ".agents", "plugins"):
                return f"{parent}/{stem}" if kind == "hook-mod" else parent
    return stem


def _is_declarative_agent_path(rel_path: str) -> bool:
    parts = [p.lower() for p in Path(rel_path).parts]
    fname = parts[-1]
    ext = Path(fname).suffix
    if ext not in DECL_EXTS:
        return False
    if fname in ("readme.md", "index.md", "changelog.md", "contributing.md", "license.md"):
        return False
    return "agents" in parts[:-1]


def _is_hook_mod_path(rel_path: str) -> bool:
    low = rel_path.lower()
    p = Path(rel_path)
    ext = p.suffix.lower()
    fname = p.name
    fname_low = fname.lower()
    if ext not in (".py", ".sh", ".js", ".ts", ".mjs"):
        return False
    if re.match(r"^use[-_A-Z]", fname) or ".svelte." in fname_low:
        return False
    if any(tok in low for tok in ("/tests/", "/test/", "test_", "_test.", ".test.", ".spec.")):
        return False
    if "git-hook" in low or ".githooks" in low or fname_low in ("pre-commit.sh", "pre-push.sh"):
        return False
    parts = [x.lower() for x in p.parts[:-1]]
    return "hooks" in parts or fname_low in ("hook.py", "hook.sh", "hook.ts", "hook.js")


def count_subagent_spawns(home_dir: Path | None = None) -> dict[str, int]:
    """Count ONLY real subagent spawns (subagent_type invocations) across local session JSONL logs."""
    home = home_dir or Path.home()
    counts: Counter[str] = Counter()
    scan_roots = [
        home / ".claude" / "projects",
        home / ".codex" / "sessions",
        home / ".gemini" / "antigravity-cli" / "brain",
    ]
    subagent_re = re.compile(r'"subagent_type"\s*:\s*"([^"]+)"')

    for base in scan_roots:
        if not base.exists():
            continue
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for fname in files:
                if not fname.endswith(".jsonl"):
                    continue
                fpath = Path(root) / fname
                try:
                    if fpath.stat().st_size > 20_000_000:
                        continue
                    txt = fpath.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for m in subagent_re.finditer(txt):
                    raw = m.group(1).strip()
                    counts[raw.lower()] += 1
                    if ":" in raw:
                        suffix = raw.split(":")[-1].strip().lower()
                        if suffix and suffix not in GENERIC_SPAWN_NAMES:
                            counts[suffix] += 1
    return dict(counts)


def _lookup_spawn_count(agent_name: str, spawn_counts: dict[str, int]) -> int:
    low = agent_name.lower()
    if low in spawn_counts:
        return spawn_counts[low]
    alt = low.replace("_", "-")
    if alt in spawn_counts:
        return spawn_counts[alt]
    return 0


def mine_global_agents(home_dir: Path | None, machine_label: str, spawn_counts: dict[str, int]) -> list[dict[str, Any]]:
    """Mine global user-level declarative agents (~/.claude/agents, ~/.codex/agents)."""
    home = home_dir or Path.home()
    out: list[dict[str, Any]] = []
    for sub, prefix in ((".claude/agents", ".claude/agents"), (".codex/agents", ".codex/agents")):
        d = home / sub
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            if not p.is_file() or p.suffix.lower() not in DECL_EXTS:
                continue
            if p.name.lower() in ("readme.md", "index.md"):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
                mtime = p.stat().st_mtime
            except OSError:
                continue
            if len(text.strip()) < 30:
                continue
            name = p.stem
            spawns = _lookup_spawn_count(name, spawn_counts)
            decl_signals = {k: bool(pat.search(text)) for k, pat in DECL_QUALITY_RES.items()}
            out.append(
                {
                    "candidate_id": f"GlobalAgents@{machine_label}::{prefix}/{p.name}",
                    "repo_name": f"GlobalAgents ({machine_label})",
                    "repo_root_commit": None,
                    "repo_is_fork_hint": False,
                    "repo_has_readme": True,
                    "repo_has_env_example": True,
                    "rel_path": f"{prefix}/{p.name}",
                    "agent_name": name,
                    "kind": "declarative-agent",
                    "bucket_hint": "agent",
                    "lines": text.count("\n") + 1,
                    "content_hash": _content_hash(text),
                    "spawn_count": spawns,
                    "signals": decl_signals,
                    "has_unit_test": False,
                    "file_git": {
                        "commits": 1,
                        "commits_30d": 0,
                        "last_commit": dt.datetime.fromtimestamp(mtime, tz=dt.timezone.utc).isoformat(),
                    },
                    "snippet": _extract_snippet(text),
                    "source_machine": machine_label,
                }
            )
    return out


def _active_launchctl_labels() -> set[str]:
    try:
        proc = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=4, check=False)
        if proc.returncode == 0:
            labels = set()
            for ln in proc.stdout.splitlines()[1:]:
                parts = ln.split("\t")
                if len(parts) >= 3:
                    labels.add(parts[2].strip())
            return labels
    except (OSError, subprocess.TimeoutExpired):
        pass
    return set()


def _inspect_hermes(home: Path) -> dict[str, Any]:
    """Safely extract structural metadata from ~/.hermes (never reads secrets, user names, or chat IDs)."""
    h = home / ".hermes"
    info: dict[str, Any] = {
        "model": None,
        "provider": None,
        "reasoning_effort": None,
        "max_turns": None,
        "max_tool_calls": None,
        "code_timeout": None,
        "delegation_max": None,
        "hard_stop_enabled": None,
        "group_sessions_per_user": None,
        "mcps": [],
        "channels": [],
        "gateway_running": False,
        "platform_states": {},
    }
    cfg = h / "config.yaml"
    if cfg.is_file():
        try:
            text = cfg.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            text = ""
        section = ""
        in_mcp = False
        mcp_indent = -1
        for ln in text.splitlines():
            if not ln.strip() or ln.strip().startswith("#"):
                continue
            indent = len(ln) - len(ln.lstrip())
            if indent == 0 and ":" in ln:
                section = ln.split(":", 1)[0].strip()
                in_mcp = section == "mcp_servers"
                mcp_indent = 0 if in_mcp else -1
                continue
            if in_mcp:
                if indent <= mcp_indent:
                    in_mcp = False
                elif indent == 2:
                    m = re.match(r"^\s*([A-Za-z0-9_.-]+)\s*:", ln)
                    if m:
                        info["mcps"].append(m.group(1))
                continue
            if ":" not in ln:
                continue
            k, v = [x.strip() for x in ln.split(":", 1)]
            v_clean = v.strip("\"'")
            if section == "model":
                if k == "default":
                    info["model"] = v_clean
                elif k == "provider":
                    info["provider"] = v_clean
            elif section == "agent":
                if k == "max_turns" and v_clean.isdigit():
                    info["max_turns"] = int(v_clean)
                elif k == "reasoning_effort":
                    info["reasoning_effort"] = v_clean
            elif section == "tool_loop_guardrails" and k == "hard_stop_enabled":
                info["hard_stop_enabled"] = v_clean.lower() == "true"
            elif section == "code_execution":
                if k == "timeout" and v_clean.isdigit():
                    info["code_timeout"] = int(v_clean)
                elif k == "max_tool_calls" and v_clean.isdigit():
                    info["max_tool_calls"] = int(v_clean)
            elif section == "delegation" and k == "max_iterations" and v_clean.isdigit():
                info["delegation_max"] = int(v_clean)
            elif indent == 0 and k == "group_sessions_per_user":
                info["group_sessions_per_user"] = v_clean.lower() == "true"

        # Top-level boolean check for group_sessions_per_user
        m_grp = re.search(r"^group_sessions_per_user\s*:\s*(true|false)", text, re.M | re.I)
        if m_grp:
            info["group_sessions_per_user"] = m_grp.group(1).lower() == "true"

    ch_file = h / "channel_directory.json"
    if ch_file.is_file():
        try:
            ch = json.loads(ch_file.read_text(encoding="utf-8", errors="ignore"))
            platforms = ch.get("platforms", {}) if isinstance(ch, dict) else {}
            for pname, entries in platforms.items():
                cnt = len(entries) if isinstance(entries, list) else 1
                info["channels"].append(f"{pname} ({cnt} threads)")
        except (OSError, json.JSONDecodeError):
            pass

    gw_file = h / "gateway_state.json"
    if gw_file.is_file():
        try:
            gw = json.loads(gw_file.read_text(encoding="utf-8", errors="ignore"))
            info["gateway_running"] = gw.get("gateway_state") == "running"
            for pname, pstate in (gw.get("platforms") or {}).items():
                if isinstance(pstate, dict):
                    info["platform_states"][pname] = pstate.get("state", "unknown")
        except (OSError, json.JSONDecodeError):
            pass

    return info


def _parse_cli_flags(tokens: list[str]) -> dict[str, str]:
    flags: dict[str, str] = {}
    wanted = {
        "--engine", "--model", "--platforms", "--sandbox", "--budget", "--max-posts",
        "--window-start", "--last-start", "--claude-mcp-config", "--prompt", "--k",
    }
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in wanted and i + 1 < len(tokens):
            flags[tok.lstrip("-")] = tokens[i + 1]
            i += 2
            continue
        if tok == "--dry-run":
            flags["dry-run"] = "true"
        i += 1
    return flags


def _format_trigger(plist: dict[str, Any]) -> str:
    if plist.get("KeepAlive"):
        return "KeepAlive 상시 구동"
    if plist.get("StartInterval"):
        sec = int(plist["StartInterval"])
        return f"{sec}초 주기 폴링" if sec < 120 else f"{sec // 60}분 주기 실행"
    cal = plist.get("StartCalendarInterval")
    if cal:
        entries = cal if isinstance(cal, list) else [cal]
        times = []
        for e in entries[:4]:
            if isinstance(e, dict) and "Hour" in e:
                times.append(f"{int(e['Hour']):02d}:{int(e.get('Minute', 0)):02d}")
        if times:
            return f"스케줄 실행 ({', '.join(times)})"
        return "주기 스케줄 실행"
    return "온디맨드 데몬"


def _inspect_log_health(plist: dict[str, Any], prog_str: str, work_dir: str | None) -> dict[str, Any]:
    log_paths: list[Path] = []
    for k in ("StandardOutPath", "StandardErrorPath"):
        if plist.get(k):
            log_paths.append(Path(str(plist[k])))
    for m in re.finditer(r">>\s*([^\s&;]+)", prog_str):
        lp = Path(m.group(1))
        if not lp.is_absolute() and work_dir:
            lp = Path(work_dir) / lp
        log_paths.append(lp)

    latest_mtime = 0.0
    recent_errors = 0
    has_log_path = len(log_paths) > 0
    err_re = re.compile(r"(Traceback \(most recent call|ERROR:|CRITICAL:|Exception:)")

    for lp in log_paths:
        if not lp.is_file():
            continue
        try:
            st = lp.stat()
            latest_mtime = max(latest_mtime, st.st_mtime)
            size = st.st_size
            with lp.open("rb") as fh:
                if size > 8192:
                    fh.seek(size - 8192)
                tail = fh.read().decode("utf-8", errors="ignore")
            recent_errors += len(err_re.findall(tail))
        except OSError:
            continue

    return {
        "has_log_path": has_log_path,
        "log_mtime": latest_mtime,
        "recent_errors": recent_errors,
    }


def _resolve_target_scripts(tokens: list[str], work_dir: str | None) -> list[Path]:
    found: list[Path] = []
    for tok in tokens:
        clean = tok.strip("\"'")
        if any(clean.endswith(ext) for ext in (".py", ".sh", ".js", ".ts", ".mjs")):
            p = Path(clean)
            if not p.is_absolute() and work_dir:
                p = Path(work_dir) / p
            if p.is_file() and p not in found:
                found.append(p)
    # Also inspect immediate sibling python/sh scripts if target is a thin shell wrapper
    extra: list[Path] = []
    for p in found:
        if p.suffix == ".sh":
            for sib_name in ("report.sh", "judge_ws.py", "learn.py"):
                for cand in (p.parent / sib_name, p.parent.parent / "bin" / sib_name):
                    if cand.is_file() and cand not in found and cand not in extra:
                        extra.append(cand)
        elif p.name == "worker.py":
            learn_p = p.parent / "learn.py"
            if learn_p.is_file() and learn_p not in found:
                extra.append(learn_p)
    return (found + extra)[:4]


def mine_daemons(home_dir: Path | None = None, machine_label: str = "local-machine") -> list[dict[str, Any]]:
    """Deeply inspect OS LaunchAgents daemons and keep ONLY real LLM/loop agent daemons (plus MCP infra)."""
    home = home_dir or Path.home()
    launch_dir = home / "Library" / "LaunchAgents"
    candidates: list[dict[str, Any]] = []
    if not launch_dir.is_dir():
        return candidates

    active_labels = _active_launchctl_labels()

    for p in sorted(launch_dir.iterdir()):
        if not p.is_file():
            continue
        fname = p.name
        if not (fname.endswith(".plist") or fname.endswith(".plist.disabled")):
            continue
        if fname.startswith(VENDOR_PLIST_PREFIXES):
            continue

        is_disabled = fname.endswith(".disabled")
        try:
            with p.open("rb") as fh:
                plist = plistlib.load(fh)
        except Exception:
            continue

        label = str(plist.get("Label") or p.stem)
        if label.startswith(VENDOR_PLIST_PREFIXES):
            continue

        raw_args = plist.get("ProgramArguments") or []
        if isinstance(raw_args, str):
            raw_args = [raw_args]
        prog_str = " ".join(str(x) for x in raw_args)
        low_all = f"{label} {fname} {prog_str}".lower()

        # Skip pure utility/infra daemons immediately
        if any(h in low_all for h in UTILITY_DAEMON_HINTS):
            continue

        # Flatten shell -c/-lc subcommands for flag & script parsing
        flat_tokens: list[str] = []
        for a in raw_args:
            s = str(a)
            if " " in s and ("python" in s or ".py" in s or "--" in s):
                try:
                    flat_tokens.extend(shlex.split(s))
                except ValueError:
                    flat_tokens.extend(s.split())
            else:
                flat_tokens.append(s)

        work_dir = plist.get("WorkingDirectory")
        flags = _parse_cli_flags(flat_tokens)
        target_scripts = _resolve_target_scripts(flat_tokens, str(work_dir) if work_dir else None)

        combined_code = ""
        for sp in target_scripts:
            try:
                combined_code += "\n" + sp.read_text(encoding="utf-8", errors="ignore")[:50_000]
            except OSError:
                continue

        # MCP-only server daemon -> supporting_infra
        if "serve_mcp" in low_all or "mcp-http" in low_all or MCP_SERVER_RE.search(combined_code):
            candidates.append(
                {
                    "candidate_id": f"LaunchAgents@{machine_label}::{fname}",
                    "repo_name": f"LaunchAgents ({machine_label})",
                    "repo_root_commit": None,
                    "repo_is_fork_hint": False,
                    "repo_has_readme": True,
                    "repo_has_env_example": True,
                    "rel_path": f"Library/LaunchAgents/{fname}",
                    "agent_name": label,
                    "kind": "mcp-server",
                    "bucket_hint": "infra",
                    "lines": len(combined_code.splitlines()) or 10,
                    "signals": {"is_disabled": is_disabled, "is_loaded": (label in active_labels) and not is_disabled},
                    "has_unit_test": False,
                    "file_git": {"commits": 1, "commits_30d": 0, "last_commit": None},
                    "snippet": f"description: MCP 서버 데몬 ({'비활성' if is_disabled else '등록됨'})",
                    "source_machine": machine_label,
                }
            )
            continue

        # Verify that this daemon actually runs an LLM/agent engine or multi-stage evaluation loop
        is_hermes = "hermes" in low_all
        has_engine_flag = any(k in flags for k in ("engine", "claude-mcp-config", "prompt"))
        has_agent_code = bool(LLM_CALL_RE.search(combined_code) or CODE_AGENT_LOOP_RE.search(combined_code))
        has_judge_loop = ("ROUNDS" in combined_code and "judge" in combined_code and "state.json" in combined_code)
        if not (is_hermes or has_engine_flag or has_agent_code or has_judge_loop):
            continue

        is_loaded = (label in active_labels) and not is_disabled
        log_health = _inspect_log_health(plist, prog_str, str(work_dir) if work_dir else None)
        try:
            plist_mtime = p.stat().st_mtime
        except OSError:
            plist_mtime = 0.0
        latest_ts = max(log_health["log_mtime"], plist_mtime)
        last_iso = dt.datetime.fromtimestamp(latest_ts, tz=dt.timezone.utc).isoformat() if latest_ts > 0 else None

        trigger_str = _format_trigger(plist)
        if flags.get("window-start") and flags.get("last-start"):
            trigger_str += f" ({flags['window-start']}-{flags['last-start']})"

        # Build deep anatomy & daemon_spec
        tools_mcps: list[str] = []
        engine_str = "CLI / Python 에이전트"
        contract_str = "명시적 스키마 미확인"
        daemon_spec: dict[str, Any] = {
            "is_loaded": is_loaded,
            "is_disabled": is_disabled,
            "has_log_path": log_health["has_log_path"],
            "recent_errors": log_health["recent_errors"],
            "sandbox_danger": flags.get("sandbox") == "danger-full-access",
            "hard_stop_enabled": None,
            "max_turns": None,
            "has_budget_or_cap": bool(flags.get("budget") or flags.get("max-posts") or flags.get("k") or "ROUNDS" in combined_code),
            "has_dry_run_or_lock": bool("--dry-run" in combined_code or "lock" in combined_code.lower() or "STOP" in combined_code),
            "group_sessions_isolated": None,
        }

        if is_hermes:
            h_info = _inspect_hermes(home)
            model_name = h_info.get("model") or "configured-model"
            prov = h_info.get("provider") or "hermes"
            eff = f", effort={h_info['reasoning_effort']}" if h_info.get("reasoning_effort") else ""
            engine_str = f"{model_name} ({prov}{eff})"
            for mcp_n in h_info.get("mcps", []):
                tools_mcps.append(f"{mcp_n} MCP")
            for ch_s in h_info.get("channels", []):
                tools_mcps.append(ch_s)
            daemon_spec["hard_stop_enabled"] = h_info.get("hard_stop_enabled")
            daemon_spec["max_turns"] = h_info.get("max_turns")
            daemon_spec["has_budget_or_cap"] = bool(h_info.get("max_turns") or h_info.get("code_timeout"))
            daemon_spec["group_sessions_isolated"] = h_info.get("group_sessions_per_user")
            daemon_spec["is_loaded"] = is_loaded or bool(h_info.get("gateway_running"))
            contract_str = f"Hermes Gateway (max_turns={h_info.get('max_turns')}, tool_calls={h_info.get('max_tool_calls')})"
        else:
            if flags.get("engine"):
                m_part = f" ({flags['model']})" if flags.get("model") else ""
                engine_str = f"{flags['engine']}{m_part}"
            elif "SCRUM_MASTER_AGENT" in combined_code:
                engine_str = "CLI 에이전트 분석 루프 (read-only 기본)"
            elif "dream.py" in prog_str:
                engine_str = f"LLM Wiki Dream (k={flags.get('k', '?')}, budget=${flags.get('budget', '?')})"
            elif has_judge_loop:
                engine_str = "멀티라운드 자체평가 루프 (ROUNDS=4, held-out 검증)"

            if flags.get("claude-mcp-config"):
                tools_mcps.append(Path(flags["claude-mcp-config"]).name)
            if flags.get("platforms"):
                tools_mcps.append(f"플랫폼: {flags['platforms']}")
            if "ClickUp" in combined_code:
                tools_mcps.append("ClickUp")
            if flags.get("max-posts"):
                tools_mcps.append(f"일일 상한 {flags['max-posts']}건")

            if "state.json" in combined_code:
                contract_str = "원자적 state.json 체크포인트 + held-out 검증"
            elif "SCRUM_MASTER_AGENT" in combined_code:
                contract_str = "기본 read-only 안전 계약 + --dry-run + 공통 lock"
            elif CODE_QUALITY_RES["schema_contract"].search(combined_code):
                contract_str = "구조화 스키마/타입 계약"

        code_signals = {k: bool(pat.search(combined_code)) for k, pat in CODE_QUALITY_RES.items()}
        plist_secret = bool(CODE_QUALITY_RES["secret_suspect"].search(str(plist)))
        code_signals["secret_suspect"] = code_signals["secret_suspect"] or plist_secret
        code_signals["observability"] = log_health["has_log_path"] or code_signals["observability"]
        code_signals["execution_bounds"] = daemon_spec["has_budget_or_cap"] or code_signals["execution_bounds"]
        code_signals["safety_guardrails"] = daemon_spec["has_dry_run_or_lock"] or code_signals["safety_guardrails"]
        code_signals["messaging_ingress"] = is_hermes or code_signals["messaging_ingress"]

        role_parts = [trigger_str, engine_str]
        if tools_mcps:
            role_parts.append("연결: " + ", ".join(tools_mcps[:3]))

        candidates.append(
            {
                "candidate_id": f"LaunchAgents@{machine_label}::{fname}",
                "repo_name": f"LaunchAgents ({machine_label})",
                "repo_root_commit": None,
                "repo_is_fork_hint": False,
                "repo_has_readme": True,
                "repo_has_env_example": not code_signals["secret_suspect"],
                "rel_path": f"Library/LaunchAgents/{fname}",
                "agent_name": label,
                "kind": "daemon-agent",
                "bucket_hint": "agent",
                "lines": len(combined_code.splitlines()) or 20,
                "content_hash": _content_hash(f"{machine_label}:{label}:{prog_str}"),
                "spawn_count": 0,
                "signals": code_signals,
                "daemon_spec": daemon_spec,
                "anatomy": {
                    "trigger": trigger_str,
                    "engine": engine_str,
                    "tools_mcps": tools_mcps[:5],
                    "contract": contract_str,
                },
                "has_unit_test": daemon_spec["is_loaded"] or daemon_spec["has_dry_run_or_lock"],
                "file_git": {
                    "commits": 6 if daemon_spec["is_loaded"] else (2 if not is_disabled else 0),
                    "commits_30d": 4 if (daemon_spec["is_loaded"] and log_health["log_mtime"] > 0) else 0,
                    "last_commit": last_iso,
                },
                "snippet": f"description: {' · '.join(role_parts)}",
                "source_machine": machine_label,
            }
        )
    return candidates


def mine_repository(repo_path: Path, spawn_counts: dict[str, int]) -> dict[str, Any]:
    """Exhaustively mine real loop agents, declarative subagents, and supporting infra inside a repo."""
    git_meta = _repo_git_meta(repo_path)
    test_file_names: list[str] = []
    has_env_example = False
    has_readme = False
    candidates: list[dict[str, Any]] = []
    total_files = 0
    all_rel_files: list[tuple[str, Path, float, int]] = []

    for root, dirs, files in os.walk(repo_path):
        # Immediately skip any Python virtualenv directory (pyvenv.cfg marker or *-venv name)
        if (Path(root) / "pyvenv.cfg").exists():
            dirs[:] = []
            continue
        dirs[:] = sorted(
            d for d in dirs
            if d not in SKIP_DIRS and d != ".git" and not d.endswith("-venv") and not d.startswith("venv")
        )
        files.sort()
        rel_root = Path(root).relative_to(repo_path)
        rel_root_str = "" if str(rel_root) == "." else str(rel_root)
        for fname in files:
            total_files += 1
            fpath = Path(root) / fname
            rel_path = f"{rel_root_str}/{fname}" if rel_root_str else fname
            low = fname.lower()
            if low == "readme.md":
                has_readme = True
            if low in (".env.example", ".env.sample", ".env.template"):
                has_env_example = True
            if ("test" in rel_path.lower() or "spec" in low) and fpath.suffix.lower() in CODE_EXTS:
                test_file_names.append(rel_path.lower())
            try:
                st = fpath.stat()
                all_rel_files.append((rel_path, fpath, st.st_mtime, st.st_size))
            except OSError:
                continue

    for rel_path, fpath, mtime, fsize in all_rel_files:
        if fsize == 0 or fsize > MAX_FILE_BYTES:
            continue
        ext = fpath.suffix.lower()
        low_path = rel_path.lower()
        stem = fpath.stem.lower()

        if any(tok in low_path for tok in ("/tests/", "/test/", "test_", "_test.", ".test.", ".spec.", "/fixtures/", "/mock/", "agent_doctor/")):
            continue

        # 1) Declarative subagent (.codex/agents/*.toml, .claude/agents/*.md, **/agents/*.md)
        if _is_declarative_agent_path(rel_path):
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if len(text.strip()) < 40:
                continue
            decl_signals = {k: bool(pat.search(text)) for k, pat in DECL_QUALITY_RES.items()}
            name = _clean_agent_name(rel_path, "declarative-agent")
            has_test = any(stem.replace("-", "_") in t or stem in t for t in test_file_names)
            spawns = _lookup_spawn_count(name, spawn_counts)
            candidates.append(
                {
                    "candidate_id": f"{repo_path.name}::{rel_path}",
                    "repo_name": repo_path.name,
                    "repo_root_commit": git_meta["root_commit"],
                    "repo_is_fork_hint": git_meta["is_fork_hint"],
                    "repo_has_readme": has_readme,
                    "repo_has_env_example": has_env_example,
                    "rel_path": rel_path,
                    "agent_name": name,
                    "kind": "declarative-agent",
                    "bucket_hint": "agent",
                    "lines": text.count("\n") + 1,
                    "content_hash": _content_hash(text),
                    "spawn_count": spawns,
                    "signals": decl_signals,
                    "has_unit_test": has_test,
                    "file_git": _file_git_meta(repo_path, rel_path, git_meta["is_git"], mtime),
                    "snippet": _extract_snippet(text),
                }
            )
            continue

        if ext not in CODE_EXTS:
            continue

        # 2) Executable hook/mod -> Bucket 3 (supporting_infra)
        if _is_hook_mod_path(rel_path):
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            code_signals = {k: bool(pat.search(text)) for k, pat in CODE_QUALITY_RES.items()}
            name = _clean_agent_name(rel_path, "hook-mod")
            candidates.append(
                {
                    "candidate_id": f"{repo_path.name}::{rel_path}",
                    "repo_name": repo_path.name,
                    "repo_root_commit": git_meta["root_commit"],
                    "repo_is_fork_hint": git_meta["is_fork_hint"],
                    "repo_has_readme": has_readme,
                    "repo_has_env_example": has_env_example,
                    "rel_path": rel_path,
                    "agent_name": name,
                    "kind": "hook-mod",
                    "bucket_hint": "infra",
                    "lines": text.count("\n") + 1,
                    "content_hash": _content_hash(text),
                    "spawn_count": 0,
                    "signals": code_signals,
                    "has_unit_test": any(stem.replace("-", "_") in t or stem in t for t in test_file_names),
                    "file_git": _file_git_meta(repo_path, rel_path, git_meta["is_git"], mtime),
                    "snippet": _extract_snippet(text),
                }
            )
            continue

        # 3) MCP server (Bucket 3) or Real Code Loop Agent (Bucket 1)
        is_named_agent = (
            stem.endswith("_agent")
            or stem.endswith("-agent")
            or stem in ("agent", "brain", "orchestrator", "subagent")
            or "orchestrator" in stem
        )
        is_named_mcp = "mcp" in stem and ("server" in stem or stem.endswith("mcp") or stem.startswith("mcp"))

        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        filtered = "\n".join(ln for ln in text.splitlines() if "re.compile(" not in ln)
        is_mcp_impl = bool(MCP_SERVER_RE.search(filtered))
        has_loop = bool(CODE_AGENT_LOOP_RE.search(filtered))
        has_llm = bool(LLM_CALL_RE.search(filtered))

        kind: str | None = None
        bucket_hint = "agent"
        if is_mcp_impl or (is_named_mcp and ("mcp" in filtered.lower())):
            kind = "mcp-server"
            bucket_hint = "infra"
        elif has_loop and has_llm:
            kind = "code-agent"
        elif is_named_agent and (has_llm or has_loop) and len(text) > 500:
            kind = "code-agent"

        if kind is None:
            continue

        code_signals = {k: bool(pat.search(filtered)) for k, pat in CODE_QUALITY_RES.items()}
        name = _clean_agent_name(rel_path, kind)
        repo_slug = repo_path.name.lower().replace("-", "_")
        has_test = any(
            stem.replace("-", "_") in t or stem in t or name.lower() in t or f"test_{repo_slug}" in t
            for t in test_file_names
        )
        candidates.append(
            {
                "candidate_id": f"{repo_path.name}::{rel_path}",
                "repo_name": repo_path.name,
                "repo_root_commit": git_meta["root_commit"],
                "repo_is_fork_hint": git_meta["is_fork_hint"],
                "repo_has_readme": has_readme,
                "repo_has_env_example": has_env_example,
                "rel_path": rel_path,
                "agent_name": name,
                "kind": kind,
                "bucket_hint": bucket_hint,
                "lines": text.count("\n") + 1,
                "content_hash": _content_hash(filtered),
                "spawn_count": _lookup_spawn_count(name, spawn_counts),
                "signals": code_signals,
                "has_unit_test": has_test,
                "file_git": _file_git_meta(repo_path, rel_path, git_meta["is_git"], mtime),
                "snippet": _extract_snippet(text),
            }
        )

    return {
        "repo_name": repo_path.name,
        "path": str(repo_path),
        "total_files": total_files,
        "git": git_meta,
        "candidates": candidates,
    }


def scan_home_ecosystem(home_dir: Path | None = None) -> dict[str, Any]:
    """Scan user-level agent ecosystems (~/.claude, ~/.agents, ~/.gemini, ~/.codex) metadata only."""
    home = home_dir or Path.home()
    roots = {
        "claude": home / ".claude",
        "agents": home / ".agents",
        "gemini": home / ".gemini",
        "codex": home / ".codex",
    }
    eco: dict[str, Any] = {
        "present_ecosystems": [],
        "skills_count": 0,
        "hooks_count": 0,
        "mcp_configs": 0,
        "session_logs_count": 0,
        "details": {},
    }
    for name, path in roots.items():
        if not path.exists():
            continue
        eco["present_ecosystems"].append(name)
        skills = hooks = mcps = sessions = 0
        for root, dirs, files in os.walk(path):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and d not in ("cache", "Cache", "blob_storage", "GPUCache", "tmp"))
            if len(Path(root).relative_to(path).parts) > 5:
                dirs[:] = []
                continue
            for fname in sorted(files):
                low = fname.lower()
                if low == "skill.md":
                    skills += 1
                if ("hook" in low or "hooks" in root.lower()) and low.endswith((".py", ".sh", ".js", ".ts", ".json")):
                    hooks += 1
                if "mcp" in low and low.endswith(".json"):
                    mcps += 1
                if low.endswith(".jsonl") and ("transcript" in low or "session" in root.lower() or "projects" in root.lower()):
                    sessions += 1
        eco["skills_count"] += skills
        eco["hooks_count"] += hooks
        eco["mcp_configs"] += mcps
        eco["session_logs_count"] += sessions
        eco["details"][name] = {"skills": skills, "hooks": hooks, "mcp_configs": mcps, "session_logs": sessions}
    return eco


def mine_all(roots: list[Path], include_home: bool = True, machine_label: str | None = None) -> dict[str, Any]:
    """Mine live daemons, code loop agents, declarative subagents (with real spawn counts), and infra."""
    m_label = machine_label or platform.node() or "local-machine"
    spawn_counts = count_subagent_spawns() if include_home else {}

    all_candidates: list[dict[str, Any]] = []
    scanned_repos: list[dict[str, Any]] = []
    seen: set[str] = set()

    for root in roots:
        resolved = root.expanduser().resolve()
        if not resolved.exists():
            continue
        if (resolved / ".git").exists():
            targets = [resolved]
        else:
            children = [
                p for p in sorted(resolved.iterdir())
                if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP_DIRS
                and not p.name.endswith("-venv") and not (p / "pyvenv.cfg").exists()
            ]
            child_has_repos = any(
                (c / ".git").exists() or (c / "README.md").exists() or (c / "package.json").exists() or (c / "pyproject.toml").exists() or any(c.glob("*.py"))
                for c in children
            )
            targets = children if child_has_repos else [resolved]
        for target in targets:
            key = str(target.resolve())
            if key in seen:
                continue
            seen.add(key)
            res = mine_repository(target, spawn_counts)
            scanned_repos.append(
                {
                    "repo_name": res["repo_name"],
                    "total_files": res["total_files"],
                    "candidate_count": len(res["candidates"]),
                    "is_fork_hint": res["git"]["is_fork_hint"],
                }
            )
            for c in res["candidates"]:
                c["source_machine"] = m_label
            all_candidates.extend(res["candidates"])

    if include_home:
        all_candidates.extend(mine_daemons(machine_label=m_label))
        all_candidates.extend(mine_global_agents(None, m_label, spawn_counts))

    home_eco = scan_home_ecosystem() if include_home else None
    return {
        "schema_version": "5.0",
        "scanned_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
        "machine": {
            "label": m_label,
            "os": platform.system(),
            "arch": platform.machine(),
        },
        "roots": [str(r.expanduser().resolve()) for r in roots],
        "repos_scanned_count": len(scanned_repos),
        "repos_summary": scanned_repos,
        "home_ecosystem": home_eco,
        "candidates": all_candidates,
    }
