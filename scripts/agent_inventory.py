"""Read-only inventory of a multi-agent system before consolidation.

The scanner walks one root directory in a single pass and finds agent units:
directories that carry their own instructions, skills or subagent definitions.
For each unit it records instructions, skills, subagent definitions, host
commands and rules, tool servers and content files. Across units it reports
what a consolidation has to decide: identical and near-identical files, files
with the same name but different content, skill name collisions and drift,
overlapping skill descriptions, instruction lines repeated in several prompts,
references to missing paths, which units mention which content file, domain
coverage and, from an optional trace file, how often agents run and which run
directly after one another.

Guarantees: it never writes inside the scanned root, never follows a symbolic
link, never opens a file whose path suggests credentials, and records every
path it could not read instead of stopping. Tool configuration files are read
only to list server names; their values never appear in a report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import tomllib
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

SCHEMA_VERSION = 2

# Exact, case-sensitive names: a case-insensitive volume must not turn
# claude.md into CLAUDE.md.
STRONG_INSTRUCTIONS = {
    "AGENTS.md", "AGENT.md", "CLAUDE.md", "GEMINI.md", ".cursorrules",
    "SYSTEM.md", "system-prompt.md", "system_prompt.md",
}
WEAK_INSTRUCTIONS = {"prompt.md", "instructions.md"}
SKILL_ROOTS = ("skills", ".claude/skills", ".agents/skills", ".codex/skills", ".gemini/skills")
SUBAGENT_ROOTS = (".claude/agents", ".codex/agents", ".gemini/agents", "agents")
COMMAND_ROOTS = (".claude/commands", ".codex/prompts", ".gemini/commands")
RULE_ROOTS = (".cursor/rules",)
TOOL_CONFIGS = {
    ".mcp.json": "mcpServers", "mcp.json": "mcpServers", ".vscode/mcp.json": "servers",
    ".gemini/settings.json": "mcpServers", "opencode.json": "mcp", ".codex/config.toml": "mcp_servers",
}
CONTENT_SUFFIXES = {
    ".md", ".markdown", ".mdx", ".txt", ".rst", ".pdf", ".docx", ".doc", ".odt", ".rtf",
    ".pptx", ".xlsx", ".xls", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml",
    ".html", ".htm", ".xml",
}
TEXT_SUFFIXES = {".md", ".markdown", ".mdx", ".mdc", ".txt", ".rst", ".csv", ".tsv", ".json", ".jsonl",
                 ".yaml", ".yml", ".html", ".htm", ".xml", ".toml"}
KNOWLEDGE_DIRS = {
    "knowledge", "knowledge-base", "knowledge_base", "kb", "wissen", "docs",
    "references", "reference", "sources", "context", "data", "examples",
}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache",
             "dist", "build"}
SENSITIVE_DIR = re.compile(r"^(\.ssh|\.gnupg|\.aws|\.kube|\.?secrets?|\.?credentials?)$", re.I)
SENSITIVE_FILE = re.compile(
    r"(^\.env(\.(?!example$|sample$|template$)[^.]+)*$"
    r"|secret|credential|api[-_]?keys?\b|service[-_]?account|kubeconfig|^auth\.json$|^\.netrc$|^\.pgpass$"
    r"|\.(pem|key|p12|pfx|keystore|jks|kdbx)$|^id_(rsa|dsa|ecdsa|ed25519)$"
    r"|(access|refresh|oauth|auth|bearer|session)[-_]?tokens?\b|^tokens?\.(json|txt|ya?ml)$"
    r"|passwords?\.(txt|json|ya?ml|csv)$|private[-_]?keys?\b|(^|[-_.])sa[-_]?key|[-_]keys?\.(json|ya?ml|txt)$)",
    re.I,
)
FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
WORD = re.compile(r"[a-zäöüß0-9]+", re.I)
WORD_RUN = re.compile(r"[\w.-]+")
FILE_SUFFIX = re.compile(r"\.[A-Za-z]{2,5}$")
GENERIC_NAMES = {"readme.md", "index.md", "notes.md", "todo.md", "changelog.md", "license.md", "license.txt"}
PATH_REFERENCE = re.compile(r"`([^`\s]+/)`|\]\((?![a-z][\w+.-]*:)(?!#)([^)\s]+)\)", re.I)
STOPWORDS = frozenset(
    "a an and are as at be by can for from in into is it of on or should must will the to use used uses "
    "using when with not this that these those which who what der die das und oder für mit von zu im in "
    "ist ein eine einen wenn nicht bei auf aus als soll muss wird".split()
)
MIN_SHARED_CHARS = 12
MIN_SHARED_WORDS = 2
MAX_OVERLAPS_PER_SKILL = 5
MAX_TEXT_BYTES = 2_000_000


@dataclass
class Unit:
    path: str
    parent: str | None = None
    markers: list[str] = field(default_factory=list)
    domain: str = "unassigned"
    instructions: list[dict] = field(default_factory=list)
    skills: list[dict] = field(default_factory=list)
    subagents: list[dict] = field(default_factory=list)
    host_artifacts: list[dict] = field(default_factory=list)
    tools: list[dict] = field(default_factory=list)
    content: list[dict] = field(default_factory=list)
    skipped_sensitive: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _listing(directory: Path) -> set[str]:
    try:
        return set(os.listdir(directory))
    except OSError:
        return set()


def _safe(directory: Path, relative: str, *, want_dir: bool) -> Path | None:
    """Return directory/relative only if every component exists with that exact name and none is a link."""
    current = directory
    parts = relative.split("/")
    for index, part in enumerate(parts):
        if part not in _listing(current):
            return None
        current = current / part
        if current.is_symlink():
            return None
        last = index == len(parts) - 1
        if not last and not current.is_dir():
            return None
    if want_dir and not current.is_dir():
        return None
    if not want_dir and not current.is_file():
        return None
    return current


def _children(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []


def _compile_glob(pattern: str) -> re.Pattern[str]:
    """Segment-aware glob: ** spans directories, * and ? stay within one segment."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out))


