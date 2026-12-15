"""Stage 1 (v4.0): Exhaustive deterministic miner for individual agent entities (no repo file cap)."""

from __future__ import annotations

import datetime as dt
import os
import platform
import plistlib
import re
import subprocess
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
}

CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".sh"}
DECL_EXTS = {".md", ".toml", ".yaml", ".yml"}
MAX_FILE_BYTES = 260_000

# Strict patterns for code agents and MCP servers
CODE_AGENT_LOOP_RE = re.compile(
    r"\b(tool_use|tool_calls|function_call|agent_loop|max_turns|max_steps|max_iterations|agents\.Runner|langgraph|crewai|autogen|pydantic_ai|invoke_subagent|define_subagent)\b",
    re.I,
)
LLM_CALL_RE = re.compile(
    r"(?:\b(?:import|from)\s+[^#\n\"']*\b(?:anthropic|openai|google\.genai|litellm|ollama|langchain|langgraph|crewai|pydantic_ai|claude_agent_sdk)\b"
    r"""|(?:require\(|from\s+)["'](?:anthropic|@anthropic-ai/|openai|@google/genai|@langchain/|@ai-sdk/)"""
    r"|\b(?:new\s+OpenAI|new\s+Anthropic|OpenAI\(|Anthropic\(|genai\.Client\(|claude\s+-p|codex\s+exec)\b)"
)
MCP_SERVER_RE = re.compile(
    r"\b(FastMCP|mcp\.server|StdioServerTransport|@modelcontextprotocol/sdk/server|McpServer|ListToolsRequestSchema|CallToolRequestSchema)\b"
)

# Per-file quality signals (for deterministic 5-axis scoring of each individual agent)
CODE_QUALITY_RES: dict[str, re.Pattern[str]] = {
    "schema_contract": re.compile(r"\b(BaseModel|pydantic|zod|z\.object|jsonschema|TypedDict|dataclass|response_format|structured_output|output_schema|interface\s+\w+)\b"),
    "execution_bounds": re.compile(r"\b(timeout\s*=|max_steps|max_turns|max_retries|max_tokens|max_budget|rate_limit|max_depth|deadline|max_workers)\b", re.I),
    "error_handling": re.compile(r"\btry\s*:|\bcatch\s*\(|\bexcept\s+\w+|\b(fallback|tenacity|backoff|retry)\b", re.I),
    "safety_guardrails": re.compile(r"\b(dry_run|dryRun|idempoten\w*|approval|allowlist|sandbox\w*|guardrail\w*|sanitiz\w*|redact\w*|verify_nda)\b", re.I),
    "observability": re.compile(r"\b(logging\.getLogger|structlog|opentelemetry|trace_id|traceId|transcript\.jsonl|audit\.log|telemetry|logger\.)\b", re.I),
    "subagent_spawn": re.compile(r"\b(invoke_subagent|define_subagent|subagent\w*|spawn_worker|swarm)\b", re.I),
    "messaging_ingress": re.compile(r"\b(slack_sdk|slack_bolt|discord\.py|discord\.js|telegram|telebot|aiogram|webhook)\b", re.I),
    "secret_suspect": re.compile(r"(sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[bp]-[A-Za-z0-9-]{20,}|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})"),
}

DECL_QUALITY_RES: dict[str, re.Pattern[str]] = {
    "has_role_or_goal": re.compile(r"(?i)(description\s*=|name\s*=|역할|목표|role|purpose|you are|너는)"),
    "has_io_contract": re.compile(r"(?i)(output|schema|json|형식|출력|입력|format|contract|반환|필드)"),
    "has_bounds_or_rules": re.compile(r"(?i)(금지|반드시|never|must not|limit|max|상한|원칙|rule|제약|guardrail|조건)"),
    "has_model_or_tools": re.compile(r"(?i)(model\s*=|tools\s*=|allowed_tools|mcp|sandbox|reasoning_effort|effort)"),
    "has_verification": re.compile(r"(?i)(검증|verify|test|check|증거|근거|eval|critic|pass|fail)"),
}

