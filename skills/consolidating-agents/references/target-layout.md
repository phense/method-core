# Target layout

The consolidated agent is one directory that any host can open. Instructions
live in one system prompt and in skills; facts live in knowledge bases;
actions live in tools; working state lives in sub-projects. Naming and size
limits below follow this method's skill conventions, not the source article.

## Contents

- Directory structure
- Host adapter files
- The system prompt
- Skills
- Knowledge bases
- Tools
- Sub-projects
- Kept subagents
- Worked example: twenty agents, three domains

## Directory structure

```text
<agent>/
├── AGENTS.md            the one system prompt, host-neutral
├── <host adapter files> thin pointers to AGENTS.md and skills/
├── skills/
│   └── <domain>-<procedure>/
│       ├── SKILL.md
│       └── references/  material only this procedure uses
├── knowledge/
│   └── <domain>/
│       ├── INDEX.md     one line per file
│       └── ...
├── tools/
│   └── README.md        catalog: tool, intent, owner, permission rule
├── projects/
│   └── <project>/
│       └── README.md    goal, status, people, file map; no behavior rules
├── agents/              only subagents kept under the policy
├── evals/
│   ├── golden/          end-to-end tasks owned centrally
│   ├── skills/<skill>/  cases shipped by the skill's owner
│   └── results/         one table per configuration
├── inventory/           scanner reports of the source system
└── CONSOLIDATION.md     plan and record from the template
```

## Host adapter files

Adapter files contain only what a host needs to find `AGENTS.md` and the
skill folder; they never restate rules, so a change to the system prompt
reaches every host. A host that reads `CLAUDE.md`, for example, gets a
one-line file that imports `AGENTS.md`, and its project skill folder links
to `skills/`. Check each host's documentation for the file names it reads and
the folder it searches for project skills, then confirm the host lists every
skill.

## The system prompt

- Identity, audience, tone, goals, and the rules that hold in every domain.
- A short map of the domains and what each knowledge base answers, so the
  agent knows where to look.
- No procedures, no reference facts and no domain rules; those belong in
  skills and knowledge files.
- No instructions written to steer older models: forced step-by-step
  reasoning, repeated emphasis in capitals, scripted progress messages or
  fixed routing tables. Remove them and check the evaluation.
- One owner reviews every change to it.

## Skills

- One skill per procedure a former agent performed. Several small procedures
  of one domain may share a skill when they always run together.
- Name: lowercase letters, digits and hyphens, at most 64 characters, starting
  with the domain, for example `marketing-campaign-brief`.
- Description: what the skill does, when it applies and the nearest case
  where it does not. Two skills whose descriptions could both match the same
  request need sharper boundaries or a merge.
- Body under 500 lines; longer material goes into `references/`, linked one
  level deep, and each such file over 100 lines opens with a contents list.
- A skill points to knowledge by path or search query; it does not copy
  knowledge into its body.

## Knowledge bases

- One folder per domain. A file several domains use lives once, in the shared
  domain.
- `INDEX.md` lists each file with the question it answers, its owner and the
  date it was last checked. The agent reads the index first and opens only
  the files it needs.
- When a domain grows beyond what an index can describe in a page or two,
  serve it through a search or lookup tool with a domain filter. The files
  stay the source of truth for that index.
- Keep a text extract next to each binary document (PDF, office files) the
  host cannot read directly.

## Tools

- Group operations by what the user wants done, for example one customer tool
  with search and update operations rather than one tool per endpoint.
- Keep hard prerequisites to the necessary minimum. Put those that remain
  inside the tool: if an operation needs another's output, the tool checks for
  it and returns an instruction the model can follow.
- Put permission checks inside the tool. It checks what the calling user may
  see or change and returns a plain refusal the model can explain. One agent
  then serves users with different rights.
- A system without an interface for tools, such as an admin portal or a
  payment approval, becomes a catalog entry marked manual: the skill tells the
  agent to hand the step to a named person and to wait for confirmation.
- Use deferred loading or tool search as the catalog approaches the range
  where tool choice tends to degrade, reported as roughly 30 to 50 definitions
  loaded at once.
- Secrets stay in the owner's secret store and reach tools through
  configuration, never through prompts or knowledge files.

## Sub-projects

A former agent often stood for ongoing work as much as for a procedure: a
campaign, a client, a shop. Keep that work in `projects/<project>/` with its
files and state. The README records goal, status, people and a file map, and
names the skills that apply. It holds no behavior rules; a rule found in an
old project prompt moves to a skill or to the system prompt. Confirm with the
owner what counts as a project: ongoing work, a team, or a business unit.

## Kept subagents

Each file in `agents/` states in its own section the policy justification it
meets and its evidence, its response schema and who calls it. For the three
conditions the evidence is the evaluation result that showed the folded
version doing worse; for a standing use it is the documented need for
independence or for the access boundary. The main agent calls it like a tool and
keeps the conversation. A subagent without that section is a candidate for
the next fold.

## Worked example: twenty agents, three domains

A folder holds twenty agent subfolders, each with its own prompt, a few
skills and a knowledge folder. Eight serve marketing, nine serve an online
shop and three answer general company questions. The inventory shows the
company handbook copied into fourteen folders, one copy edited, two skills
called `newsletter` with different content, and six prompts that repeat the
same tone rules.

| Source | Destination |
|---|---|
| Tone rules repeated in six prompts | `AGENTS.md`, after the owner confirms they hold everywhere |
| Company handbook, thirteen identical copies | `knowledge/company/handbook.md`, once |
| The edited handbook copy | A conflict for the company domain owner |
| Brand guide and campaign data | `knowledge/marketing/` |
| Product catalog and supplier terms | `knowledge/shop/` |
| Both `newsletter` skills | `marketing-newsletter` and `shop-newsletter`, or one skill if the owner confirms the difference is accidental |
| Each agent's remaining procedures | `skills/<domain>-<procedure>/` |
| Shop and CRM calls of five agents | Two intent-grouped tools with permission checks |
| Running campaign files | `projects/<campaign>/` |
| The router | The main agent itself |
| An agent that audits invoices without seeing the draft | Kept in `agents/` under black-box verification, if the evaluation confirms it |

The result is one agent with one prompt, three knowledge domains and a few
dozen skills, of which it loads only those a task needs.
