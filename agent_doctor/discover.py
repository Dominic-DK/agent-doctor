"""Discovery scanner for repositories and local agent ecosystems (zero external deps, v2)."""

from __future__ import annotations

import datetime as dt
import os
import platform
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
    "art_runs",
    "art_runs_bench",
    "art_runs_regen",
    "git-hooks",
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
}

# Only executable source code files count toward code/SDK/loop/guardrail signals (excludes .md to prevent README false positives).
CODE_ONLY_EXTENSIONS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".go",
    ".rs",
    ".swift",
    ".java",
    ".kt",
    ".sh",
    ".zsh",
}

CONFIG_EXTENSIONS = {".yaml", ".yml", ".json", ".toml", ".env"}

MAX_FILE_BYTES = 180_000
MAX_FILES_PER_REPO = 450

CODE_SIGNAL_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "llm_sdk": [
        re.compile(r"\b(?:import|from)\s+[^#\n\"']*\b(?:anthropic|openai|google\.genai|litellm|ollama|langchain|langgraph|crewai|autogen|pydantic_ai|smolagents|claude_agent_sdk)\b"),
        re.compile(r"""(?:require\(|from\s+)["'](?:anthropic|@anthropic-ai/|openai|@google/genai|@langchain/|@ai-sdk/)"""),
        re.compile(r"\b(?:new\s+OpenAI|new\s+Anthropic|OpenAI\(|Anthropic\(|genai\.Client\(|agents\.Runner)\b"),
        re.compile(r"\b(claude\s+-p|codex\s+exec|invoke_subagent|call_mcp_tool)\b"),
    ],
    "mcp_signal": [
        re.compile(r"\b(modelcontextprotocol|FastMCP|mcp\.server|mcpServers|@modelcontextprotocol|mcp_server)\b", re.I),
    ],
    "mcp_server_impl": [
        re.compile(r"\b(FastMCP|mcp\.server|StdioServerTransport|@modelcontextprotocol/sdk/server|McpServer|ListToolsRequestSchema|CallToolRequestSchema)\b"),
    ],
    "agent_loop": [
        re.compile(r"\b(tool_use|tool_calls|function_call|agent_loop|max_turns|max_steps|max_iterations|agents\.Runner|langgraph|crewai|autogen|pydantic_ai)\b", re.I),
        re.compile(r"\b(claude\s+-p|codex\s+exec|invoke_subagent|call_mcp_tool)\b", re.I),
    ],
    "subagent_spawn": [
        re.compile(r"\b(invoke_subagent|define_subagent|subagent\w*|spawn_worker|multi[_-]?agent|swarm|orchestrator)\b", re.I),
    ],
    "ingress_messaging": [
        re.compile(r"\b(slack_sdk|slack_bolt|discord\.py|discord\.js|telegram|telebot|aiogram|webhook\w*)\b", re.I),
    ],
    "ingress_server": [
        re.compile(r"\b(FastAPI|Flask|Hono|uvicorn|http\.server|aiohttp)\b"),
        re.compile(r"\b(express\s*\(|app\.listen\s*\()"),
    ],
    "ingress_cli": [
        re.compile(r"\b(argparse|click\.command|typer\.Typer|commander|yargs|process\.argv|sys\.argv)\b"),
    ],
    "ingress_schedule": [
        re.compile(r"\b(apscheduler|celery|crontab|LaunchAgents|cron_expression|schedule\.every)\b", re.I),
    ],
    "schema_contract": [
        re.compile(r"\b(BaseModel|pydantic|zod|z\.object|jsonschema|TypedDict|dataclass|response_format|structured_output|output_schema)\b"),
    ],
    "error_handling": [
        re.compile(r"\btry\s*:|\bcatch\s*\(|\bexcept\s+\w+"),
        re.compile(r"\b(AgentError|Result\[|fallback|tenacity|backoff|retry_count|max_retries)\b", re.I),
    ],
    "bounds_limits": [
        re.compile(r"\b(timeout\s*=|max_steps|max_turns|max_retries|max_tokens|max_budget|rate_limit|max_depth|deadline|max_workers)\b", re.I),
    ],
    "subagent_limits": [
        re.compile(r"\b(max_depth|max_workers|max_subagents|max_concurrent|budget_limit|token_budget|max_turns)\b", re.I),
    ],
    "side_effects": [
        re.compile(r"\b(subprocess\.run|subprocess\.Popen|os\.system|execSync|spawnSync|fs\.writeFile|write_file|send_message|requests\.(post|put|delete)|httpx\.(post|put|delete)|fetch\s*\(|smtplib)\b"),
        re.compile(r"\brm\s+-rf\b"),
    ],
    "safety_guardrails": [
        re.compile(r"\b(dry_run|dryRun|idempoten\w*|approval|allowlist|sandbox\w*|guardrail\w*|sanitiz\w*|redact\w*|verify_nda)\b", re.I),
    ],
    "observability": [
        re.compile(r"\b(logging\.getLogger|structlog|opentelemetry|trace_id|traceId|transcript\.jsonl|audit\.log|telemetry)\b", re.I),
    ],
    "testing_eval": [
        re.compile(r"\b(pytest|unittest|vitest|jest|eval_suite|rubric)\b", re.I),
    ],
}

SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[bp]-[A-Za-z0-9-]{20,}|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})"),
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]

DOMAIN_KEYWORDS: dict[str, list[str]] = {
    "Media & Content Automation": ["shorts", "video", "youtube", "blog", "naver", "ffmpeg", "elevenlabs", "veo", "reelforge", "쇼츠", "영상", "블로그"],
    "Agent Study & Playbook": ["agent_study", "agent-study", "playbook", "tutorial", "curriculum", "스터디", "플레이북"],
    "Messaging & Device Bridge": ["discord", "slack", "shortcut", "iphone", "relay", "mcp", "proxy-browser", "단축어", "릴레이"],
    "Knowledge & Governance Harness": ["llm-wiki", "goal-ledger", "harness", "determinism", "agent-doctor", "위키", "장부", "하네스"],
    "GPU & ML Pipeline": ["colab", "cuda", "pytorch", "inference", "moss", "comfyui", "diffusers"],
    "Trading & Finance": ["bitmex", "trading", "crypto", "futures", "매매"],
    "Web & Consumer App": ["saju", "swiftui", "ios", "macos", "사주", "portfolio-2026"],
    "Dotfiles & Environment": ["dotfiles", "zshrc", "gitconfig", "homebrew"],
}


def _run_git(repo_path: Path, args: list[str]) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_path), *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            return True, proc.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return False, ""


def _extract_readme_summary(repo_path: Path) -> tuple[str, str]:
    for name in ("README.md", "readme.md", "DESIGN.md", "CLAUDE.md", "AGENTS.md"):
        p = repo_path / name
        if p.is_file():
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")[:3000]
            except OSError:
                continue
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            title = ""
            summary_parts: list[str] = []
            for ln in lines:
                if ln.startswith("#") and not title:
                    title = ln.lstrip("#").strip()
                elif not ln.startswith(("![", "[![", "---", "```", "|", "<")) and len(ln) > 12:
                    summary_parts.append(ln)
                    if len(summary_parts) >= 2:
                        break
            return title[:120], " ".join(summary_parts)[:260]
    return "", ""


def _scan_git_info(repo_path: Path) -> dict[str, Any]:
    if not (repo_path / ".git").exists():
        return {
            "is_git": False,
            "git_ok": False,
            "commit_count": 0,
            "commits_30d": 0,
            "last_commit_date": None,
            "root_commit": None,
            "has_remote": False,
        }

    ok_cnt, count_str = _run_git(repo_path, ["rev-list", "--count", "HEAD"])
    _, recent_str = _run_git(repo_path, ["rev-list", "--count", "--since=30 days ago", "HEAD"])
    _, last_date = _run_git(repo_path, ["log", "-1", "--format=%cI"])
    _, root_commits = _run_git(repo_path, ["rev-list", "--max-parents=0", "HEAD"])
    _, remotes = _run_git(repo_path, ["remote"])
    first_root = root_commits.splitlines()[0].strip() if root_commits else None

    return {
        "is_git": True,
        "git_ok": ok_cnt,
        "commit_count": int(count_str) if count_str.isdigit() else 0,
        "commits_30d": int(recent_str) if recent_str.isdigit() else 0,
        "last_commit_date": last_date or None,
        "root_commit": first_root,
        "has_remote": bool(remotes),
    }


