"""The agent inventory finds what a consolidation has to decide, without side effects."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import agent_inventory  # noqa: E402

HANDBOOK = "# Company handbook\n\nOpening hours are 9 to 17. Returns within 30 days.\n"
TONE = "Always answer in a friendly, plain tone and never promise delivery dates you cannot verify."


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def skill(name: str, description: str) -> str:
    return f"---\nname: {name}\ndescription: \"{description}\"\n---\n\n# {name}\n\nSteps.\n"


def build_system(root: Path) -> None:
    write(root / "CLAUDE.md", "# Orchestrator\n\nRoute each request to the right agent.\n")
    write(root / "marketing-social" / "AGENTS.md", f"# Social\n\n- {TONE}\n")
    write(root / "marketing-social" / "skills" / "newsletter" / "SKILL.md",
          skill("newsletter", "Use when a monthly marketing newsletter for subscribers must be drafted."))
    write(root / "marketing-social" / "knowledge" / "handbook.md", HANDBOOK)
    write(root / "marketing-social" / "knowledge" / "brand.md", "# Brand\n\nBlue and wool.\n")
    write(root / "marketing-social" / ".mcp.json", json.dumps({"mcpServers": {"crm": {}, "shop": {}}}))
    write(root / "wollhaus-shop" / "CLAUDE.md", f"# Shop\n\n{TONE}\n")
    write(root / "wollhaus-shop" / ".claude" / "skills" / "newsletter" / "SKILL.md",
          skill("newsletter", "Use when the Wollhaus shop newsletter about new yarns must be written."))
    write(root / "wollhaus-shop" / ".claude" / "skills" / "monthly-digest" / "SKILL.md",
          skill("monthly-digest", "Use when a monthly marketing newsletter for subscribers must be drafted quickly."))
    write(root / "wollhaus-shop" / ".claude" / "settings.json", "{}")
    write(root / "wollhaus-shop" / "docs" / "handbook.md", HANDBOOK)
    write(root / "wollhaus-shop" / ".env", "API_KEY=do-not-read\n")
    write(root / "wollhaus-shop" / "suppliers" / "credentials.json", "{\"secret\": 1}")
    write(root / "general" / "helper" / "notes.txt", "not an agent, only notes\n")
    write(root / "general" / "AGENTS.md", "# General questions\n")
    write(root / "general" / ".claude" / "agents" / "auditor.md",
          "---\nname: auditor\ndescription: Checks invoices.\ntools: Read\n---\nAudit.\n")
    write(root / "general" / "nested-bot" / "AGENTS.md", "# Nested\n")
    # A lower-case adapter note is documentation, not an agent prompt.
    write(root / "general" / "platform" / "claude.md", "# Notes about one host\n")


class InventoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "system"
        build_system(self.root)
        rules = {"marketing": ["marketing-*", "marketing-*/**"], "wollhaus": ["wollhaus-*", "wollhaus-*/**"],
                 "company": ["general", "general/**"]}
        self.report = agent_inventory.scan(self.root, domain_rules=rules)
        self.units = {u["path"]: u for u in self.report["units"]}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_finds_every_unit_with_its_parent_and_ignores_helper_folders(self) -> None:
        self.assertEqual({".", "general", "general/nested-bot", "marketing-social", "wollhaus-shop"}, set(self.units))
        self.assertEqual("general", self.units["general/nested-bot"]["parent"])
        self.assertEqual(".", self.units["marketing-social"]["parent"])
        self.assertIsNone(self.units["."]["parent"])

    def test_records_skills_subagents_and_tool_servers_per_unit(self) -> None:
        self.assertEqual({"newsletter", "monthly-digest"}, {s["name"] for s in self.units["wollhaus-shop"]["skills"]})
        self.assertEqual(["auditor"], [a["name"] for a in self.units["general"]["subagents"]])
        self.assertEqual(["crm", "shop"], self.units["marketing-social"]["tools"][0]["servers"])

    def test_reports_duplicates_collisions_overlaps_and_repeated_rules(self) -> None:
        self.assertEqual(1, len(self.report["duplicates"]))
        self.assertEqual(["marketing-social", "wollhaus-shop"], self.report["duplicates"][0]["units"])
        collision = self.report["skill_collisions"][0]
        self.assertEqual("newsletter", collision["name"])
        self.assertFalse(collision["identical"])
        self.assertTrue(any("monthly-digest" in o["b"] or "monthly-digest" in o["a"] for o in self.report["skill_overlaps"]))
        self.assertEqual([TONE], [r["line"] for r in self.report["repeated_instruction_lines"]])

    def test_assigns_domains_from_rules(self) -> None:
        self.assertEqual("marketing", self.units["marketing-social"]["domain"])
        self.assertEqual("company", self.units["general/nested-bot"]["domain"])
        self.assertEqual("unassigned", self.units["."]["domain"])
        self.assertIn("helper", "".join(c["path"] for c in self.units["general"]["content"]))

    def test_never_opens_credentials_or_host_settings(self) -> None:
        shop = self.units["wollhaus-shop"]
        self.assertEqual(["wollhaus-shop/.env", "wollhaus-shop/suppliers/credentials.json"], sorted(shop["skipped_sensitive"]))
        paths = [c["path"] for c in shop["content"]]
        self.assertNotIn("wollhaus-shop/.claude/settings.json", paths)
        self.assertNotIn("do-not-read", json.dumps(self.report))

    def test_unreadable_sensitive_file_does_not_break_the_scan(self) -> None:
        secret = self.root / "wollhaus-shop" / ".env"
        os.chmod(secret, 0)
        try:
            agent_inventory.scan(self.root)
        finally:
            os.chmod(secret, 0o600)

    def test_symlinks_are_not_followed(self) -> None:
        outside = Path(self.tmp.name) / "outside"
        write(outside / "AGENTS.md", "# Outside\n")
        write(outside / "secret-notes.md", "outside the tree\n")
        (self.root / "linked").symlink_to(outside, target_is_directory=True)
        (self.root / "general" / "link.md").symlink_to(outside / "secret-notes.md")
        report = agent_inventory.scan(self.root)
        self.assertNotIn("linked", {u["path"] for u in report["units"]})
        self.assertNotIn("outside the tree", json.dumps(report))
        contents = [c["path"] for u in report["units"] for c in u["content"]]
        self.assertNotIn("general/link.md", contents)
        self.assertEqual({"linked", "general/link.md"}, set(report["coverage"]["skipped_symlinks"]))

    def test_markdown_names_the_findings(self) -> None:
        text = agent_inventory.markdown(self.report)
        for phrase in ("Agent units: 5", "Skill name collisions", "skill `newsletter` (across units, different content)", "Skipped as possibly sensitive"):
            self.assertIn(phrase, text)


class RegressionTests(unittest.TestCase):
    """Defects reproduced by the adversarial review and the rehearsal."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / "system"
        self.root.mkdir()

    def tearDown(self) -> None:
        for path in self.base.rglob("*"):
            if not path.is_symlink():
                os.chmod(path, 0o700)
        self.tmp.cleanup()

    def scan(self, **kwargs) -> dict:
        return agent_inventory.scan(self.root, **kwargs)

    def test_symlinked_skill_folders_and_subagent_files_are_not_read(self) -> None:
        outside = self.base / "outside"
        write(outside / "ext" / "SKILL.md", skill("ext", "OUTSIDE_SKILL_MARKER"))
        write(outside / "agent.md", "---\nname: leak\ndescription: OUTSIDE_AGENT_MARKER\n---\n")
        write(self.root / "bot" / "AGENTS.md", "# Bot\n")
        (self.root / "bot" / "skills").mkdir()
        (self.root / "bot" / "skills" / "ext").symlink_to(outside / "ext", target_is_directory=True)
        (self.root / "bot" / ".claude" / "agents").mkdir(parents=True)
        (self.root / "bot" / ".claude" / "agents" / "leak.md").symlink_to(outside / "agent.md")
        text = json.dumps(self.scan())
        self.assertNotIn("OUTSIDE_SKILL_MARKER", text)
        self.assertNotIn("OUTSIDE_AGENT_MARKER", text)

    def test_symlinked_host_folder_is_not_followed(self) -> None:
        outside = self.base / "host"
        write(outside / "skills" / "x" / "SKILL.md", skill("x", "HOST_MARKER"))
        write(self.root / "bot" / "AGENTS.md", "# Bot\n")
        (self.root / "bot" / ".claude").symlink_to(outside, target_is_directory=True)
        self.assertNotIn("HOST_MARKER", json.dumps(self.scan()))

    def test_unreadable_files_and_folders_are_listed_and_the_scan_continues(self) -> None:
        write(self.root / "bot" / "AGENTS.md", "# Bot\n")
        write(self.root / "bot" / "docs" / "locked.md", "x\n")
        write(self.root / "bot" / "docs" / "open.md", "y\n")
        (self.root / "bot" / "hidden").mkdir()
        os.chmod(self.root / "bot" / "docs" / "locked.md", 0)
        os.chmod(self.root / "bot" / "hidden", 0)
        report = self.scan()
        unreadable = {item["path"] for item in report["coverage"]["unreadable"]}
        self.assertEqual({"bot/docs/locked.md", "bot/hidden"}, unreadable)
        self.assertEqual(["bot/docs/open.md"], [c["path"] for c in report["units"][0]["content"]])

    def test_credential_paths_are_skipped_and_ordinary_names_are_kept(self) -> None:
        write(self.root / "bot" / "AGENTS.md", "# Bot\n")
        secret = ["client_secret.json", "service-account.json", "prod-secrets.yaml", "api-keys.json", "auth.json",
                  "kubeconfig.yaml", "secrets/prod.yaml", "credentials/gcp.json", ".env.local", "oauth-token.json",
                  "my-passwords.txt", "db-password.txt", "private-key.json", "gcp-sa-key.json"]
        ordinary = ["token-pricing.md", "tokenizer-guide.md", "password-policy.md", ".env.example"]
        for name in secret + ordinary:
            write(self.root / "bot" / name, "value\n")
        report = self.scan()
        unit = report["units"][0]
        folders = [n for n in secret if "/" in n]
        self.assertEqual(sorted(f"bot/{n}" for n in secret if n not in folders), sorted(unit["skipped_sensitive"]))
        self.assertEqual(["bot/credentials", "bot/secrets"], sorted(report["coverage"]["skipped_sensitive_dirs"]))
        kept = {c["path"] for c in unit["content"]}
        self.assertTrue({f"bot/{n}" for n in ordinary if n.endswith(".md")} <= kept)

    def test_units_are_found_at_any_depth_and_a_depth_limit_is_reported(self) -> None:
        write(self.root / "CLAUDE.md", "# Root\n")
        write(self.root / "org" / "dept" / "team" / "group" / "bot" / "AGENTS.md", "# Deep\n")
        self.assertIn("org/dept/team/group/bot", {u["path"] for u in self.scan()["units"]})
        limited = self.scan(max_depth=2)
        self.assertEqual(["org/dept/team/group/bot"], [u["path"] for u in limited["coverage"]["units_below_max_depth"]])

    def test_a_team_folder_named_skills_and_generic_prompt_files(self) -> None:
        write(self.root / "teams" / "skills" / "recruiter" / "CLAUDE.md", "# Recruiter\n")
        write(self.root / "kb" / "howto" / "instructions.md", "Step 1 do x\n")
        report = self.scan()
        self.assertIn("teams/skills/recruiter", {u["path"] for u in report["units"]})
        self.assertEqual(["kb/howto"], [p["path"] for p in report["coverage"]["possible_units"]])

    def test_same_name_near_identical_and_drifted_skill_copies(self) -> None:
        for unit in ("a", "b", "c"):
            write(self.root / unit / "AGENTS.md", f"# {unit}\n")
        write(self.root / "a" / "docs" / "handbook.md", "Returns within 30 days.\n")
        (self.root / "b" / "docs").mkdir(parents=True)
        (self.root / "b" / "docs" / "handbook.md").write_bytes(b"Returns within 30 days.\r\n")
        write(self.root / "c" / "docs" / "handbook.md", "Returns within 14 days.\n")
        write(self.root / "a" / "skills" / "pricing" / "SKILL.md", skill("pricing", "Use when prices are needed."))
        write(self.root / "a" / ".claude" / "skills" / "pricing" / "SKILL.md", skill("pricing", "Use when prices change."))
        write(self.root / "a" / "docs" / "empty.md", "")
        write(self.root / "b" / "docs" / "empty.md", "")
        report = self.scan()
        self.assertEqual([["a/docs/handbook.md", "b/docs/handbook.md"]], [n["paths"] for n in report["near_identical"]])
        self.assertEqual(2, report["same_name_conflicts"][0]["versions"])
        self.assertEqual([], report["duplicates"])
        self.assertEqual("within one unit", report["skill_collisions"][0]["scope"])

    def test_frontmatter_with_bom_folded_text_lists_and_no_final_newline(self) -> None:
        write(self.root / "bot" / "AGENTS.md", "# Bot\n")
        write(self.root / "bot" / "skills" / "bom" / "SKILL.md", "\ufeff---\nname: bom\ndescription: With BOM.\n---\n")
        write(self.root / "bot" / "skills" / "folded" / "SKILL.md",
              "---\nname: folded\ndescription: >\n  Use when a long\n  text folds.\n---\nBody\n")
        write(self.root / "bot" / "skills" / "noeol" / "SKILL.md", "---\nname: noeol\ndescription: No newline.\n---")
        write(self.root / "bot" / ".claude" / "agents" / "lister.md",
              "---\nname: lister\ndescription: Lists.\ntools:\n  - Read\n  - Grep\n---\n")
        unit = self.scan()["units"][0]
        descriptions = {s["name"]: s["description"] for s in unit["skills"]}
        self.assertEqual({"bom": "With BOM.", "folded": "Use when a long text folds.", "noeol": "No newline."}, descriptions)
        self.assertEqual("Read, Grep", unit["subagents"][0]["tools"])

    def test_domain_patterns_respect_path_segments_and_content_inherits_the_unit_domain(self) -> None:
        write(self.root / "sales" / "AGENTS.md", "# Sales\n")
        write(self.root / "sales" / "kb" / "a.md", "a\n")
        write(self.root / "support" / "AGENTS.md", "# Support\n")
        write(self.root / "support" / "sales-notes" / "n.md", "n\n")
        report = self.scan(domain_rules={"sales": ["sales*", "*/sales*"], "support": ["support"]})
        units = {u["path"]: u for u in report["units"]}
        self.assertEqual("support", units["support"]["content"][0]["domain"])
        self.assertEqual("sales", units["sales"]["content"][0]["domain"])
        self.assertEqual(1, report["domains"]["support"]["content_files"])

    def test_dangling_routes_name_mismatch_and_diverging_host_prompts(self) -> None:
        write(self.root / "CLAUDE.md", "# Router\n\n- Events go to `events-planer/`.\n- Shop goes to `shop/`.\n")
        write(self.root / "shop" / "AGENTS.md", "# Shop\n\nNever post at weekends.\n")
        write(self.root / "shop" / "CLAUDE.md", "# Shop\n")
        write(self.root / "shop" / "skills" / "social-post" / "SKILL.md", skill("instagram-post", "Posts."))
        report = self.scan()
        self.assertEqual([{"in": "CLAUDE.md", "reference": "events-planer/"}], report["dangling_references"])
        warnings = " ".join(next(u for u in report["units"] if u["path"] == "shop")["warnings"])
        self.assertIn("declares the name instagram-post", warnings)
        self.assertIn("AGENTS.md and CLAUDE.md differ", warnings)

    def test_short_repeated_rules_are_found(self) -> None:
        for unit in ("a", "b", "c"):
            write(self.root / unit / "AGENTS.md", f"# {unit}\n\n- Keine Emojis.\n- Kurze Sätze, aktive Verben.\n")
        lines = {r["line"] for r in self.scan()["repeated_instruction_lines"]}
        self.assertEqual({"Keine Emojis.", "Kurze Sätze, aktive Verben."}, lines)

    def test_scan_time_grows_linearly_with_files(self) -> None:
        for unit in range(20):
            write(self.root / f"agent-{unit}" / "AGENTS.md", "# Agent\n")
            for index in range(150):
                write(self.root / f"agent-{unit}" / "kb" / f"f{index}.md", f"{unit}-{index}\n")
        import time
        start = time.perf_counter()
        report = self.scan()
        self.assertEqual(3000, report["summary"]["content_files"])
        self.assertLess(time.perf_counter() - start, 10)


