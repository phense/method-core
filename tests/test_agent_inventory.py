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
        self.assertNotIn("general/link.md", json.dumps(report))

    def test_markdown_names_the_findings(self) -> None:
        text = agent_inventory.markdown(self.report)
        for phrase in ("Agent units: 5", "Skill name collisions", "`newsletter` (different content)", "Skipped as possibly sensitive"):
            self.assertIn(phrase, text)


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
        self.assertEqual({"first": "lookup", "then": "shipping", "sessions": 2, "share": 0.667}, pairs[0])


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
        for phrase in ("Measured context bloat", "Disposable parallel work", "Unresolvable selection or rule conflict",
                       "keep the separate agent only if the folded version scores worse", "Split by context"):
            self.assertIn(phrase, policy)

    def test_skill_builds_the_evaluation_before_folding_one_unit_at_a_time(self) -> None:
        skill_text = self.read("skills/consolidating-agents/SKILL.md")
        for phrase in ("read-only", "agent-inventory", "Build the evaluation first", "Fold one unit at a time",
                       "Change one thing per run", "single agent loop policy"):
            self.assertIn(phrase, skill_text)

    def test_delegation_applies_the_separate_context_gate(self) -> None:
        self.assertIn("single-agent-loop.md", self.read("skills/dispatching-parallel-agents/SKILL.md"))
        self.assertIn("single-agent-loop.md", self.read("shared/policies/proportionality.md"))


if __name__ == "__main__":
    unittest.main()