def _has_secret(content: str, rel_path: str) -> bool:
    # Skip self-referential pattern definitions or test fixtures
    low = rel_path.lower()
    if "test" in low or "nda.py" in low or "discover.py" in low:
        return False
    return any(pat.search(content) for pat in SECRET_PATTERNS)


def _infer_unit_name(rel_path: str, repo_name: str) -> str:
    """Derive a clean, human-readable agent unit name from a relative file path inside a repository."""
    parts = [p for p in Path(rel_path).parts if p not in (".", "")]
    if not parts:
        return repo_name

    # Special containers where the directory right after container is the unit name
    container_markers = ("plugins", "apps", "packages", "services", "mods", "builds", "applications", "skills", "poc", "mcp")
    for i, part in enumerate(parts[:-1]):
        if part.lower() in container_markers and i + 1 < len(parts) - 1:
            return parts[i + 1]

    # Files directly named *_agent.py, *_mcp_server.py, *_bot.py, etc.
    stem = Path(parts[-1]).stem
    if any(tok in stem.lower() for tok in ("agent", "mcp", "bot", "worker", "orchestrat", "gateway", "router", "hook", "guard", "watch")):
        # Avoid overly generic stems like 'hook', 'agent', 'router' by prepending parent dir if meaningful
        if stem.lower() in ("hook", "hooks", "agent", "router", "gateway", "register", "index", "main", "server", "cli", "core"):
            for parent in reversed(parts[:-1]):
                if parent.lower() not in ("src", "lib", "app", "backend", "scripts", "hooks", "core", "services"):
                    return parent
        return stem

    # Otherwise pick the top-level non-generic directory
    for part in parts[:-1]:
        if part.lower() not in ("src", "lib", "app", "backend", "frontend", "scripts", "tests", "test", ".claude", ".agents"):
            return part

    return stem


def _extract_agent_units(
    repo_name: str,
    signal_files: dict[str, list[str]],
    hook_code_files: list[str],
) -> list[dict[str, Any]]:
    """Extract individual agent/MCP/hook units inside a repository (supports multiple agents per repo)."""
    units: dict[str, dict[str, Any]] = {}

    role_sources: list[tuple[str, str, list[str]]] = [
        ("mcp-server", "MCP 서버", signal_files.get("mcp_server_impl", [])),
        ("agent-loop", "에이전트 루프", signal_files.get("agent_loop", [])),
        ("subagent-orchestrator", "서브에이전트 오케스트레이터", signal_files.get("subagent_spawn", [])),
        ("hook-mod", "실행형 훅/모드", hook_code_files),
        ("llm-worker", "LLM 워커/호출기", signal_files.get("llm_sdk", [])),
    ]

    for kind, kind_label, paths in role_sources:
        for rel in paths:
            low = rel.lower()
            if "test" in low or "spec" in low or "mock" in low:
                continue
            uname = _infer_unit_name(rel, repo_name)
            entry = units.get(uname)
            if entry is None:
                units[uname] = {
                    "unit_name": uname,
                    "unit_id": f"{repo_name}/{uname}",
                    "kind": kind,
                    "kind_label": kind_label,
                    "kinds": [kind],
                    "files": [rel],
                }
            else:
                if kind not in entry["kinds"]:
                    entry["kinds"].append(kind)
                if rel not in entry["files"] and len(entry["files"]) < 5:
                    entry["files"].append(rel)

    # Sort deterministically: primary runtime/mcp units first, then by file count & name
    priority = {"mcp-server": 0, "agent-loop": 1, "subagent-orchestrator": 2, "hook-mod": 3, "llm-worker": 4}
    result = sorted(
        units.values(),
        key=lambda u: (priority.get(u["kind"], 9), -len(u["files"]), u["unit_name"]),
    )
    return result[:12]


