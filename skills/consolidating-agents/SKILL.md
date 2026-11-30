---
name: consolidating-agents
description: "Use when several agents, bots, assistants, subagents, routers or per-team agent folders, each with its own prompt, skills, tools or knowledge base, should become one main agent with skills, tools and shared knowledge domains; also when an existing, proposed or newly designed subagent or multi-agent structure must be justified or folded into the main agent. Not for dispatching parallel work inside one task, for writing a single new skill, or for running the existing agents."
---

# Consolidating Agents

## Contents

- Rule and boundaries
- Single design question
- 1. Inventory
- 2. Map the knowledge domains
- 3. Decide every unit
- 4. Build the evaluation first
- 5. Build the target agent
- 6. Fold one change at a time
- 7. Retire and hand over
- Completion
- Common mistakes

## Rule and boundaries

Apply [proportionality](../../shared/policies/proportionality.md) and the
[single agent loop policy](../../shared/policies/single-agent-loop.md). The
policy's list of justifications (three conditions and two standing uses) is
the only basis for keeping a separate agent. A folder boundary, a team
boundary or habit is not on that list.

- Treat the source system as read-only. Build the consolidated agent in a new
  directory or branch. Every source agent keeps working until its replacement
  passes the evaluation.
- Never open, copy or move credential files. The inventory lists them by name
  only. Tool configuration files can hold secret values inline; the scanner
  reads only their server names. Recreate server entries in the target from
  the owner's secret store and never copy a configuration file as is.
- When the invoking method has its own lifecycle for large changes, that
  lifecycle owns scheduling, review and acceptance; this skill supplies the
  procedure and the decision rules.
- Write the system prompt, skills and knowledge in the language the agent's
  users and owners work in, one language per file. The plan may stay in the
  template's language.

Before step 1, ask the owner once, together:

1. Which folders belong to the system, and what is out of scope?
2. What are the knowledge domains called, and which one holds knowledge every
   domain may need?
3. Who owns each domain, and who owns the system prompt and the end-to-end
   evaluation?
4. Which contradictions or retired agents are already known?
5. Which users or roles have different permissions?

Collect questions that arise later in the plan's owner questions and ask them
in one follow-up round per step, not one at a time.

## Single design question

When the request is about one subagent or one proposed multi-agent design,
not an existing system of several units, stop here: name the justification
from the policy that holds, the evidence that exists or must still be
measured, and the simplest pattern that would satisfy it. Answer and do not
run steps 1 to 7.

## 1. Inventory

Resolve [`agent-inventory`](../../scripts/agent-inventory) relative to this
file and convert it to an absolute path; `$AGENT_INVENTORY` below stands for
that path. Write the reports outside the scanned tree, into the target's
`inventory/` folder:

```sh
python3 "$AGENT_INVENTORY" /path/to/system --domains rules.json --traces events.jsonl \
  --markdown target/inventory/inventory.md --json target/inventory/inventory.json
```

- `--domains rules.json` maps domain names to path patterns, for example
  `{"domains": {"marketing": ["marketing-*", "marketing-*/**"]}}`. `*` stays
  within one path segment, `**` spans folders, the first matching rule wins,
  and files inherit their unit's domain when no rule matches them.
- `--traces events.jsonl` takes one `{"session": ..., "agent": ..., "order": ...}`
  or `{"session": ..., "agent": ..., "ts": "ISO time"}` event per line from logs.
- `--max-depth N` limits which folder levels count as units; deeper units are
  reported, not dropped.

Read the Markdown report completely. Start with its coverage section:
unreadable paths, skipped links, possible units, units inside knowledge or
examples folders. Then confirm the unit list with the owner. A missed unit,
or a helper folder taken for an agent, changes every later decision. The
scanner cannot see contradictions in meaning, rules that differ only in
wording, or agents that exist only in a hosted service; ask about those.

## 2. Map the knowledge domains

Sort every content file into one scope. When two tests fit, the first row
wins:

| Scope | Test | Destination |
|---|---|---|
| Shared | A fact any domain may be asked about, or used by units of more than one domain | the shared domain's folder, for example `knowledge/<general-domain>/` |
| Domain | Used by several units of one domain | `knowledge/<domain>/` |
| Local | An input to one procedure only | `references/` inside that skill |
| Working state | Drafts, budgets, campaign or client files that change with ongoing work | `projects/<project>/` |
| Notes | Personal notes, scratch files, outdated copies | not carried over; listed in the plan for the owner |

When the owner already has a general company domain, it is the shared domain.
The report's "content files mentioned by several units" shows which scope a
file needs. Identical files become one copy. Near-identical files keep one
copy after a check. Files with the same name but different content are a
conflict for the domain owner. Until the owner decides, the target holds no
version of a conflicted file, and only the folds that depend on it wait.
Record every move in the plan, so each target file traces back to its source.

