# Target layout

The consolidated agent is one directory that any host can open. Instructions
live in one system prompt and in skills; facts live in knowledge bases; actions
live in tools; working state lives in sub-projects.

## Contents

- Directory structure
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
├── <host adapter files> thin files that point the host at AGENTS.md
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
│   └── skills/<skill>/  cases shipped by the skill's owner
└── CONSOLIDATION.md     plan and record from the template
```

Host adapter files contain only what the host needs to find `AGENTS.md` and
the skill folder. They never restate rules, so a change to the system prompt
reaches every host at once.

## The system prompt

- Identity, audience, tone, goals, and rules that hold in every domain.
- A short map of the domains and what each knowledge base answers, so the
  agent knows where to look.
- No procedures, no reference facts and no domain rules; those belong in
  skills and knowledge files.
- No instructions that compensate for older models: forced step-by-step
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
- Body under 500 lines; longer material goes to files in `references/`, linked
  one level deep, each over 100 lines opening with a contents list.
- A skill points to knowledge by path or by search query; it does not copy
  knowledge into its body.

## Knowledge bases

- One folder per domain. A file used by several domains lives once, in the
  shared domain.
- `INDEX.md` lists each file with the question it answers, its owner and the
  date it was last checked. The agent reads the index first and opens only the
  files it needs.
- When a domain grows beyond what an index can describe in a page or two,
  serve it through a search or lookup tool with a domain filter instead. Keep
  the files as the source of truth for that index.
- Keep binary documents (PDF, office files) next to a text extract when the
  host cannot read them directly.

## Tools

- Group operations by what the user wants done, for example one customer tool
  with search and update operations rather than one tool per endpoint.
- Put prerequisites inside the tool: if an operation needs another's output,
  the tool checks for it and returns an instruction the model can follow.
- Put permission checks inside the tool. It checks what the calling user may
  see or change and returns a plain refusal the model can explain. One agent
  then serves users with different rights.
- Use deferred loading or tool search as the catalog grows; tool choice tends
  to degrade once roughly 30 to 50 definitions are loaded at once.
- Secrets stay in the owner's secret store and reach tools through
  configuration, never through prompts or knowledge files.

## Sub-projects

A former agent often stood for ongoing work as much as for a skill: a
campaign, a client, a shop. Keep that work in `projects/<project>/` with its
files and state. The README records goal, status, people and a file map, and
names the skills that apply. It does not hold behavior rules; a rule found in
an old project prompt moves to a skill or to the system prompt.

## Kept subagents

Each file in `agents/` states, in its own section, the policy condition it
meets, the evaluation result that showed the folded version doing worse, its
response schema and who calls it. The main agent calls it like a tool and
keeps the conversation. A subagent without that section is a candidate for
the next fold.

## Worked example: twenty agents, three domains

A folder holds twenty agent subfolders. Each has its own prompt, a few skills
and a knowledge folder. Eight serve marketing, nine serve the Wollhaus
business and three answer general company questions. The inventory shows the
same company handbook copied into fourteen folders, two skills called
`newsletter` with different content, and six prompts that repeat the same
tone rules.

| Source | Destination |
|---|---|
| Tone rules repeated in six prompts | `AGENTS.md` |
| Company handbook, fourteen copies | `knowledge/company/handbook.md`, once |
| Marketing brand guide and campaign data | `knowledge/marketing/` |
| Wollhaus product catalog and supplier terms | `knowledge/wollhaus/` |
| Both `newsletter` skills | `marketing-newsletter` and `wollhaus-newsletter`, or one merged skill if the owner confirms the difference is accidental |
| Each agent's remaining procedures | `skills/<domain>-<procedure>/` |
| Shop and CRM calls of five agents | two intent-grouped tools with permission checks |
| An agent's running campaign files | `projects/<campaign>/` |
| An agent that audits invoices without seeing the draft | kept in `agents/` under the black-box verification use, if the evaluation confirms it |

The result is one agent with one prompt, around three knowledge domains and a
few dozen skills, of which the agent loads only those a task needs.
