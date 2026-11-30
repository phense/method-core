---
name: consolidating-agents
description: "Use when several agents, subagents, routers or per-team agent folders, each with its own prompt, skills, tools or knowledge base, should become one main agent with skills, tools and shared knowledge domains, or when deciding whether an existing or proposed subagent should stay separate or be folded in. Inventories the system, maps its knowledge domains, builds a task-completion evaluation, folds one agent at a time and keeps a subagent only where evidence shows the folded version does worse. Not for dispatching parallel work inside one task, for writing a single new skill, or for running the existing agents."
---

# Consolidating Agents

## Contents

- Rule and boundaries
- 1. Inventory
- 2. Map the knowledge domains
- 3. Classify every unit
- 4. Build the evaluation first
- 5. Build the target agent
- 6. Fold one unit at a time
- 7. Retire and hand over
- Completion
- Common mistakes

## Rule and boundaries

Apply [proportionality](../../shared/policies/proportionality.md) and the
[single agent loop policy](../../shared/policies/single-agent-loop.md). The
policy's three conditions are the only reasons to keep a separate agent; a
folder boundary, a team boundary or habit is not one of them.

- Treat the source system as read-only. Build the consolidated agent in a new
  directory or branch and leave every source agent working until its folded
  replacement has passed the evaluation.
- Never open, copy or move credential files. The inventory lists such files
  by name only; carry them over by reference to the owner's secret store.
- The owner decides scope, domain names and who owns which domain. Ask once
  for what cannot be read from the files; do not guess ownership.
- Small systems stay small. Two agents that share a prompt need a merge and a
  short evaluation, not the full migration record.

## 1. Inventory

Run the bundled read-only scanner. Resolve
[`agent-inventory`](../../scripts/agent-inventory) relative to this file,
convert it to an absolute path, and write the reports outside the scanned
tree:

```sh
python3 "$AGENT_INVENTORY" /path/to/system --markdown /tmp/inventory.md --json /tmp/inventory.json
```

Optional inputs:

- `--domains rules.json` maps domain names to path patterns, for example
  `{"domains": {"marketing": ["marketing/**", "*/marketing-*"]}}`. The first
  matching domain wins.
- `--traces events.jsonl` takes one `{"session": ..., "agent": ..., "order": ...}`
  event per line from logs and reports which agents run directly after one
  another.
- `--max-depth N` searches deeper than four directory levels.

The scanner finds every directory with its own instructions (`AGENTS.md`,
`CLAUDE.md`, `GEMINI.md`, a system prompt file), skills or subagent
definitions, and records per unit: instruction size, skills, subagents, tool
servers and content files. Across units it reports duplicate files, skill name
collisions, overlapping skill descriptions and instruction lines repeated in
several prompts. Read the Markdown report completely, then confirm the unit
list against the owner's own description of the system: a missed unit or a
helper folder mistaken for an agent changes every later decision.

## 2. Map the knowledge domains

Sort every content file into one of three scopes:

| Scope | Test | Destination |
|---|---|---|
| Shared | Used by units from more than one domain, or general company knowledge | `knowledge/<shared-domain>/` |
| Domain | Used by several units of one domain | `knowledge/<domain>/` |
| Local | Used by one procedure only | `references/` inside that skill |

Duplicate files from the report become one copy in the widest scope that uses
them. Files with the same name but different content are a conflict: show
both to the domain owner and keep the version the owner names. Record every
move in the consolidation plan so a later reader can trace each file back to
its source agent.

## 3. Classify every unit

Fill the mapping table of the
[consolidation plan](../../templates/consolidation/plan.md), one row per
unit, with one decision each:

| Decision | When |
|---|---|
| Fold into skills | The unit's value is a procedure: steps, rules, judgment calls |
| Fold into tools | The unit mostly calls an API, reads live data or returns a fixed format |
| Merge first | Units that build on each other's output, use the same data or usually run together; a high share of A-then-B sessions marks a tight pair |
| Call as tool for now | Folding is planned but needs a baseline first; the unit keeps its prompt but loses the conversation |
| Keep separate | One of the policy's three conditions holds, with evidence named in the row |
| Retire | Nothing in the evaluation or in recent use depends on it |

Lift instruction lines repeated across units into the one system prompt only
when they hold everywhere; a line that is right for one domain belongs in
that domain's skills. Contradictions between units go to the owner before
anything is folded.

## 4. Build the evaluation first

Follow the [evaluation protocol](references/evaluation.md) before the first
fold. Start with about ten golden tasks from real use, graded on the final
answer against a rubric, and cover every chain of units that runs together in
production and every rule the agent must never break. Run the current system
on it to get the baseline. Without a baseline, a fold cannot be judged.

## 5. Build the target agent

Create the target structure from the
[target layout](references/target-layout.md):

- one system prompt with identity, tone, goals and the rules that hold
  everywhere, short enough that a reader can check every line;
- skills grouped by domain, each with a description that says when it applies
  and when it does not;
- tools grouped by user intent, with prerequisites and permission checks
  inside the tool and deferred loading once the count grows;
- one knowledge base per domain behind an index or a search tool;
- sub-projects for the working files and state each former agent kept, without
  their old prompts.

Expose the skill folder to each host the way its platform adapter or host
documentation specifies, then confirm in a fresh session that the host lists
every skill.

## 6. Fold one unit at a time

Order the folds by shared context, most frequently used units first, merged
pairs before singles. For each fold:

1. Turn the unit's prompt into one or more skills and its API calls into
   tools; move its knowledge as mapped in step 2.
2. Remove the unit from routing so the main agent must use the new skills.
3. Run the evaluation several times. A failure that appears in one run of two
   is still a failure.
4. Compare with the previous state by task, not only by total score: name
   each task that flipped and why. A common regression is the main agent
   answering from one tool where the old specialist asked another for a fact.
5. Improve skill and tool descriptions against the failing tasks, then run
   again. Keep the unit separate only if the folded version still does
   worse, and record the measured difference.

Change one thing per run. When a run mixes a fold with an unrelated prompt
edit, the result cannot be attributed.

## 7. Retire and hand over

After a unit's fold is accepted, archive its source folder with the plan's
mapping row; do not delete it until the owner agrees. Name the central owner
of the system prompt and end-to-end evaluation, and one owner per domain for
its skills, tools and evaluation cases. Remove skills that the evaluation and
recent use never load.

## Completion

The consolidation is complete when every unit has a recorded decision with
its evidence, every kept subagent names the policy condition it meets and its
measured advantage, the folded agent matches or beats the baseline on the
whole evaluation over repeated runs, no rule-of-conduct task regressed, every
source file has a traced destination, and owners are named. Apply
[verification before completion](../verification-before-completion/SKILL.md)
before claiming any of this.

## Common mistakes

- Concatenating all old prompts into one system prompt instead of turning
  them into skills that load on demand.
- One tool per API endpoint, so the agent faces dozens of near-identical
  tools.
- A separate agent per permission level instead of a check inside each tool.
- Folding several units in one step, so a regression has no single cause.
- Judging by the total score while a chain that worked before now fails.
- Copying the same company file into every domain instead of one shared
  knowledge base.
