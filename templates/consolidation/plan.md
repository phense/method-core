# <System name>: Consolidation plan and record

## Scope

- Source system and revision: <path, repository and commit or snapshot date>
- Target agent location: <path or branch>
- Inventory report: <path to the Markdown and JSON reports, scanner arguments>
- Owner of the system prompt and end-to-end evaluation: <name>
- Domain owners: <domain: name>

## Domains

| Domain | Scope | Source units | Knowledge destination | Owner |
|---|---|---|---|---|
| <domain> | <shared / domain> | <units> | <knowledge/<domain>/ or search tool> | <name> |

## Unit decisions

| Unit | Decision | Destination | Evidence | Status |
|---|---|---|---|---|
| <unit path> | <fold into skills / fold into tools / merge first / call as tool for now / keep separate / retire> | <skills, tools, knowledge, project> | <inventory finding, trace share, policy condition, evaluation record> | <planned / folded / accepted / archived> |

## File moves

| Source file | Destination | Reason |
|---|---|---|
| <path> | <path> | <duplicate of, domain-wide, local to skill> |

## Conflicts for the owner

| Conflict | Sources | Owner decision |
|---|---|---|
| <same skill name, contradictory rule, differing file> | <paths> | <decision and date> |

## Evaluation

- Golden set: <path, number of tasks, coverage gaps>
- Baseline: <record path, configuration, pass counts>

| Step | Change | Configuration | Pass count | Flipped tasks and cause | Decision |
|---|---|---|---|---|---|
| <n> | <one fold or one change> | <revision, model, effort> | <passed/total over runs> | <task: before → after, cause> | <keep fold / revert / keep separate> |

## Kept subagents

| Subagent | Policy condition | Measured advantage | Response schema | Caller |
|---|---|---|---|---|
| <name> | <bloat / parallel / selection conflict / black-box verification / permission boundary> | <record path and difference> | <schema path> | <main agent> |

## Completion

- Every unit decided with evidence: <yes / open items>
- Folded agent against baseline over repeated runs: <result>
- Rule-of-conduct tasks: <no regression / list>
- Source files traced: <yes / open items>
- Archived source units and owner approval: <list>