FORK_HINT_RE = re.compile(r"(?i)(번역\s*버전|forked\s+from|mirror\s+of|개인\s*수정\s*버전|upstream|learn-claude-code)")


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
    if not (repo_path / ".git").exists():
        return {"is_git": False, "root_commit": None, "repo_commits": 0, "is_fork_hint": False}
    root_commits = _run_git(repo_path, ["rev-list", "--max-parents=0", "HEAD"])
    cnt = _run_git(repo_path, ["rev-list", "--count", "HEAD"])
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


def _extract_snippet(text: str, max_lines: int = 16, max_chars: int = 600) -> str:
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
    # Explicitly inside an 'agents' directory (e.g. .codex/agents/*.toml, .claude/agents/*.md, newsroom/editor-v2/agents/*.md)
    return "agents" in parts[:-1]


def _is_hook_mod_path(rel_path: str) -> bool:
    low = rel_path.lower()
    p = Path(rel_path)
    ext = p.suffix.lower()
    fname = p.name.lower()
    if ext not in (".py", ".sh", ".js", ".ts", ".mjs"):
        return False
    if fname.startswith("use") or ".svelte." in fname or "test" in low or "spec" in low:
        return False
    if "git-hook" in low or ".githooks" in low or fname in ("pre-commit.sh", "pre-push.sh"):
        return False
    parts = [x.lower() for x in p.parts[:-1]]
    return "hooks" in parts or fname in ("hook.py", "hook.sh", "hook.ts", "hook.js")


