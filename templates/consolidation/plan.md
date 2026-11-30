# <System name>: Consolidation plan and record

## Scope

- Source system: <path; repository and commit, or snapshot date and checksum list when not under version control>
- Target agent location: <path or branch>
- Inventory report: <path to the Markdown and JSON reports, scanner arguments, scan date>
- Owner of the system prompt and end-to-end evaluation: <name>
- Domain owners: <domain: name>

## Inventory confirmation

- Units found by the scanner: <count>; confirmed by the owner: <date>
- Added or removed after confirmation: <unit: reason>
- Coverage gaps checked: <unreadable paths, possible units, links, units below the depth limit>

## Owner questions

| ID | Question | Raised in step | Answer and date |
|---|---|---|---|
| <Q1> | <question> | <1-7> | <open / answer> |

## Domains

| Domain | Scope | Source units | Knowledge destination | Owner |
|---|---|---|---|---|
| <domain> | <shared / domain> | <units> | <knowledge/<domain>/ or search tool> | <name> |

## Unit decisions

Decision is the end state. Status is one of: planned, called as tool,
blocked (<conflict ID>), folded (change made, evaluation pending), accepted
(comparison passed), kept separate, archived. A retired unit goes from planned
to archived once the owner agrees.

| Unit | Merge with | Decision | Destination | Evidence | Status |
|---|---|---|---|---|---|
| <unit path or subagent> | <units or -> | <becomes the main agent / fold into skills / fold into tools / keep separate / retire> | <skills, tools, knowledge, project> | <inventory finding, trace share, policy justification, evaluation record> | <status> |

## File moves

Cover every source file: instructions, skills, subagent definitions, knowledge,
tool configurations (recreated, never copied) and credential references (by
name only).

| Source file | Destination | Reason |
|---|---|---|
| <path> | <path, not carried over, or recreated from the secret store> | <identical to, shared fact, local to skill, working state, note> |

## Conflicts

| ID | Conflict | Sources | Blocks | Owner decision |
|---|---|---|---|---|
| <K1> | <same skill name, contradictory rule, differing file> | <paths> | <folds or files> | <open / decision and date> |

## Evaluation

- Golden set: <path, number of tasks, derived tasks confirmed by the owner, coverage gaps>
- Approved run budget: <tasks × runs × (configurations + re-run allowance), approved by, date>

| Step | Change | Configuration | Passes | Flipped tasks and cause | Decision |
|---|---|---|---|---|---|
| C0 | Source system | <revision, model, effort> | <passed/total over runs> | - | baseline |
| C1 | Main agent calling every unit as a tool | <revision, model, effort> | <passed/total> | <task: C0 → C1, cause> | <accept / revert> |
| <n> | <one change> | <revision, model, effort> | <passed/total> | <task: before → after, cause> | <accept / revert / keep separate> |

## Kept subagents

| Subagent | Policy justification | Evidence (measured advantage, or documented need for a standing use) | Response schema | Caller |
|---|---|---|---|---|
| <name> | <context bloat / parallel work / selection or rule conflict / black-box verification / permission boundary> | <record path and difference> | <schema path> | <main agent> |

## Completion

- Every unit decided with evidence: <yes / open items>
- Folded agent against the baseline over repeated runs: <result>
- Hard-rule tasks: <no regression / list>
- Source files traced: <yes / open items>
- Archived source units and owner approval: <list>
- Still open: <list, or none>