class SecondReviewTests(unittest.TestCase):
    """Defects reproduced by the verification of the first fixes."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "system"
        self.root.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_long_lines_do_not_slow_the_scan(self) -> None:
        write(self.root / "bot" / "AGENTS.md", "# Bot\n" + "ab" * 200_000 + "\n")
        import time
        start = time.perf_counter()
        agent_inventory.scan(self.root)
        self.assertLess(time.perf_counter() - start, 5)

    def test_malformed_tool_configs_are_recorded_not_fatal(self) -> None:
        write(self.root / "a" / "AGENTS.md", "# A\n")
        write(self.root / "a" / ".mcp.json", '{"mcpServers": {"x": ' + "9" * 5000 + "}}")
        write(self.root / "b" / "AGENTS.md", "# B\n")
        write(self.root / "b" / ".mcp.json", "[" * 200_000)
        units = {u["path"]: u for u in agent_inventory.scan(self.root)["units"]}
        self.assertEqual("unreadable configuration", units["a"]["tools"][0]["error"])
        self.assertEqual("unreadable configuration", units["b"]["tools"][0]["error"])

    def test_sensitive_paths_are_never_read(self) -> None:
        write(self.root / "bot" / "AGENTS.md", "# Bot\n")
        write(self.root / "bot" / "agents" / "client_secret.md", "---\nname: s\ndescription: SECRET_A\n---\n")
        write(self.root / "bot" / "skills" / "secrets" / "SKILL.md", skill("secrets", "SECRET_B"))
        write(self.root / "bot" / "secrets" / "AGENTS.md", "SECRET_C\n")
        write(self.root / "bot" / "skills" / "ok" / "SKILL.md", skill("ok", "fine"))
        write(self.root / "bot" / "skills" / "ok" / ".secrets" / "config.json", "SECRET_D")
        opened = []
        original = Path.read_bytes
        def spy(path):
            opened.append(str(path))
            return original(path)
        Path.read_bytes = spy
        try:
            report = agent_inventory.scan(self.root)
        finally:
            Path.read_bytes = original
        self.assertEqual([], [p for p in opened if "secret" in p.lower()])
        self.assertNotIn("SECRET_", json.dumps(report))

    def test_subagent_collisions_and_identical_prompts_are_reported(self) -> None:
        for unit, text in (("a", "Audit invoices."), ("b", "Audit receipts.")):
            write(self.root / unit / "AGENTS.md", "# Same prompt\n")
            write(self.root / unit / ".claude" / "agents" / "auditor.md",
                  f"---\nname: auditor\ndescription: {text}\n---\n")
        report = agent_inventory.scan(self.root)
        self.assertEqual([("subagent", "auditor", False)],
                         [(c["kind"], c["name"], c["identical"]) for c in report["skill_collisions"]])
        self.assertEqual([["a/AGENTS.md", "b/AGENTS.md"]], [d["paths"] for d in report["duplicates"]])

    def test_blank_and_generic_files_are_not_conflicts(self) -> None:
        for unit in ("a", "b"):
            write(self.root / unit / "AGENTS.md", f"# {unit}\n")
            write(self.root / unit / "docs" / "README.md", f"Readme of {unit}\n")
        write(self.root / "a" / "docs" / "blank.md", "\n")
        write(self.root / "b" / "docs" / "blank.md", "  \r\n")
        report = agent_inventory.scan(self.root)
        self.assertEqual([], report["near_identical"])
        self.assertEqual([], report["same_name_conflicts"])

    def test_a_documentation_page_in_an_agents_folder_is_not_a_subagent(self) -> None:
        write(self.root / "docs" / "agents" / "overview.md", "---\nname: Overview\ntitle: Our agents\n---\n")
        self.assertEqual([], agent_inventory.scan(self.root)["units"])

    def test_dot_folders_and_files_outside_units_are_counted(self) -> None:
        write(self.root / ".hidden-bot" / "AGENTS.md", "# Hidden\n")
        write(self.root / "loose.md", "outside\n")
        write(self.root / "cmd" / ".claude" / "commands" / "git" / "commit.md", "Commit.\n")
        report = agent_inventory.scan(self.root)
        self.assertEqual([".hidden-bot"], report["coverage"]["skipped_dot_dirs"])
        self.assertEqual(1, report["coverage"]["files_outside_units"])
        self.assertEqual(["cmd/.claude/commands/git/commit.md"],
                         [a["path"] for u in report["units"] for a in u["host_artifacts"]])

    def test_symlinks_are_listed_once(self) -> None:
        outside = Path(self.tmp.name) / "outside"
        write(outside / "x" / "SKILL.md", skill("x", "x"))
        write(self.root / "bot" / "AGENTS.md", "# Bot\n")
        (self.root / "bot" / "skills").mkdir()
        (self.root / "bot" / "skills" / "x").symlink_to(outside / "x", target_is_directory=True)
        self.assertEqual(["bot/skills/x"], agent_inventory.scan(self.root)["coverage"]["skipped_symlinks"])

    def test_nan_orders_fall_back_to_file_order_and_last_seen_uses_every_timestamp(self) -> None:
        trace = Path(self.tmp.name) / "events.jsonl"
        trace.write_text("\n".join([
            '{"session": "n", "agent": "a", "order": NaN}', '{"session": "n", "agent": "b", "order": 1}',
            '{"session": "n", "agent": "c", "order": 0}',
            '{"session": "t", "agent": "a", "ts": "2026-11-30T10:00:05Z"}', '{"session": "t", "agent": "b"}',
        ]) + "\n", encoding="utf-8")
        result = agent_inventory.traces(trace)
        pairs = {(p["first"], p["then"]) for p in result["successions"]}
        self.assertEqual({("a", "b"), ("b", "c")}, pairs)
        self.assertEqual(2, result["sessions_in_file_order"])
        self.assertEqual("2026-11-30T10:00:05+00:00", result["usage"]["a"]["last_seen"])

    def test_missing_trace_file_fails_before_scanning(self) -> None:
        write(self.root / "bot" / "AGENTS.md", "# Bot\n")
        result = subprocess.run([sys.executable, str(ROOT / "scripts" / "agent-inventory"), str(self.root),
                                 "--traces", str(Path(self.tmp.name) / "missing.jsonl")], capture_output=True, text=True)
        self.assertEqual(2, result.returncode)
        self.assertIn("trace file not found", result.stderr)


class TraceTests(unittest.TestCase):
    def test_counts_direct_successions_per_session_in_numeric_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            trace = Path(directory) / "events.jsonl"
            events = [
                {"session": "s1", "agent": "lookup", "order": 9}, {"session": "s1", "agent": "shipping", "order": 10},
                {"session": "s2", "agent": "lookup", "order": 1}, {"session": "s2", "agent": "shipping", "order": 2},
                {"session": "s2", "agent": "lookup", "order": 3}, {"session": "s2", "agent": "shipping", "order": 4},
                {"session": "s3", "agent": "billing"}, {"agent": "no-session"},
            ]
            trace.write_text("\n".join(json.dumps(e) for e in events) + "\nnot json\n", encoding="utf-8")
            pairs = agent_inventory.co_occurrence(trace)
        self.assertEqual({"first": "lookup", "then": "shipping", "sessions": 2,
                          "share_of_first_sessions": 1.0, "share_of_all_sessions": 0.667}, pairs[0])


    def test_orders_by_number_or_time_and_falls_back_to_file_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            trace = Path(directory) / "events.jsonl"
            events = [
                {"session": 0, "agent": "lookup", "order": "9"}, {"session": 0, "agent": "shipping", "order": "10"},
                {"session": "t", "agent": "shipping", "ts": "2026-01-01T10:00:00+01:00"},
                {"session": "t", "agent": "lookup", "ts": "2026-01-01T09:30:00Z"},
                {"session": "m", "agent": "lookup", "ts": "2026-01-01T09:00:00Z"}, {"session": "m", "agent": "shipping"},
            ]
            trace.write_bytes(("\n".join(json.dumps(e) for e in events) + "\n").encode() + b"\xff\xfe broken\n")
            result = agent_inventory.traces(trace)
        pairs = {(p["first"], p["then"]): p["sessions"] for p in result["successions"]}
        # 10:00+01:00 is 09:00 UTC, so session t runs shipping first.
        self.assertEqual({("lookup", "shipping"): 2, ("shipping", "lookup"): 1}, pairs)
        self.assertEqual(1, result["sessions_in_file_order"])
        self.assertEqual(1, result["dropped_lines"])
        self.assertEqual("2026-01-01T09:30:00+00:00", result["usage"]["lookup"]["last_seen"])

    def test_joins_trace_agents_to_units(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "system"
            build_system(root)
            trace = Path(directory) / "events.jsonl"
            trace.write_text("\n".join(json.dumps(e) for e in (
                {"session": 1, "agent": "nested-bot"}, {"session": 1, "agent": "auditor"},
                {"session": 2, "agent": "ghost"})) + "\n", encoding="utf-8")
            report = agent_inventory.scan(root)
            result = agent_inventory.traces(trace, report)
        self.assertEqual(["general/nested-bot"], result["agent_to_unit"]["nested-bot"])
        self.assertEqual(["ghost"], result["unmatched_trace_agents"])
        self.assertIn("marketing-social", result["units_without_events"])


class CommandLineTests(unittest.TestCase):
    def test_refuses_to_write_inside_the_scanned_root_and_writes_reports_outside(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "system"
            build_system(root)
            command = [sys.executable, str(ROOT / "scripts" / "agent-inventory"), str(root)]
            inside = subprocess.run(command + ["--json", str(root / "report.json")], capture_output=True, text=True)
            self.assertEqual(2, inside.returncode)
            self.assertFalse((root / "report.json").exists())
            out = Path(directory) / "out"
            out.mkdir()
            done = subprocess.run(command + ["--json", str(out / "r.json"), "--markdown", str(out / "r.md")],
                                  capture_output=True, text=True)
            self.assertEqual(0, done.returncode, done.stderr)
            self.assertEqual(5, json.loads((out / "r.json").read_text())["summary"]["units"])

    def test_missing_output_folder_and_differently_cased_root_fail_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "system"
            build_system(root)
            command = [sys.executable, str(ROOT / "scripts" / "agent-inventory"), str(root)]
            missing = subprocess.run(command + ["--json", str(Path(directory) / "nope" / "r.json")],
                                     capture_output=True, text=True)
            self.assertEqual(2, missing.returncode)
            self.assertIn("does not exist", missing.stderr)
            if (Path(directory) / "SYSTEM").exists():  # case-insensitive volume
                cased = subprocess.run(command + ["--json", str(Path(directory) / "SYSTEM" / "r.json")],
                                       capture_output=True, text=True)
                self.assertEqual(2, cased.returncode)
                self.assertFalse((root / "r.json").exists())

    def test_rejects_malformed_domain_rules(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "system"
            build_system(root)
            rules = Path(directory) / "rules.json"
            rules.write_text(json.dumps({"domains": {"marketing": "marketing-*"}}))
            result = subprocess.run([sys.executable, str(ROOT / "scripts" / "agent-inventory"), str(root),
                                     "--domains", str(rules)], capture_output=True, text=True)
            self.assertEqual(2, result.returncode)
            self.assertIn("domain rules", result.stderr)


class ConsolidationGuidanceTests(unittest.TestCase):
    def read(self, relative: str) -> str:
        return " ".join((ROOT / relative).read_text(encoding="utf-8").split())

    def test_policy_states_the_default_and_the_three_conditions(self) -> None:
        policy = self.read("shared/policies/single-agent-loop.md")
        for phrase in ("Measured context bloat", "Disposable parallel work", "Selection or rule conflict", "Black-box verification", "Permission boundary",
                       "simplest pattern",
                       "keep the separate agent only if the folded version scores worse", "Split by context"):
            self.assertIn(phrase, policy)

    def test_skill_builds_the_evaluation_before_folding_one_unit_at_a_time(self) -> None:
        skill_text = self.read("skills/consolidating-agents/SKILL.md")
        for phrase in ("read-only", "agent-inventory", "Build the evaluation first", "Fold one change at a time",
                       "One change per comparison", "single agent loop policy", "C1", "Single design question"):
            self.assertIn(phrase, skill_text)

    def test_delegation_applies_the_separate_context_gate(self) -> None:
        self.assertIn("single-agent-loop.md", self.read("skills/dispatching-parallel-agents/SKILL.md"))
        self.assertIn("single-agent-loop.md", self.read("shared/policies/proportionality.md"))


if __name__ == "__main__":
    unittest.main()
