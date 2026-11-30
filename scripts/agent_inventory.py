"""Read-only inventory of a multi-agent system before consolidation.

The scanner walks one root directory and finds agent units: directories that
carry their own instructions, skills or subagent definitions. For each unit it
records instructions, skills, subagent definitions, tool configuration and
content files. Across units it reports what a consolidation has to decide:
duplicate files, skill name collisions, overlapping skill descriptions,
instruction lines repeated in several prompts, domain coverage, and, from an
optional trace file, which agents run one after another.

It never writes inside the scanned root, never follows a symbolic link and
never opens files whose names suggest credentials.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

SCHEMA_VERSION = 1

INSTRUCTION_NAMES = {
    "AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursorrules", "SYSTEM.md",
    "system-prompt.md", "system_prompt.md", "prompt.md", "instructions.md",
}
SKILL_ROOTS = ("skills", ".claude/skills", ".agents/skills", ".codex/skills", ".gemini/skills")
SUBAGENT_ROOTS = (".claude/agents", ".codex/agents", ".gemini/agents", "agents")
TOOL_CONFIGS = (".mcp.json", "mcp.json", ".codex/config.toml", ".gemini/settings.json", "opencode.json")
CONTENT_SUFFIXES = {
    ".md", ".markdown", ".txt", ".rst", ".pdf", ".docx", ".doc", ".odt", ".rtf",
    ".pptx", ".xlsx", ".xls", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml",
    ".html", ".htm",
}
KNOWLEDGE_DIRS = {
    "knowledge", "knowledge-base", "knowledge_base", "kb", "wissen", "docs",
    "references", "reference", "sources", "context", "data",
}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist", "build"}
SENSITIVE = re.compile(
    r"(^\.env($|\.)|\.secrets?$|^secrets?(\.|$)|credential|\.pem$|\.key$|\.p12$|\.pfx$|id_rsa|token|password|\.netrc$)",
    re.I,
)
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
WORD = re.compile(r"[a-zäöüß0-9]+", re.I)
STOPWORDS = frozenset(
    "a an and are as at be by for from in into is it of on or the to use used uses using when with not "
    "this that these those which who what der die das und oder für mit von zu im in ist ein eine einen "
    "wenn nicht bei auf aus als".split()
)
MIN_SHARED_LINE = 40


@dataclass
class Unit:
    path: str
    parent: str | None = None
    markers: list[str] = field(default_factory=list)
    instructions: list[dict] = field(default_factory=list)
    skills: list[dict] = field(default_factory=list)
    subagents: list[dict] = field(default_factory=list)
    tools: list[dict] = field(default_factory=list)
    content: list[dict] = field(default_factory=list)
    skipped_sensitive: list[str] = field(default_factory=list)
    domain: str = "unassigned"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _frontmatter(text: str) -> dict[str, str]:
    match = FRONTMATTER.match(text.replace("\r\n", "\n"))
    if not match:
        return {}
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if line[:1] in (" ", "\t", "#") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        fields[key.strip()] = value
    return fields


def _tokens(text: str) -> int:
    """Rough token estimate: four characters per token."""
    return (len(text) + 3) // 4


def _is_sensitive(name: str) -> bool:
    return bool(SENSITIVE.search(name))


def _rel(root: Path, path: Path) -> str:
    return PurePosixPath(path.relative_to(root)).as_posix() or "."


def _has_skill_dir(directory: Path) -> bool:
    for name in SKILL_ROOTS:
        base = directory / name
        if base.is_dir() and not base.is_symlink() and any(base.glob("*/SKILL.md")):
            return True
    return False


def _has_subagents(directory: Path) -> bool:
    for name in SUBAGENT_ROOTS:
        base = directory / name
        if base.is_dir() and not base.is_symlink():
            for path in base.glob("*.md"):
                if _frontmatter(_text(path)).get("name") or name != "agents":
                    return True
    return False


def _instruction_files(directory: Path) -> list[Path]:
    """Exact-name matches; a case-insensitive file system must not turn claude.md into CLAUDE.md."""
    try:
        entries = list(directory.iterdir())
    except OSError:
        return []
    return sorted(p for p in entries if p.name in INSTRUCTION_NAMES and p.is_file() and not p.is_symlink())


def unit_markers(directory: Path) -> list[str]:
    markers = [p.name for p in _instruction_files(directory)]
    if _has_skill_dir(directory):
        markers.append("skills")
    if _has_subagents(directory):
        markers.append("subagents")
    return markers


def _walk_dirs(root: Path, max_depth: int):
    stack = [(root, 0)]
    while stack:
        directory, depth = stack.pop()
        yield directory, depth
        if depth >= max_depth:
            continue
        try:
            children = sorted(directory.iterdir(), reverse=True)
        except OSError:
            continue
        for child in children:
            if child.is_dir() and not child.is_symlink() and child.name not in SKIP_DIRS:
                if not child.name.startswith(".") or child.name in {".claude", ".agents", ".codex", ".gemini"}:
                    stack.append((child, depth + 1))


def find_units(root: Path, max_depth: int) -> list[Path]:
    units = []
    for directory, _depth in _walk_dirs(root, max_depth):
        parts = directory.relative_to(root).parts
        # Skill and subagent folders belong to the unit above them.
        if any(part in {"skills", ".claude", ".agents", ".codex", ".gemini"} for part in parts):
            continue
        if parts and parts[-1] == "agents" and _has_subagents(directory.parent):
            continue
        if unit_markers(directory):
            units.append(directory)
    return sorted(units)


def _owner(path: Path, units: list[Path]) -> Path | None:
    best = None
    for unit in units:
        if path == unit or unit in path.parents:
            if best is None or len(unit.parts) > len(best.parts):
                best = unit
    return best


def _domain_for(relpath: str, rules: dict[str, list[str]]) -> str | None:
    for domain, patterns in rules.items():
        for pattern in patterns:
            if fnmatch.fnmatch(relpath, pattern) or fnmatch.fnmatch(relpath + "/", pattern):
                return domain
    return None


def scan(root: Path, *, max_depth: int = 4, domain_rules: dict[str, list[str]] | None = None) -> dict:
    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")
    rules = domain_rules or {}
    unit_paths = find_units(root, max_depth)
    units: dict[Path, Unit] = {}
    for path in unit_paths:
        parent = _owner(path.parent, unit_paths) if path != root else None
        units[path] = Unit(
            path=_rel(root, path),
            parent=_rel(root, parent) if parent else None,
            markers=unit_markers(path),
        )
    claimed: set[Path] = set()

    for path, unit in units.items():
        for file in _instruction_files(path):
            text = _text(file)
            unit.instructions.append({
                "path": _rel(root, file), "lines": len(text.splitlines()),
                "tokens": _tokens(text), "sha256": _sha256(file),
            })
            claimed.add(file)
        for base_name in SKILL_ROOTS:
            base = path / base_name
            if not base.is_dir() or base.is_symlink():
                continue
            for skill_file in sorted(base.glob("*/SKILL.md")):
                if skill_file.is_symlink():
                    continue
                text = _text(skill_file)
                meta = _frontmatter(text)
                references = sorted(
                    p for p in skill_file.parent.rglob("*") if p.is_file() and not p.is_symlink() and p != skill_file
                )
                unit.skills.append({
                    "name": meta.get("name") or skill_file.parent.name,
                    "description": meta.get("description", ""),
                    "path": _rel(root, skill_file),
                    "lines": len(text.splitlines()), "tokens": _tokens(text),
                    "sha256": _sha256(skill_file),
                    "files": len(references),
                })
                claimed.add(skill_file)
                claimed.update(references)
        for base_name in SUBAGENT_ROOTS:
            base = path / base_name
            if not base.is_dir() or base.is_symlink():
                continue
            for agent_file in sorted(base.glob("*.md")):
                meta = _frontmatter(_text(agent_file))
                if base_name == "agents" and not meta.get("name"):
                    continue
                text = _text(agent_file)
                unit.subagents.append({
                    "name": meta.get("name") or agent_file.stem,
                    "description": meta.get("description", ""),
                    "tools": meta.get("tools", ""),
                    "path": _rel(root, agent_file), "tokens": _tokens(text),
                    "sha256": _sha256(agent_file),
                })
                claimed.add(agent_file)
        for config_name in TOOL_CONFIGS:
            config = path / config_name
            if not config.is_file() or config.is_symlink():
                continue
            entry = {"path": _rel(root, config), "servers": []}
            if config.suffix == ".json":
                try:
                    data = json.loads(_text(config) or "{}")
                    servers = data.get("mcpServers") or data.get("mcp") or {}
                    if isinstance(servers, dict):
                        entry["servers"] = sorted(servers)
                except (json.JSONDecodeError, AttributeError):
                    entry["error"] = "unreadable JSON"
            else:
                entry["servers"] = sorted(set(re.findall(r"^\[mcp_servers\.([^\]]+)\]", _text(config), re.M)))
            unit.tools.append(entry)
            claimed.add(config)

    for directory, _depth in _walk_dirs(root, 64):
        try:
            files = sorted(p for p in directory.iterdir() if p.is_file())
        except OSError:
            continue
        for file in files:
            if file.is_symlink() or file in claimed:
                continue
            owner = _owner(file, unit_paths)
            if owner is None:
                continue
            if any(part.startswith(".") for part in file.relative_to(owner).parts[:-1]):
                continue  # host configuration folders are not knowledge
            unit = units[owner]
            relpath = _rel(root, file)
            if _is_sensitive(file.name):
                unit.skipped_sensitive.append(relpath)
                continue
            if file.suffix.lower() not in CONTENT_SUFFIXES:
                continue
            inside = file.relative_to(owner).parts[:-1]
            unit.content.append({
                "path": relpath, "bytes": file.stat().st_size, "sha256": _sha256(file),
                "knowledge_dir": any(part.lower() in KNOWLEDGE_DIRS for part in inside),
                "domain": _domain_for(relpath, rules),
            })

    for path, unit in units.items():
        assigned = _domain_for(unit.path, rules)
        if assigned is None:
            votes = Counter(item["domain"] for item in unit.content if item["domain"])
            assigned = votes.most_common(1)[0][0] if votes else "unassigned"
        unit.domain = assigned
    return _report(root, list(units.values()), rules)


def _words(text: str) -> set[str]:
    return {w.lower() for w in WORD.findall(text) if len(w) > 2 and w.lower() not in STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _report(root: Path, units: list[Unit], rules: dict[str, list[str]]) -> dict:
    by_hash: dict[str, list[str]] = defaultdict(list)
    owner_of: dict[str, str] = {}
    for unit in units:
        for item in unit.content:
            by_hash[item["sha256"]].append(item["path"])
            owner_of[item["path"]] = unit.path
    duplicates = []
    for digest, paths in sorted(by_hash.items()):
        owners = {owner_of[p] for p in paths}
        if len(owners) > 1:
            duplicates.append({"sha256": digest, "paths": sorted(paths), "units": sorted(owners)})

    skill_index: dict[str, list[dict]] = defaultdict(list)
    for unit in units:
        for skill in unit.skills:
            skill_index[skill["name"]].append({"unit": unit.path, "sha256": skill["sha256"], "path": skill["path"]})
    collisions = []
    for name, entries in sorted(skill_index.items()):
        if len({e["unit"] for e in entries}) > 1:
            collisions.append({
                "name": name, "identical": len({e["sha256"] for e in entries}) == 1,
                "paths": sorted(e["path"] for e in entries),
            })

    flat = [(u.path, s) for u in units for s in u.skills if s["description"]]
    overlaps = []
    for i, (unit_a, skill_a) in enumerate(flat):
        for unit_b, skill_b in flat[i + 1:]:
            if skill_a["name"] == skill_b["name"]:
                continue
            score = _jaccard(_words(skill_a["description"]), _words(skill_b["description"]))
            if score >= 0.5:
                overlaps.append({"a": skill_a["path"], "b": skill_b["path"], "similarity": round(score, 2)})
    overlaps.sort(key=lambda o: (-o["similarity"], o["a"], o["b"]))

    line_units: dict[str, set[str]] = defaultdict(set)
    for unit in units:
        for instruction in unit.instructions:
            for line in _text(root / instruction["path"]).splitlines():
                normalized = " ".join(line.strip().lstrip("-*#> ").split())
                if len(normalized) >= MIN_SHARED_LINE:
                    line_units[normalized].add(unit.path)
    repeated = sorted(
        ({"line": line, "units": sorted(owners)} for line, owners in line_units.items() if len(owners) > 1),
        key=lambda r: (-len(r["units"]), r["line"]),
    )

    servers = Counter(s for u in units for t in u.tools for s in t["servers"])
    domains: dict[str, dict] = {}
    for unit in units:
        entry = domains.setdefault(unit.domain, {"units": [], "content_files": 0, "content_bytes": 0})
        entry["units"].append(unit.path)
    for unit in units:
        for item in unit.content:
            entry = domains.setdefault(item["domain"] or "unassigned", {"units": [], "content_files": 0, "content_bytes": 0})
            entry["content_files"] += 1
            entry["content_bytes"] += item["bytes"]

    always_loaded = sum(i["tokens"] for u in units for i in u.instructions)
    return {
        "schema_version": SCHEMA_VERSION,
        "root": str(root),
        "domain_rules": rules,
        "summary": {
            "units": len(units),
            "skills": sum(len(u.skills) for u in units),
            "subagent_definitions": sum(len(u.subagents) for u in units),
            "tool_servers": len(servers),
            "content_files": sum(len(u.content) for u in units),
            "instruction_tokens_total": always_loaded,
            "duplicate_file_groups": len(duplicates),
            "skill_name_collisions": len(collisions),
            "skill_description_overlaps": len(overlaps),
            "repeated_instruction_lines": len(repeated),
            "skipped_sensitive_files": sum(len(u.skipped_sensitive) for u in units),
        },
        "units": [unit.__dict__ for unit in units],
        "domains": domains,
        "tool_servers": dict(sorted(servers.items())),
        "duplicates": duplicates,
        "skill_collisions": collisions,
        "skill_overlaps": overlaps,
        "repeated_instruction_lines": repeated,
    }


def co_occurrence(trace_path: Path) -> list[dict]:
    """Share of sessions in which agent A ran directly before agent B.

    Each JSONL line carries ``session`` and ``agent``, optionally ``order``
    or ``ts``. Lines without session or agent are ignored.
    """
    sessions: dict[str, list[tuple]] = defaultdict(list)
    for number, line in enumerate(trace_path.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or not event.get("session") or not event.get("agent"):
            continue
        key = event.get("order", event.get("ts", number))
        rank = (0, float(key), "") if isinstance(key, (int, float)) and not isinstance(key, bool) else (1, 0.0, str(key))
        sessions[str(event["session"])].append((rank, number, str(event["agent"])))
    pairs: Counter[tuple[str, str]] = Counter()
    for events in sessions.values():
        ordered = [agent for _key, _n, agent in sorted(events)]
        seen = set()
        for first, second in zip(ordered, ordered[1:]):
            if first != second and (first, second) not in seen:
                seen.add((first, second))
                pairs[(first, second)] += 1
    total = len(sessions) or 1
    return [
        {"first": a, "then": b, "sessions": count, "share": round(count / total, 3)}
        for (a, b), count in sorted(pairs.items(), key=lambda item: (-item[1], item[0]))
    ]


def markdown(report: dict) -> str:
    s = report["summary"]
    out = [
        "# Agent system inventory", "",
        f"Root: `{report['root']}`", "",
        "## Summary", "",
        f"- Agent units: {s['units']}",
        f"- Skills: {s['skills']}; subagent definitions: {s['subagent_definitions']}; tool servers: {s['tool_servers']}",
        f"- Content files: {s['content_files']}; skipped sensitive files: {s['skipped_sensitive_files']}",
        f"- Always-loaded instruction text across all units: about {s['instruction_tokens_total']} tokens",
        f"- Duplicate file groups: {s['duplicate_file_groups']}; skill name collisions: {s['skill_name_collisions']}; "
        f"overlapping skill descriptions: {s['skill_description_overlaps']}; repeated instruction lines: {s['repeated_instruction_lines']}",
        "", "## Units", "",
        "| Unit | Parent | Domain | Instructions (tokens) | Skills | Subagents | Tool servers | Content files |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for unit in report["units"]:
        servers = sorted({srv for tool in unit["tools"] for srv in tool["servers"]})
        out.append(
            f"| `{unit['path']}` | {unit['parent'] or '-'} | {unit['domain']} | "
            f"{sum(i['tokens'] for i in unit['instructions'])} | {len(unit['skills'])} | {len(unit['subagents'])} | "
            f"{', '.join(servers) or '-'} | {len(unit['content'])} |"
        )
    out += ["", "## Domains", "", "| Domain | Units | Content files | Bytes |", "|---|---|---|---|"]
    for name, entry in sorted(report["domains"].items()):
        out.append(f"| {name} | {len(entry['units'])} | {entry['content_files']} | {entry['content_bytes']} |")
    sections = (
        ("Duplicate files across units", report["duplicates"], lambda d: f"- {', '.join(f'`{p}`' for p in d['paths'])}"),
        ("Skill name collisions", report["skill_collisions"],
         lambda c: f"- `{c['name']}` ({'identical' if c['identical'] else 'different content'}): {', '.join(f'`{p}`' for p in c['paths'])}"),
        ("Overlapping skill descriptions", report["skill_overlaps"],
         lambda o: f"- {o['similarity']}: `{o['a']}` and `{o['b']}`"),
        ("Instruction lines repeated in several units", report["repeated_instruction_lines"],
         lambda r: f"- {len(r['units'])} units: {r['line'][:160]}"),
        ("Agents that run one after another", report.get("co_occurrence", []),
         lambda p: f"- `{p['first']}` then `{p['then']}` in {p['sessions']} sessions ({p['share']:.0%})"),
    )
    for title, items, render in sections:
        out += ["", f"## {title}", ""]
        out += [render(item) for item in items[:50]] or ["None found."]
        if len(items) > 50:
            out.append(f"- ... {len(items) - 50} more in the JSON report")
    sensitive = [p for u in report["units"] for p in u["skipped_sensitive"]]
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


def _guard_output(root: Path, output: Path | None) -> None:
    if output is not None:
        resolved = output.resolve()
        if resolved == root or root in resolved.parents:
            raise ValueError(f"refusing to write inside the scanned root: {output}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only inventory of a multi-agent system.")
    parser.add_argument("root", type=Path, help="directory that contains the agents")
    parser.add_argument("--domains", type=Path, help="JSON file mapping domain names to path patterns")
    parser.add_argument("--traces", type=Path, help="JSONL file with one {session, agent[, order|ts]} event per line")
    parser.add_argument("--max-depth", type=int, default=4, help="directory depth searched for agent units")
    parser.add_argument("--json", type=Path, dest="json_out", help="write the JSON report here")
    parser.add_argument("--markdown", type=Path, dest="markdown_out", help="write the Markdown report here")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve()
        for output in (args.json_out, args.markdown_out):
            _guard_output(root, output)
        report = scan(root, max_depth=args.max_depth, domain_rules=_load_rules(args.domains))
        if args.traces:
            report["co_occurrence"] = co_occurrence(args.traces)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"agent-inventory: {error}", file=sys.stderr)
        return 2
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.markdown_out:
        args.markdown_out.write_text(markdown(report), encoding="utf-8")
    if not args.json_out and not args.markdown_out:
        sys.stdout.write(markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