def _frontmatter(text: str) -> dict[str, str]:
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    match = FRONTMATTER.match(text)
    if not match:
        return {}
    fields: dict[str, str] = {}
    lines = match.group(1).split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line or line[:1] in (" ", "\t", "#", "-") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if value in (">", "|", ">-", "|-", ">+", "|+", ""):
            block = []
            while i < len(lines) and (lines[i][:1] in (" ", "\t", "-") or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            filled = [b for b in block if b]
            items = [b[1:].strip().strip("\"'") for b in filled if b.startswith("-")]
            if items and len(items) == len(filled):
                value = ", ".join(items)
            else:
                value = ("\n" if value.startswith("|") else " ").join(filled)
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif value.startswith("[") and value.endswith("]"):
            value = ", ".join(v.strip().strip("\"'") for v in value[1:-1].split(",") if v.strip())
        fields[key.strip()] = value
    return fields


def _tokens(text: str) -> int:
    """Rough token estimate: four characters per token."""
    return (len(text) + 3) // 4


def _words(text: str) -> set[str]:
    return {w.lower() for w in WORD.findall(text) if len(w) > 2 and w.lower() not in STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


class Scanner:
    def __init__(self, root: Path, max_depth: int | None, rules: dict[str, list[str]]):
        self.root = root
        self.max_depth = max_depth
        self.rules = [(domain, _compile_glob(p)) for domain, patterns in rules.items() for p in patterns]
        self.units: dict[str, Unit] = {}
        self.claimed: set[Path] = set()
        self.skipped_sensitive: set[str] = set()
        self.symlinks: set[str] = set()
        self.texts: dict[str, str] = {}
        self.coverage: dict[str, list] = {
            "unreadable": [], "skipped_symlinks": [], "possible_units": [], "units_below_max_depth": [],
            "units_inside_knowledge_folders": [], "skipped_dot_dirs": [], "skipped_sensitive_dirs": [],
            "files_outside_units": 0,
        }

    def rel(self, path: Path) -> str:
        return PurePosixPath(path.relative_to(self.root)).as_posix() or "."

    def unreadable(self, path: Path, error: OSError) -> None:
        self.coverage["unreadable"].append({"path": self.rel(path), "error": error.strerror or str(error)})

    def entries(self, directory: Path) -> list[os.DirEntry]:
        try:
            with os.scandir(directory) as iterator:
                return sorted(iterator, key=lambda e: e.name)
        except OSError as error:
            self.unreadable(directory, error)
            return []

    def read(self, path: Path) -> bytes | None:
        if self.sensitive(path):
            self.skipped_sensitive.add(self.rel(path))
            return None
        try:
            return path.read_bytes()
        except OSError as error:
            self.unreadable(path, error)
            return None

    def record(self, path: Path) -> dict | None:
        """Read a file once: size, raw and normalized SHA-256, and its text when it is text."""
        data = self.read(path)
        if data is None:
            return None
        info = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        info["normalized_sha256"] = info["sha256"]
        if path.suffix.lower() in TEXT_SUFFIXES or path.name in STRONG_INSTRUCTIONS | WEAK_INSTRUCTIONS:
            text = data.decode("utf-8", errors="replace")
            normalized = "\n".join(line.rstrip() for line in text.lstrip("\ufeff").replace("\r\n", "\n").split("\n")).strip()
            info["normalized_sha256"] = hashlib.sha256(normalized.encode("utf-8")).hexdigest() if normalized else None
            if len(data) <= MAX_TEXT_BYTES:
                self.texts[self.rel(path)] = text
        return info

    def sensitive(self, path: Path) -> bool:
        *dirs, name = path.relative_to(self.root).parts
        return any(SENSITIVE_DIR.match(d) for d in dirs) or bool(SENSITIVE_FILE.search(name))

    def domain_for(self, relpath: str) -> str | None:
        for domain, pattern in self.rules:
            if pattern.fullmatch(relpath):
                return domain
        return None

    # -- discovery ---------------------------------------------------------
    def skill_dirs(self, directory: Path) -> list[tuple[str, Path]]:
        found = []
        for base in SKILL_ROOTS:
            folder = _safe(directory, base, want_dir=True)
            if folder is None:
                continue
            for child in _children(folder):
                if child.is_symlink():
                    if (child / "SKILL.md").exists():
                        self.symlinks.add(self.rel(child))
                    continue
                if child.is_dir() and _safe(child, "SKILL.md", want_dir=False):
                    found.append((base, child))
        return found

    def subagent_files(self, directory: Path) -> list[Path]:
        found = []
        for base in SUBAGENT_ROOTS:
            folder = _safe(directory, base, want_dir=True)
            if folder is None:
                continue
            for path in _children(folder):
                if path.suffix != ".md":
                    continue
                if path.is_symlink():
                    self.symlinks.add(self.rel(path))
                    continue
                if not path.is_file():
                    continue
                if base == "agents":
                    data = self.read(path)
                    meta = _frontmatter(data.decode("utf-8", errors="replace")) if data is not None else {}
                    if not meta.get("name") or not (meta.get("description") or meta.get("tools")):
                        continue
                found.append(path)
        return found

    def walk(self) -> None:
        stack: list[tuple[Path, int, str | None, bool]] = [(self.root, 0, None, False)]
        while stack:
            directory, depth, owner, in_knowledge = stack.pop()
            entries = self.entries(directory)
            files = {e.name for e in entries if e.is_file(follow_symlinks=False)}
            strong = sorted(STRONG_INSTRUCTIONS & files)
            weak = sorted(WEAK_INSTRUCTIONS & files)
            skills = self.skill_dirs(directory)
            subagents = self.subagent_files(directory)
            rules = [p for base in RULE_ROOTS if (f := _safe(directory, base, want_dir=True))
                     for p in self.tree_files(f) if p.suffix == ".mdc"]
            commands = [p for base in COMMAND_ROOTS if (f := _safe(directory, base, want_dir=True))
                        for p in self.tree_files(f) if p.suffix in (".md", ".toml")]
            markers = (strong + sorted({f"skills:{base}" for base, _ in skills})
                       + sorted({f"subagents:{p.parent.relative_to(directory).as_posix()}" for p in subagents})
                       + (["rules:.cursor/rules"] if rules else []) + (["commands"] if commands else []))
            relpath = self.rel(directory)
            if markers:
                if self.max_depth is not None and depth > self.max_depth:
                    self.coverage["units_below_max_depth"].append({"path": relpath, "markers": markers})
                else:
                    unit = Unit(path=relpath, parent=owner, markers=markers + weak)
                    self.units[relpath] = unit
                    if in_knowledge:
                        self.coverage["units_inside_knowledge_folders"].append(relpath)
                    self.collect_unit(directory, unit, files, skills, subagents, rules, commands)
                    owner = relpath
            elif weak or any(_safe(directory, c, want_dir=False) for c in TOOL_CONFIGS):
                found = weak + [c for c in TOOL_CONFIGS if _safe(directory, c, want_dir=False)]
                self.coverage["possible_units"].append({"path": relpath, "markers": found})
            for entry in entries:
                path = Path(entry.path)
                if path in self.claimed:
                    continue
                if entry.is_symlink():
                    self.symlinks.add(self.rel(path))
                elif entry.is_dir(follow_symlinks=False):
                    # Host folders (.claude, .codex, ...) are read only through collect_unit.
                    if entry.name in SKIP_DIRS:
                        continue
                    if SENSITIVE_DIR.match(entry.name):
                        self.coverage["skipped_sensitive_dirs"].append(self.rel(path))
                        continue
                    if entry.name.startswith("."):
                        if entry.name not in {".claude", ".agents", ".codex", ".gemini", ".cursor", ".vscode", ".github"}:
                            self.coverage["skipped_dot_dirs"].append(self.rel(path))
                        continue
                    stack.append((path, depth + 1, owner, in_knowledge or entry.name.lower() in KNOWLEDGE_DIRS))
                elif entry.is_file(follow_symlinks=False):
                    if owner is None:
                        self.coverage["files_outside_units"] += 1
                    else:
                        self.collect_content(path, self.units[owner])

    def collect_unit(self, directory: Path, unit: Unit, files: set[str],
                     skills: list[tuple[str, Path]], subagents: list[Path], rules: list[Path],
                     commands: list[Path]) -> None:
        for name in sorted((STRONG_INSTRUCTIONS | WEAK_INSTRUCTIONS) & files):
            path = directory / name
            self.claimed.add(path)
            info = self.record(path)
            if info is None:
                continue
            text = self.texts.get(self.rel(path), "")
            unit.instructions.append({"path": self.rel(path), "lines": len(text.splitlines()),
                                      "tokens": _tokens(text), **info})
        if {"AGENTS.md", "CLAUDE.md"} <= files:
            agents_text = self.texts.get(self.rel(directory / "AGENTS.md"), "")
            claude_text = self.texts.get(self.rel(directory / "CLAUDE.md"), "")
            if "@AGENTS.md" not in claude_text and " ".join(agents_text.split()) != " ".join(claude_text.split()):
                unit.warnings.append("AGENTS.md and CLAUDE.md differ and CLAUDE.md does not import AGENTS.md")
        for _base, skill_dir in skills:
            skill_file = skill_dir / "SKILL.md"
            self.claimed.add(skill_dir)
            info = self.record(skill_file)
            if info is None:
                continue
            text = self.texts.get(self.rel(skill_file), "")
            meta = _frontmatter(text)
            name = meta.get("name") or skill_dir.name
            files_count = self.collect_skill_files(skill_dir, unit, skill_file)
            unit.skills.append({"name": name, "description": meta.get("description", ""),
                                "folder": self.rel(skill_dir), "path": self.rel(skill_file),
                                "lines": len(text.splitlines()), "tokens": _tokens(text),
                                "files": files_count, **info})
            if meta.get("name") and meta["name"] != skill_dir.name:
                unit.warnings.append(f"skill folder {self.rel(skill_dir)} declares the name {meta['name']}")
            if not meta.get("description"):
                unit.warnings.append(f"skill {self.rel(skill_file)} has no readable description")
        for path in subagents:
            self.claimed.add(path)
            info = self.record(path)
            if info is None:
                continue
            meta = _frontmatter(self.texts.get(self.rel(path), ""))
            unit.subagents.append({"name": meta.get("name") or path.stem, "description": meta.get("description", ""),
                                   "tools": meta.get("tools", ""), "model": meta.get("model", ""),
                                   "path": self.rel(path), "tokens": _tokens(self.texts.get(self.rel(path), "")), **info})
        for path in commands:
            info = self.record(path)
            if info is not None:
                unit.host_artifacts.append({"kind": "command", "path": self.rel(path),
                                            "tokens": _tokens(self.texts.get(self.rel(path), ""))})
        for path in rules:
            info = self.record(path)
            if info is not None:
                unit.host_artifacts.append({"kind": "rule", "path": self.rel(path),
                                            "tokens": _tokens(self.texts.get(self.rel(path), ""))})
        for relative, key in TOOL_CONFIGS.items():
            path = _safe(directory, relative, want_dir=False)
            if path is None:
                continue
            self.claimed.add(path)
            data = self.read(path)
            if data is None:
                continue
            entry = {"path": self.rel(path), "servers": [], "note": "may hold secret values; never copy it as is"}
            try:
                text = data.decode("utf-8", errors="replace")
                parsed = tomllib.loads(text) if path.suffix == ".toml" else json.loads(text or "{}")
                servers = parsed.get(key) if isinstance(parsed, dict) else None
                if isinstance(servers, dict):
                    entry["servers"] = sorted(str(name) for name in servers)
            except (ValueError, RecursionError):
                entry["error"] = "unreadable configuration"
            unit.tools.append(entry)

    def tree_files(self, folder: Path) -> list[Path]:
        """Regular files below folder, without following links or entering sensitive folders."""
        found, stack = [], [folder]
        while stack:
            current = stack.pop()
            for entry in self.entries(current):
                path = Path(entry.path)
                if entry.is_symlink():
                    self.symlinks.add(self.rel(path))
                elif entry.is_dir(follow_symlinks=False):
                    if SENSITIVE_DIR.match(entry.name):
                        self.coverage["skipped_sensitive_dirs"].append(self.rel(path))
                    elif entry.name not in SKIP_DIRS and not entry.name.startswith("."):
                        stack.append(path)
                elif entry.is_file(follow_symlinks=False):
                    found.append(path)
        return sorted(found)

    def collect_skill_files(self, skill_dir: Path, unit: Unit, skill_file: Path) -> int:
        files = [p for p in self.tree_files(skill_dir) if p != skill_file]
        for path in files:
            self.collect_content(path, unit, kind="skill-file")
        return len(files)

    def collect_content(self, path: Path, unit: Unit, kind: str = "content") -> None:
        relpath = self.rel(path)
        if self.sensitive(path):
            unit.skipped_sensitive.append(relpath)
            self.skipped_sensitive.add(relpath)
            return
        if path.suffix.lower() not in CONTENT_SUFFIXES:
            return
        info = self.record(path)
        if info is None:
            return
        unit_root = self.root / unit.path
        unit.content.append({
            "path": relpath, "name": path.name, "kind": kind, **info,
            "knowledge_dir": any(part.lower() in KNOWLEDGE_DIRS for part in path.relative_to(unit_root).parts[:-1]),
            "domain": self.domain_for(relpath),
        })


def scan(root: Path, *, max_depth: int | None = None, domain_rules: dict[str, list[str]] | None = None) -> dict:
    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")
    scanner = Scanner(root, max_depth, domain_rules or {})
    scanner.walk()
    scanner.coverage["skipped_symlinks"] = sorted(scanner.symlinks)
    unit_listed = {p for u in scanner.units.values() for p in u.skipped_sensitive}
    scanner.coverage["skipped_sensitive_other"] = sorted(scanner.skipped_sensitive - unit_listed)
    for unit in scanner.units.values():
        assigned = scanner.domain_for(unit.path)
        if assigned is None:
            votes = Counter(item["domain"] for item in unit.content if item["domain"])
            assigned = votes.most_common(1)[0][0] if votes else "unassigned"
        unit.domain = assigned
        for item in unit.content:
            if item["domain"] is None:
                item["domain"] = unit.domain
    return _report(scanner)


def _report(scanner: Scanner) -> dict:
    units = sorted(scanner.units.values(), key=lambda u: u.path)
    root = scanner.root
    files = [(u.path, item) for u in units for item in u.content]
    files += [(u.path, {**s, "kind": "subagent"}) for u in units for s in u.subagents]
    files += [(u.path, {**i, "kind": "instruction"}) for u in units for i in u.instructions]
    files += [(u.path, {**s, "kind": "skill"}) for u in units for s in u.skills]

    def grouped(key: str) -> dict[str, list[tuple[str, dict]]]:
        found: dict[str, list[tuple[str, dict]]] = defaultdict(list)
        for owner, item in files:
            if item["bytes"] > 0 and item.get(key) and item.get("normalized_sha256"):
                found[item[key]].append((owner, item))
        return found

    duplicates = [
        {"sha256": digest, "paths": sorted(i["path"] for _, i in members),
         "units": sorted({o for o, _ in members}), "kinds": sorted({i["kind"] for _, i in members})}
        for digest, members in sorted(grouped("sha256").items()) if len(members) > 1
    ]
    near = [
        {"paths": sorted(i["path"] for _, i in members), "units": sorted({o for o, _ in members}),
         "difference": "line endings, trailing spaces or byte order mark only"}
        for _digest, members in sorted(grouped("normalized_sha256").items())
        if len({i["sha256"] for _, i in members}) > 1
    ]
    by_name: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for owner, item in files:
        if item["kind"] in ("content", "skill-file") and item["name"].casefold() not in GENERIC_NAMES \
                and item.get("normalized_sha256"):
            by_name[item["name"].casefold()].append((owner, item))
    same_name = []
    for _name, members in sorted(by_name.items()):
        versions = {i["normalized_sha256"] for _, i in members}
        if len(versions) > 1 and len({o for o, _ in members}) > 1:
            same_name.append({"name": members[0][1]["name"], "versions": len(versions),
                              "paths": sorted(i["path"] for _, i in members)})

    skill_index: dict[str, list[dict]] = defaultdict(list)
    for unit in units:
        for skill in unit.skills:
            skill_index[skill["name"]].append({"unit": unit.path, **skill})
    collisions = []
    for name, entries in sorted(skill_index.items()):
        if len(entries) > 1:
            collisions.append({
                "name": name, "identical": len({e["normalized_sha256"] for e in entries}) == 1,
                "scope": "within one unit" if len({e["unit"] for e in entries}) == 1 else "across units",
                "paths": sorted(e["path"] for e in entries),
            })

    subagent_index: dict[str, list[dict]] = defaultdict(list)
    for unit in units:
        for sub in unit.subagents:
            subagent_index[sub["name"]].append({"unit": unit.path, **sub})
    for name, entries in sorted(subagent_index.items()):
        if len(entries) > 1:
            collisions.append({
                "name": name, "kind": "subagent", "identical": len({e["normalized_sha256"] for e in entries}) == 1,
                "scope": "within one unit" if len({e["unit"] for e in entries}) == 1 else "across units",
                "paths": sorted(e["path"] for e in entries),
            })

    flat = [s for u in units for s in u.skills if s["description"]]
    word_sets = [_words(s["description"]) for s in flat]
    per_skill: dict[str, list[dict]] = defaultdict(list)
    for i, a in enumerate(flat):
        for j in range(i + 1, len(flat)):
            b = flat[j]
            if a["name"] == b["name"]:
                continue
            score = _jaccard(word_sets[i], word_sets[j])
            if score >= 0.5:
                pair = {"a": a["path"], "b": b["path"], "similarity": round(score, 2)}
                per_skill[a["path"]].append(pair)
                per_skill[b["path"]].append(pair)
    kept: dict[tuple[str, str], dict] = {}
    for pairs in per_skill.values():
        for pair in sorted(pairs, key=lambda p: (-p["similarity"], p["a"], p["b"]))[:MAX_OVERLAPS_PER_SKILL]:
            kept[(pair["a"], pair["b"])] = pair
    overlaps = sorted(kept.values(), key=lambda o: (-o["similarity"], o["a"], o["b"]))

    line_units: dict[str, set[str]] = defaultdict(set)
    for unit in units:
        for instruction in unit.instructions:
            for line in scanner.texts.get(instruction["path"], "").splitlines():
                normalized = " ".join(line.strip().lstrip("-*#>0123456789. ").split())
                if len(normalized) >= MIN_SHARED_CHARS and len(normalized.split()) >= MIN_SHARED_WORDS:
                    line_units[normalized].add(unit.path)
    repeated = sorted(({"line": line, "units": sorted(owners)} for line, owners in line_units.items() if len(owners) > 1),
                      key=lambda r: (-len(r["units"]), r["line"]))

    # Which units mention which content file, by file name.
    names_to_paths: dict[str, list[str]] = defaultdict(list)
    for _owner, item in files:
        if item["kind"] in ("content", "skill-file") and len(item["name"]) >= 5:
            names_to_paths[item["name"].casefold()].append(item["path"])
    text_owner: dict[str, str] = {}
    instruction_paths: set[str] = set()
    for unit in units:
        for item in unit.instructions:
            text_owner[item["path"]] = unit.path
            instruction_paths.add(item["path"])
        for item in unit.skills + unit.subagents + unit.host_artifacts:
            text_owner[item["path"]] = unit.path
        for item in unit.content:
            if item["kind"] == "skill-file":
                text_owner[item["path"]] = unit.path
    referenced_by: dict[str, set[str]] = defaultdict(set)
    dangling = []
    for text_path, owner in sorted(text_owner.items()):
        text = scanner.texts.get(text_path, "")
        for token in {t for t in WORD_RUN.findall(text) if FILE_SUFFIX.search(t)}:
            for target in names_to_paths.get(token.casefold(), []):
                referenced_by[target].add(owner)
        if text_path in instruction_paths:
            base_dir = (root / text_path).parent
            for match in PATH_REFERENCE.finditer(text):
                target = (match.group(1) or match.group(2) or "").split("#")[0]
                if not target or target.startswith(("/", "~", "$", "<", "@")):
                    continue
                if not (base_dir / target).exists() and not (root / target).exists():
                    dangling.append({"in": text_path, "reference": target})
    for unit in units:
        for item in unit.content:
            item["referenced_by"] = sorted(referenced_by.get(item["path"], set()))

    servers = Counter(s for u in units for t in u.tools for s in t["servers"])
    domains: dict[str, dict] = {}
    for unit in units:
        domains.setdefault(unit.domain, {"units": [], "content_files": 0, "content_bytes": 0})["units"].append(unit.path)
    for unit in units:
        for item in unit.content:
            entry = domains.setdefault(item["domain"], {"units": [], "content_files": 0, "content_bytes": 0})
            entry["content_files"] += 1
            entry["content_bytes"] += item["bytes"]

    return {
        "schema_version": SCHEMA_VERSION,
        "root": str(root),
        "summary": {
            "units": len(units),
            "skills": sum(len(u.skills) for u in units),
            "subagent_definitions": sum(len(u.subagents) for u in units),
            "host_artifacts": sum(len(u.host_artifacts) for u in units),
            "tool_servers": len(servers),
            "content_files": sum(len(u.content) for u in units),
            "instruction_tokens_sum": sum(i["tokens"] for u in units for i in u.instructions),
            "description_tokens_sum": sum(_tokens(s["name"] + s["description"]) for u in units for s in u.skills + u.subagents),
            "duplicate_file_groups": len(duplicates),
            "near_identical_groups": len(near),
            "same_name_conflicts": len(same_name),
            "skill_name_collisions": len(collisions),
            "skill_description_overlaps": len(overlaps),
            "repeated_instruction_lines": len(repeated),
            "dangling_references": len(dangling),
            "skipped_sensitive_files": len(scanner.skipped_sensitive),
            "unreadable_paths": len(scanner.coverage["unreadable"]),
            "files_outside_units": scanner.coverage["files_outside_units"],
        },
        "coverage": scanner.coverage,
        "units": [asdict(unit) for unit in units],
        "domains": domains,
        "tool_servers": dict(sorted(servers.items())),
        "duplicates": duplicates,
        "near_identical": near,
        "same_name_conflicts": same_name,
        "skill_collisions": collisions,
        "skill_overlaps": overlaps,
        "repeated_instruction_lines": repeated,
        "dangling_references": dangling,
    }


# -- traces ---------------------------------------------------------------

def _order_value(event: dict) -> tuple[str, float] | None:
    for key in ("order", "ts"):
        value = event.get(key)
        if value is None:
            continue
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return ("number", float(value)) if math.isfinite(value) else None
        if isinstance(value, str):
            text = value.strip()
            try:
                number = float(text)
                return ("number", number) if math.isfinite(number) else None
            except ValueError:
                pass
            try:
                moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return None
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            return ("time", moment.timestamp())
        return None
    return None


def traces(trace_path: Path, report: dict | None = None) -> dict:
    """Usage per agent and direct successions, with shares relative to the first agent's sessions.

    Each JSONL line carries ``session`` and ``agent``, optionally ``order`` or
    ``ts``. A session is ordered by those keys only when every event has one of
    the same kind (numbers, or ISO-8601 times); otherwise it keeps file order
    and is counted as such.
    """
    sessions: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    dropped = 0
    for number, line in enumerate(trace_path.read_bytes().decode("utf-8", errors="replace").splitlines()):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            dropped += 1
            continue
        if not isinstance(event, dict) or event.get("session") is None or event.get("agent") is None:
            dropped += 1
            continue
        sessions[str(event["session"])].append((number, event))
    file_ordered = 0
    agent_sessions: dict[str, set[str]] = defaultdict(set)
    agent_events: Counter[str] = Counter()
    last_seen: dict[str, float] = {}
    pairs: Counter[tuple[str, str]] = Counter()
    for session, events in sessions.items():
        keys = [_order_value(event) for _n, event in events]
        if all(k is not None for k in keys) and len({k[0] for k in keys}) == 1:
            ranked = sorted(zip(keys, events), key=lambda item: (item[0][1], item[1][0]))
            ordered = [event for _k, (_n, event) in ranked]
        else:
            file_ordered += 1
            ordered = [event for _n, event in events]
        for key, (_n, event) in zip(keys, events):
            if key is not None and key[0] == "time":
                agent = str(event["agent"])
                last_seen[agent] = max(last_seen.get(agent, key[1]), key[1])
        agents = [str(event["agent"]) for event in ordered]
        for agent in agents:
            agent_sessions[agent].add(session)
            agent_events[agent] += 1
        seen = set()
        for first, second in zip(agents, agents[1:]):
            if first != second and (first, second) not in seen:
                seen.add((first, second))
                pairs[(first, second)] += 1
    total = len(sessions) or 1
    successions = [
        {"first": a, "then": b, "sessions": count,
         "share_of_first_sessions": round(count / len(agent_sessions[a]), 3),
         "share_of_all_sessions": round(count / total, 3)}
        for (a, b), count in pairs.items()
    ]
    successions.sort(key=lambda p: (-p["share_of_first_sessions"], -p["sessions"], p["first"], p["then"]))
    usage = {}
    for agent in sorted(agent_sessions):
        usage[agent] = {"sessions": len(agent_sessions[agent]), "events": agent_events[agent]}
        if agent in last_seen:
            usage[agent]["last_seen"] = datetime.fromtimestamp(last_seen[agent], timezone.utc).isoformat()
    result = {"sessions": len(sessions), "dropped_lines": dropped, "sessions_in_file_order": file_ordered,
              "usage": usage, "successions": successions}
    if report is not None:
        names: dict[str, set[str]] = defaultdict(set)
        for unit in report["units"]:
            names[unit["path"].casefold()].add(unit["path"])
            names[unit["path"].rsplit("/", 1)[-1].casefold()].add(unit["path"])
            for sub in unit["subagents"]:
                names[sub["name"].casefold()].add(f"{unit['path']} (subagent {sub['name']})")
        matched = {agent: sorted(names[agent.casefold()]) for agent in usage if names.get(agent.casefold())}
        used = {target for targets in matched.values() for target in targets}
        result["agent_to_unit"] = matched
        result["unmatched_trace_agents"] = [agent for agent in usage if agent not in matched]
        result["units_without_events"] = sorted(u["path"] for u in report["units"] if u["path"] not in used)
    return result


def co_occurrence(trace_path: Path) -> list[dict]:
    """Direct successions only."""
    return traces(trace_path)["successions"]


# -- output ---------------------------------------------------------------

def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _listed(title: str, items: list, render) -> list[str]:
    lines = ["", f"## {title}", ""]
    lines += [render(item) for item in items[:50]] or ["None found."]
    if len(items) > 50:
        lines.append(f"- ... {len(items) - 50} more in the JSON report")
    return lines


def markdown(report: dict) -> str:
    s = report["summary"]
    c = report["coverage"]
    out = [
        "# Agent system inventory", "",
        f"Root: `{report['root']}`", "",
        "## Summary", "",
        f"- Agent units: {s['units']}",
        f"- Skills: {s['skills']}; subagent definitions: {s['subagent_definitions']}; host commands and rules: "
        f"{s['host_artifacts']}; tool servers: {s['tool_servers']}",
        f"- Content files: {s['content_files']}; skipped as possibly sensitive: {s['skipped_sensitive_files']}; "
        f"unreadable paths: {s['unreadable_paths']}",
        f"- Sum of instruction text across all units: about {s['instruction_tokens_sum']} tokens "
        "(a routed system never loads all of it at once)",
        f"- Sum of skill and subagent descriptions: about {s['description_tokens_sum']} tokens "
        "(roughly what a folded agent sees before it loads any skill)",
        f"- Identical file groups: {s['duplicate_file_groups']}; near-identical: {s['near_identical_groups']}; "
        f"same name, different content: {s['same_name_conflicts']}",
        f"- Skill name collisions: {s['skill_name_collisions']}; overlapping skill descriptions: "
        f"{s['skill_description_overlaps']}; repeated instruction lines: {s['repeated_instruction_lines']}; "
        f"references to missing paths: {s['dangling_references']}",
        "", "## Coverage", "",
        "Check these before trusting the unit list.", "",
        f"- Unreadable paths: {len(c['unreadable'])}",
        f"- Symbolic links skipped: {len(c['skipped_symlinks'])}",
        f"- Possible units (only a generic prompt.md or instructions.md): {len(c['possible_units'])}",
        f"- Units below the depth limit, not scanned as units: {len(c['units_below_max_depth'])}",
        f"- Units inside a knowledge or examples folder: {len(c['units_inside_knowledge_folders'])}",
        f"- Hidden folders not scanned: {len(c['skipped_dot_dirs'])}; folders skipped as possibly sensitive: "
        f"{len(c['skipped_sensitive_dirs'])}; files outside every unit: {c['files_outside_units']}",
    ]
    details = (
        ("Unreadable", [f"`{i['path']}` ({i['error']})" for i in c["unreadable"]]),
        ("Possible units", [f"`{i['path']}` ({', '.join(i['markers'])})" for i in c["possible_units"]]),
        ("Below the depth limit", [f"`{i['path']}`" for i in c["units_below_max_depth"]]),
        ("Inside knowledge or examples folders", [f"`{p}`" for p in c["units_inside_knowledge_folders"]]),
        ("Symbolic links", [f"`{p}`" for p in c["skipped_symlinks"]]),
        ("Hidden folders", [f"`{p}`" for p in c["skipped_dot_dirs"]]),
        ("Possibly sensitive folders (not opened)", [f"`{p}`" for p in c["skipped_sensitive_dirs"]]),
    )
    for title, items in details:
        if items:
            out += ["", f"### {title}", ""] + [f"- {item}" for item in items[:50]]
            if len(items) > 50:
                out.append(f"- ... {len(items) - 50} more in the JSON report")
    out += ["", "## Units", "",
            "| Unit | Parent | Domain | Instruction tokens | Skills | Subagents | Tool servers | Content files | Warnings |",
            "|---|---|---|---|---|---|---|---|---|"]
    for unit in report["units"]:
        servers = sorted({srv for tool in unit["tools"] for srv in tool["servers"]})
        cells = (f"`{unit['path']}`", unit["parent"] or "-", unit["domain"],
                 sum(i["tokens"] for i in unit["instructions"]), len(unit["skills"]), len(unit["subagents"]),
                 ", ".join(servers) or "-", len(unit["content"]), "; ".join(unit["warnings"]) or "-")
        out.append("| " + " | ".join(_cell(v) for v in cells) + " |")
    out += ["", "## Domains", "", "| Domain | Units | Content files | Bytes |", "|---|---|---|---|"]
    for name, entry in sorted(report["domains"].items()):
        out.append(f"| {_cell(name)} | {len(entry['units'])} | {entry['content_files']} | {entry['content_bytes']} |")
    shared = [(i["path"], i["referenced_by"]) for u in report["units"] for i in u["content"] if len(i["referenced_by"]) > 1]
    out += _listed("Identical files", report["duplicates"],
                   lambda d: f"- {len(d['units'])} units: {', '.join(f'`{p}`' for p in d['paths'])}")
    out += _listed("Near-identical files", report["near_identical"],
                   lambda d: f"- {', '.join(f'`{p}`' for p in d['paths'])} ({d['difference']})")
    out += _listed("Same name, different content", report["same_name_conflicts"],
                   lambda d: f"- `{d['name']}`, {d['versions']} versions: {', '.join(f'`{p}`' for p in d['paths'])}")
    out += _listed("Skill and subagent name collisions", report["skill_collisions"],
                   lambda x: f"- {x.get('kind', 'skill')} `{x['name']}` ({x['scope']}, "
                             f"{'identical' if x['identical'] else 'different content'}): "
                             f"{', '.join(f'`{p}`' for p in x['paths'])}")
    out += _listed("Overlapping skill descriptions (shared words; a hint, not a verdict)", report["skill_overlaps"],
                   lambda o: f"- {o['similarity']}: `{o['a']}` and `{o['b']}`")
    out += _listed("Instruction lines repeated in several units", report["repeated_instruction_lines"],
                   lambda r: f"- {len(r['units'])} units: {r['line'][:160]}")
    out += _listed("References to missing paths", report["dangling_references"],
                   lambda d: f"- `{d['in']}` names `{d['reference']}`")
    out += _listed("Content files mentioned by several units", shared,
                   lambda pair: f"- `{pair[0]}`: {', '.join(pair[1])}")
    t = report.get("traces")
    if t:
        out += _listed("Agent usage from traces", list(t["usage"].items()),
                       lambda kv: f"- `{kv[0]}`: {kv[1]['sessions']} sessions, {kv[1]['events']} events"
                                  + (f", last seen {kv[1]['last_seen']}" if "last_seen" in kv[1] else ""))
        out += _listed("Agents that run directly after one another", t["successions"],
                       lambda p: f"- `{p['first']}` then `{p['then']}`: {p['sessions']} sessions, "
                                 f"{p['share_of_first_sessions']:.0%} of the sessions of `{p['first']}` "
                                 f"({p['share_of_all_sessions']:.0%} of all sessions)")
        out += _listed("Trace agents without a matching unit", t.get("unmatched_trace_agents", []), lambda a: f"- `{a}`")
        out += _listed("Units without trace events", t.get("units_without_events", []), lambda a: f"- `{a}`")
        out += ["", f"Trace sessions: {t['sessions']}; dropped lines: {t['dropped_lines']}; "
                    f"sessions kept in file order because order keys were missing or mixed: {t['sessions_in_file_order']}"]
    sensitive = sorted({p for u in report["units"] for p in u["skipped_sensitive"]}
                       | set(c.get("skipped_sensitive_other", [])))
    if sensitive:
        out += ["", "## Skipped as possibly sensitive (not opened)", ""] + [f"- `{p}`" for p in sensitive]
    return "\n".join(out) + "\n"


def _load_rules(path: Path | None) -> dict[str, list[str]]:
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    rules = data.get("domains", data) if isinstance(data, dict) else None
    if not isinstance(rules, dict) or not all(
        isinstance(k, str) and isinstance(v, list) and all(isinstance(p, str) for p in v) for k, v in rules.items()
    ):
        raise ValueError("domain rules must map each domain name to a list of path patterns")
    return rules


def _inside(root: Path, output: Path) -> bool:
    resolved = output.resolve()
    if resolved == root or root in resolved.parents:
        return True
    # Case-insensitive volumes: compare folded paths and real directory identities.
    folded_root, folded = str(root).casefold(), str(resolved).casefold()
    if folded == folded_root or folded.startswith(folded_root.rstrip("/") + "/"):
        return True
    for ancestor in (resolved.parent, *resolved.parent.parents):
        try:
            if ancestor.exists() and os.path.samefile(ancestor, root):
                return True
        except OSError:
            continue
    return False


def _check_output(root: Path, output: Path | None) -> None:
    if output is None:
        return
    if _inside(root, output):
        raise ValueError(f"refusing to write inside the scanned root: {output}")
    if output.is_dir():
        raise ValueError(f"output path is a directory: {output}")
    if not output.resolve().parent.is_dir():
        raise ValueError(f"output directory does not exist: {output.parent}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only inventory of a multi-agent system.")
    parser.add_argument("root", type=Path, help="directory that contains the agents")
    parser.add_argument("--domains", type=Path, help="JSON file mapping domain names to path patterns")
    parser.add_argument("--traces", type=Path, help="JSONL file with one {session, agent[, order|ts]} event per line")
    parser.add_argument("--max-depth", type=int, default=None, help="deepest directory level treated as a unit")
    parser.add_argument("--json", type=Path, dest="json_out", help="write the JSON report here")
    parser.add_argument("--markdown", type=Path, dest="markdown_out", help="write the Markdown report here")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve()
        for output in (args.json_out, args.markdown_out):
            _check_output(root, output)
        if args.traces and not args.traces.is_file():
            raise ValueError(f"trace file not found: {args.traces}")
        report = scan(root, max_depth=args.max_depth, domain_rules=_load_rules(args.domains))
        if args.traces:
            report["traces"] = traces(args.traces, report)
        if args.json_out:
            args.json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if args.markdown_out:
            args.markdown_out.write_text(markdown(report), encoding="utf-8")
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"agent-inventory: {error}", file=sys.stderr)
        return 2
    if not args.json_out and not args.markdown_out:
        sys.stdout.write(markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