def mine_repository(repo_path: Path) -> dict[str, Any]:
    """Exhaustively mine individual agent candidates inside a single repository."""
    git_meta = _repo_git_meta(repo_path)
    test_file_names: list[str] = []
    has_env_example = False
    has_readme = False
    candidates: list[dict[str, Any]] = []
    total_files = 0

    # First pass: collect test filenames and repo-level flags (fast, no file reads)
    all_rel_files: list[tuple[str, Path, float, int]] = []
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and d != ".git")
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

    # Second pass: inspect candidate files without any repo-wide file cap
    for rel_path, fpath, mtime, fsize in all_rel_files:
        if fsize == 0 or fsize > MAX_FILE_BYTES:
            continue
        ext = fpath.suffix.lower()
        low_path = rel_path.lower()
        stem = fpath.stem.lower()

        # Skip test/mock/fixture/self-scanner files
        if any(tok in low_path for tok in ("/tests/", "/test/", "test_", "_test.", ".test.", ".spec.", "/fixtures/", "/mock/", "agent_doctor/")):
            continue

        # 1) Declarative agent (.codex/agents/*.toml, .claude/agents/*.md, **/agents/*.md)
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
                    "lines": text.count("\n") + 1,
                    "signals": decl_signals,
                    "has_unit_test": has_test,
                    "file_git": _file_git_meta(repo_path, rel_path, git_meta["is_git"], mtime),
                    "snippet": _extract_snippet(text),
                }
            )
            continue

        if ext not in CODE_EXTS:
            continue

        # 2) Executable hook / mod
        if _is_hook_mod_path(rel_path):
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            code_signals = {k: bool(pat.search(text)) for k, pat in CODE_QUALITY_RES.items()}
            name = _clean_agent_name(rel_path, "hook-mod")
            has_test = any(stem.replace("-", "_") in t or stem in t for t in test_file_names)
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
                    "lines": text.count("\n") + 1,
                    "signals": code_signals,
                    "has_unit_test": has_test,
                    "file_git": _file_git_meta(repo_path, rel_path, git_meta["is_git"], mtime),
                    "snippet": _extract_snippet(text),
                }
            )
            continue

        # 3) Code agent or MCP server: read code file and check strong signals
        is_named_agent = (
            stem.endswith("_agent")
            or stem.endswith("-agent")
            or stem == "agent"
            or "orchestrator" in stem
            or "subagent" in stem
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
        if is_mcp_impl or (is_named_mcp and ("mcp" in filtered.lower())):
            kind = "mcp-server"
        elif is_named_agent and (has_llm or has_loop or len(text) > 400):
            kind = "code-agent"
        elif has_loop and has_llm:
            kind = "code-agent"

        if kind is None:
            continue

        code_signals = {k: bool(pat.search(filtered)) for k, pat in CODE_QUALITY_RES.items()}
        name = _clean_agent_name(rel_path, kind)
        has_test = any(stem.replace("-", "_") in t or stem in t or name.lower() in t for t in test_file_names)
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
                "lines": text.count("\n") + 1,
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


def _detect_hermes_mcps(home: Path) -> list[str]:
    """Read only MCP server names (never secrets/values) from ~/.hermes/config.yaml if present."""
    cfg = home / ".hermes" / "config.yaml"
    if not cfg.is_file():
        return []
    try:
        text = cfg.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    names: list[str] = []
    in_mcp = False
    mcp_indent = -1
    for ln in text.splitlines():
        if re.match(r"^\s*mcp_servers\s*:", ln):
            in_mcp = True
            mcp_indent = len(ln) - len(ln.lstrip())
            continue
        if in_mcp:
            if not ln.strip() or ln.strip().startswith("#"):
                continue
            indent = len(ln) - len(ln.lstrip())
            if indent <= mcp_indent:
                in_mcp = False
                continue
            m = re.match(r"^\s*([A-Za-z0-9_.-]+)\s*:", ln)
            if m and indent == mcp_indent + 2:
                names.append(m.group(1))
    return names[:12]


def mine_daemons(home_dir: Path | None = None, machine_label: str = "local-machine") -> list[dict[str, Any]]:
    """Mine OS-level agent daemons & scheduled bots (macOS LaunchAgents, crontab, ~/.hermes)."""
    home = home_dir or Path.home()
    launch_dir = home / "Library" / "LaunchAgents"
    candidates: list[dict[str, Any]] = []
    if not launch_dir.is_dir():
        return candidates

    active_labels = _active_launchctl_labels()
    hermes_mcps = _detect_hermes_mcps(home)

    for p in sorted(launch_dir.iterdir()):
        if not p.is_file():
            continue
        fname = p.name
        if not (fname.endswith(".plist") or fname.endswith(".plist.disabled")):
            continue
        if fname.startswith(VENDOR_PLIST_PREFIXES) or "caffeinate" in fname.lower():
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

        prog_args = plist.get("ProgramArguments") or []
        if isinstance(prog_args, str):
            prog_args = [prog_args]
        cmd_preview = " ".join(str(x) for x in prog_args[:4])
        has_keep_alive = bool(plist.get("KeepAlive"))
        has_schedule = bool(plist.get("StartInterval") or plist.get("StartCalendarInterval"))
        has_stdout_log = bool(plist.get("StandardOutPath") or plist.get("StandardErrorPath"))
        env_vars = plist.get("EnvironmentVariables") or {}
        plist_raw = str(plist)
        has_secret = bool(CODE_QUALITY_RES["secret_suspect"].search(plist_raw))

        # Check runtime log freshness if log path exists
        log_mtime = 0.0
        for log_key in ("StandardOutPath", "StandardErrorPath"):
            lp = plist.get(log_key)
            if lp and Path(str(lp)).is_file():
                try:
                    log_mtime = max(log_mtime, Path(str(lp)).stat().st_mtime)
                except OSError:
                    pass
        try:
            plist_mtime = p.stat().st_mtime
        except OSError:
            plist_mtime = 0.0
        latest_ts = max(log_mtime, plist_mtime)
        last_iso = dt.datetime.fromtimestamp(latest_ts, tz=dt.timezone.utc).isoformat() if latest_ts > 0 else None

        is_loaded = (label in active_labels) and not is_disabled
        trigger_desc = "상시 구동(KeepAlive)" if has_keep_alive else ("주기 스케줄 실행" if has_schedule else "온디맨드 데몬")
        extra_mcp = f" · 연결 MCP: {', '.join(hermes_mcps)}" if ("hermes" in label.lower() and hermes_mcps) else ""
        status_desc = "실행 중(launchd 활성)" if is_loaded else ("비활성(.disabled)" if is_disabled else "등록됨(대기)")
        role_hint = f"{trigger_desc} · {status_desc}{extra_mcp}"

        candidates.append(
            {
                "candidate_id": f"LaunchAgents@{machine_label}::{fname}",
                "repo_name": f"LaunchAgents ({machine_label})",
                "repo_root_commit": None,
                "repo_is_fork_hint": False,
                "repo_has_readme": True,
                "repo_has_env_example": not has_secret,
                "rel_path": f"Library/LaunchAgents/{fname}",
                "agent_name": label,
                "kind": "daemon-agent",
                "lines": len(plist_raw.splitlines()),
                "signals": {
                    "schema_contract": bool(prog_args),
                    "execution_bounds": bool(has_keep_alive or has_schedule or plist.get("ThrottleInterval") or plist.get("TimeOut")),
                    "error_handling": bool(plist.get("KeepAlive") or plist.get("StandardErrorPath")),
                    "safety_guardrails": bool(plist.get("WorkingDirectory") or not has_secret),
                    "observability": has_stdout_log,
                    "subagent_spawn": "hermes" in label.lower() or "ops-agent" in label.lower(),
                    "messaging_ingress": any(k in label.lower() for k in ("hermes", "discord", "slack", "bot", "gateway")),
                    "secret_suspect": has_secret,
                    "is_loaded": is_loaded,
                    "is_disabled": is_disabled,
                },
                "has_unit_test": is_loaded,
                "file_git": {
                    "commits": 5 if is_loaded else (1 if not is_disabled else 0),
                    "commits_30d": 3 if (is_loaded and log_mtime > 0) else 0,
                    "last_commit": last_iso,
                },
                "snippet": f"description: {role_hint}\ncmd: {cmd_preview}\nenv_keys: {', '.join(list(env_vars.keys())[:6])}",
                "source_machine": machine_label,
            }
        )
    return candidates


def mine_all(roots: list[Path], include_home: bool = True, machine_label: str | None = None) -> dict[str, Any]:
    """Mine all individual agent candidates across root directories."""
    all_candidates: list[dict[str, Any]] = []
    scanned_repos: list[dict[str, Any]] = []
    seen: set[str] = set()

    for root in roots:
        resolved = root.expanduser().resolve()
        if not resolved.exists():
            continue
        children = [p for p in sorted(resolved.iterdir()) if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP_DIRS]
        child_has_repos = any(
            (c / ".git").exists() or (c / "README.md").exists() or (c / "package.json").exists() or (c / "pyproject.toml").exists()
            for c in children
        )
        targets = children if child_has_repos else [resolved]
        for target in targets:
            key = str(target.resolve())
            if key in seen:
                continue
            seen.add(key)
            res = mine_repository(target)
            scanned_repos.append(
                {
                    "repo_name": res["repo_name"],
                    "total_files": res["total_files"],
                    "candidate_count": len(res["candidates"]),
                    "is_fork_hint": res["git"]["is_fork_hint"],
                }
            )
            all_candidates.extend(res["candidates"])

    m_label = machine_label or platform.node() or "local-machine"
    if include_home:
        all_candidates.extend(mine_daemons(machine_label=m_label))

    home_eco = scan_home_ecosystem() if include_home else None
    return {
        "schema_version": "4.0",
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