## 3. Decide every unit

Fill the decision table of the
[consolidation plan](../../templates/consolidation/plan.md). Each unit, and
each subagent definition inside a unit, gets one row. The decision is the end
state; the status column records where the unit is now.

| Decision | When |
|---|---|
| Becomes the main agent | A router, intent classifier or front desk; its routing turns into skill and tool descriptions |
| Fold into skills | The unit's value is a procedure: steps, rules, judgment calls |
| Fold into tools | The unit mostly calls an API, reads live data or returns a fixed format |
| Merge first | Units that build on each other's output, use the same data or run together; as a starting threshold, B follows A in at least half of A's sessions and in at least three sessions |
| Keep separate | A policy justification holds, with the evidence named in the row |
| Retire | No golden task needs it, and the traces show no use in the period the owner names |

A subagent defined inside a unit folds together with its parent unless it
has its own justification. Lift instruction lines that the report shows in
several prompts into the one system prompt only when the owner confirms they
hold everywhere; a line that fits one domain goes into that domain's skills.
Contradictions between units go to the owner and block only the folds that
depend on them.

## 4. Build the evaluation first

Follow the [evaluation protocol](references/evaluation.md) before the first
change. Start with about ten golden tasks from real use, graded on the final
answer against a rubric, and cover every chain of units that runs together
and every hard rule the agent must never break. Record two configurations
before any fold:

- **C0:** the source system as it runs today.
- **C1:** the new main agent with the shared system prompt, calling every
  unit that is not yet folded as a tool. It keeps the conversation with the
  user, receives answers in a shared response schema and checks them against
  real data.

C1 needs no rewrite of the units and becomes the baseline for every fold.
Skip it only when the source has no router or orchestrator, and record why.
Paid runs need the owner's approval of the run count first.

## 5. Build the target agent

Create the structure from the [target layout](references/target-layout.md):

- one system prompt with identity, tone, goals and the rules that hold
  everywhere, short enough that a reader can check every line;
- skills grouped by domain, each with a description that says when it
  applies and when it does not;
- tools grouped by user intent, with the necessary prerequisites and
  permission checks inside the tool and deferred loading once the catalog
  grows;
- one knowledge base per domain behind an index or a search tool;
- sub-projects for the working state the former agents kept, without their
  old prompts;
- every not-yet-folded unit reachable as a tool, as in C1.

Expose the skill folder to each host as its documentation specifies, then
confirm the host lists every skill, using its skill listing or a fresh
session.

## 6. Fold one change at a time

Merge the tight pairs from step 3 first, each merge being one change. Then
fold the remaining units by how often they run, most frequent first. For each
change:

1. Turn the unit's prompt into skills and its API calls into tools, and move
   its knowledge as mapped in step 2.
2. Remove the unit's tool from the main agent, so the agent must use the new
   skills.
3. Run the evaluation at least three times per task.
4. Compare per task with the last accepted configuration in the plan and name
   each task that flipped, in either direction, and why. One reported
   regression: the main agent answered from one tool where the old specialist
   had asked another for a fact.
5. Improve skill and tool descriptions against the failing tasks and run
   again. If the folded version still does worse, find the policy
   justification the measurement supports, record it and keep the unit as a
   tool. If none fits, ask the owner.

One change per comparison: a fold, a description change or a prompt change.
Small units that share no chain with others may be folded together when the
owner agrees to save runs; if that batch fails, split it and fold its units
one at a time.

## 7. Retire and hand over

After a fold is accepted, archive the source folder with its plan row, and
delete it only when the owner agrees. Name the central owner, who keeps the
system prompt and the end-to-end evaluation and reviews every new skill, tool
and evaluation case before release. Name one owner per domain for its skills,
tools and cases. Remove a skill that no golden task outside its own cases
loads and that host logs, where available, show unused in the period the
owner names.

## Completion

The consolidation is complete when every unit has a decision with evidence;
every kept subagent names its justification and measured advantage; the
folded agent matches or beats the baseline over repeated runs with no
hard-rule task regressed; every source file has a traced destination; and
owners are named. Report what is still open instead of calling a partial
result complete, and apply
[verification before completion](../verification-before-completion/SKILL.md)
before any completion claim.

## Common mistakes

- Concatenating all old prompts into one system prompt instead of turning
  them into skills that load on demand.
- One tool per API endpoint, so the agent faces dozens of near-identical
  tools.
- A separate agent per permission level instead of a check inside each tool.
- Folding without C1, so each fold changes both the conversation owner and
  the prompt at once.
- Judging by the total score while a chain that worked before now fails.
- Copying the same company file into every domain instead of one shared
  knowledge base.