def scan_repository(repo_path: Path) -> dict[str, Any]:
    """Scan a single repository directory deterministically (sorted walk) and extract evidence."""
    signal_counts: dict[str, int] = {k: 0 for k in CODE_SIGNAL_PATTERNS}
    signal_counts["hardcoded_secret_suspect"] = 0
    signal_files: dict[str, list[str]] = {k: [] for k in signal_counts}
    extensions: dict[str, int] = {}

    harness_files: list[str] = []
    skill_files: list[str] = []
    hook_files: list[str] = []
    hook_code_files: list[str] = []
    test_files: list[str] = []
    runtime_artifacts: list[str] = []
    app_markers: list[str] = []
    has_readme = False
    has_env_example = False
    has_packaging = False
    has_gh_workflows = False
    total_files = 0
    scanned_code_files = 0
    latest_mtime = 0.0

    for root, dirs, files in os.walk(repo_path):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and d != ".git")
        files.sort()
        rel_root = Path(root).relative_to(repo_path)
        rel_root_str = "" if str(rel_root) == "." else str(rel_root)

        if ".github/workflows" in rel_root_str:
            has_gh_workflows = True
        if any(part in ("runs", "logs", ".bench", "traces", "artifacts") for part in rel_root.parts):
            if rel_root_str and rel_root_str not in runtime_artifacts and len(runtime_artifacts) < 20:
                runtime_artifacts.append(rel_root_str)

        for fname in files:
            total_files += 1
            fpath = Path(root) / fname
            rel_path = f"{rel_root_str}/{fname}" if rel_root_str else fname
            ext = fpath.suffix.lower()
            extensions[ext] = extensions.get(ext, 0) + 1

            try:
                st = fpath.stat()
                if st.st_mtime > latest_mtime:
                    latest_mtime = st.st_mtime
                fsize = st.st_size
            except OSError:
                continue

            lower_name = fname.lower()
            if lower_name in ("pubspec.yaml", "next.config.js", "next.config.mjs", "next.config.ts", "astro.config.mjs", "astro.config.ts", "vite.config.ts", "vite.config.js", "project.godot", "podfile"):
                app_markers.append(rel_path)
            if lower_name.endswith(".xcodeproj") or lower_name == "info.plist":
                if "xcodeproj" not in app_markers:
                    app_markers.append("ios-macos-app")
            if lower_name == "readme.md":
                has_readme = True
            if lower_name in (".env.example", ".env.sample", ".env.template"):
                has_env_example = True
            if lower_name in ("pyproject.toml", "package.json", "cargo.toml", "go.mod", "dockerfile", "makefile"):
                has_packaging = True
            if lower_name in ("claude.md", "agents.md", "gemini.md", "mcp.json", ".mcp.json"):
                harness_files.append(rel_path)
            if lower_name == "skill.md":
                skill_files.append(rel_path)
            is_ui_or_git_hook = (
                lower_name.startswith("use")
                or ".svelte." in lower_name
                or "git-hook" in rel_path.lower()
                or lower_name in ("pre-commit.sh", "pre-push.sh", "commit-msg.sh")
            )
            if "hook" in rel_path.lower() and not is_ui_or_git_hook and ext in (".py", ".sh", ".js", ".ts", ".json"):
                hook_files.append(rel_path)
                if ext in (".py", ".sh", ".js", ".ts") and "test" not in rel_path.lower():
                    hook_code_files.append(rel_path)
            if ("test" in rel_path.lower() or "spec" in lower_name or ".bench" in rel_path.lower()) and ext in CODE_ONLY_EXTENSIONS:
                test_files.append(rel_path)
            if ext == ".jsonl" or "transcript" in lower_name or lower_name.endswith(".log"):
                if len(runtime_artifacts) < 20:
                    runtime_artifacts.append(rel_path)

            if fsize > MAX_FILE_BYTES or fsize == 0:
                continue

            # Config files: check MCP config & secrets only (no generic code regexes)
            if ext in CONFIG_EXTENSIONS or lower_name.startswith(".env"):
                try:
                    cfg_text = fpath.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if CODE_SIGNAL_PATTERNS["mcp_signal"][0].search(cfg_text):
                    signal_counts["mcp_signal"] += 1
                    if len(signal_files["mcp_signal"]) < 8:
                        signal_files["mcp_signal"].append(rel_path)
                if _has_secret(cfg_text, rel_path):
                    signal_counts["hardcoded_secret_suspect"] += 1
                    if len(signal_files["hardcoded_secret_suspect"]) < 8:
                        signal_files["hardcoded_secret_suspect"].append(rel_path)
                continue

            if scanned_code_files >= MAX_FILES_PER_REPO or ext not in CODE_ONLY_EXTENSIONS:
                continue

            scanned_code_files += 1
            try:
                content = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            # Skip regex pattern definition lines (e.g. scanner self-reference) to avoid false positives
            filtered_content = "\n".join(
                ln for ln in content.splitlines() if "re.compile(" not in ln
            )

            for sig_name, patterns in CODE_SIGNAL_PATTERNS.items():
                if any(pat.search(filtered_content) for pat in patterns):
                    signal_counts[sig_name] += 1
                    if len(signal_files[sig_name]) < 8:
                        signal_files[sig_name].append(rel_path)

            if _has_secret(content, rel_path):
                signal_counts["hardcoded_secret_suspect"] += 1
                if len(signal_files["hardcoded_secret_suspect"]) < 8:
                    signal_files["hardcoded_secret_suspect"].append(rel_path)

    if has_gh_workflows:
        signal_counts["ingress_schedule"] += 1

    git_info = _scan_git_info(repo_path)
    readme_title, readme_summary = _extract_readme_summary(repo_path)

    corpus = f"{repo_path.name} {readme_title} {readme_summary} {' '.join(skill_files[:5])}".lower()
    domain_scores: dict[str, int] = {}
    for dom, kws in DOMAIN_KEYWORDS.items():
        score = sum(1 for kw in kws if kw in corpus)
        if score > 0:
            domain_scores[dom] = score
    purpose_domain = max(domain_scores, key=domain_scores.get) if domain_scores else "General Software / Automation"

    last_modified_iso = (
        dt.datetime.fromtimestamp(latest_mtime, tz=dt.timezone.utc).isoformat()
        if latest_mtime > 0
        else None
    )

    agent_units = _extract_agent_units(repo_path.name, signal_files, hook_code_files)

    return {
        "name": repo_path.name,
        "path": str(repo_path),
        "total_files": total_files,
        "scanned_files": scanned_code_files,
        "extensions": dict(sorted(extensions.items(), key=lambda x: -x[1])[:8]),
        "signals": signal_counts,
        "signal_files": {k: v for k, v in signal_files.items() if v},
        "agent_units": agent_units,
        "harness_files": harness_files[:15],
        "skill_files": skill_files[:30],
        "hook_files": hook_files[:20],
        "hook_code_files": hook_code_files[:20],
        "app_markers": app_markers[:10],
        "test_files": test_files[:20],
        "runtime_artifacts": runtime_artifacts[:20],
        "has_readme": has_readme,
        "has_env_example": has_env_example,
        "has_packaging": has_packaging,
        "readme_title": readme_title,
        "readme_summary": readme_summary,
        "purpose_domain": purpose_domain,
        "git": git_info,
        "last_modified": last_modified_iso,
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
        skills = 0
        hooks = 0
        mcps = 0
        sessions = 0
        for root, dirs, files in os.walk(path):
            dirs[:] = sorted(
                d for d in dirs if d not in SKIP_DIRS and d not in ("cache", "Cache", "blob_storage", "GPUCache", "tmp")
            )
            depth = len(Path(root).relative_to(path).parts)
            if depth > 5:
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
        eco["details"][name] = {
            "skills": skills,
            "hooks": hooks,
            "mcp_configs": mcps,
            "session_logs": sessions,
        }

    return eco


def discover_all(roots: list[Path], include_home: bool = True, machine_label: str | None = None) -> dict[str, Any]:
    """Discover all repositories under given root directories plus optional home ecosystem."""
    repos: list[dict[str, Any]] = []
    seen: set[str] = set()

    for root in roots:
        resolved = root.expanduser().resolve()
        if not resolved.exists():
            continue
        children = [
            p
            for p in sorted(resolved.iterdir())
            if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP_DIRS
        ]
        child_has_repos = any(
            (c / ".git").exists()
            or (c / "README.md").exists()
            or (c / "package.json").exists()
            or (c / "pyproject.toml").exists()
            for c in children
        )

        targets = children if child_has_repos else [resolved]
        for target in targets:
            key = str(target.resolve())
            if key in seen:
                continue
            seen.add(key)
            repos.append(scan_repository(target))

    home_eco = scan_home_ecosystem() if include_home else None
    return {
        "schema_version": "1.1",
        "scanned_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
        "machine": {
            "label": machine_label or platform.node() or "local-machine",
            "os": platform.system(),
            "arch": platform.machine(),
        },
        "roots": [str(r.expanduser().resolve()) for r in roots],
        "repositories": repos,
        "home_ecosystem": home_eco,
    }
