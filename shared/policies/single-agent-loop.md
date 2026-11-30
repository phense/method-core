# Single agent loop

One main agent with skills, tools and searchable knowledge is the default
architecture. A separate agent context needs evidence that it does better.
This policy applies when a method delegates work, when an agent system is
designed, and when an existing multi-agent system is consolidated with
[consolidating-agents](../../skills/consolidating-agents/SKILL.md).

Source: the ideas are adapted, in paraphrase, from Diane Sarkis, "Building
agents: when to fold subagents into your main agent loop", Anthropic, 22
October 2026, read in its German edition at
<https://claude.com/de/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop>.
The numbers below are that article's field observations, not laws. Rules this
method adds are marked as its own.

## Contents

- The default loop
- Justifications for a separate context
- How a retained subagent runs
- Where folded parts go
- Failure modes to name
- Ownership

## The default loop

- One model and one context window run an open tool loop. Turn and cost
  budgets and write gates are enforced outside the model.
- Each turn the model issues a batch of tool calls, reads the raw results and
  chooses the next step: more calls, a question to the user, or the answer.
- The model writes its plan into context early and revises it as results
  arrive. The agent that makes the plan also carries it out, so it can change
  course without a handoff.
- Context arrives by progressive disclosure. The agent sees short skill and
  tool descriptions and loads a full skill, a deferred tool or a knowledge
  file only when the task needs it. This removes the usual reason for
  splitting work: a system prompt too large to hold every specialty.
- Shared context gives better answers than a chain of summaries. An agent
  that saw every earlier step can connect the results; each handoff loses
  detail.
- A single loop needs upkeep: a carefully kept system prompt, skill and tool
  descriptions that trigger at the right moment, and deliberate handling of
  the context window, memory and notes.
- A simple loop moves to a newer model more easily. Rigid routers, planners
  and pipelines often keep a more capable model from taking over decisions it
  can now make.

## Justifications for a separate context

A separate agent context is justified by one of these five, and the evidence
is recorded. The first three are conditions; the last two are standing uses.

1. **Measured context bloat.** The single loop's results get measurably worse
   because its context grows too large.
2. **Disposable parallel work.** Several tasks can run at once in fresh
   contexts that are thrown away after each returns a compact result, such as
   independent research paths or components with clean interfaces.
3. **Selection or rule conflict.** The single agent keeps choosing the wrong
   tools, or its instructions contradict each other.
4. **Black-box verification.** A check must not see the author's reasoning.
5. **Permission boundary.** The article counts modular permission assignment
   among the fitting uses; this method reads it narrowly: access must be
   separated in a way a check inside a tool cannot enforce.

This method's own addition to conditions 1 and 3: first try the single-loop
fix (progressive disclosure, shorter tool results, note-taking; regrouping
tools, rewriting the prompt) and keep the separate context only if that
failed. Familiarity with the old structure, a team boundary or a new problem
type is not evidence. When folded and separate versions have both been
measured, keep the separate agent only if the folded version scores worse.

## How a retained subagent runs

- Use the simplest pattern that fits, such as one generator with one
  verifier, or one orchestrator with flat subagents. This method adds: do not
  nest further.
- The main agent calls the subagent like a tool and keeps the conversation
  with the user. Hand the conversation over completely only when the subagent
  itself must talk to the user.
- Split by context, not by problem type or organization chart. Each subagent
  gets a task that needs little from the rest of the system.
- It answers in a shared response schema with a compact result. The main agent
  checks the conclusion against real data before using it, and only the
  needed parts reach any final synthesis.
- Calling an agent as a tool is a safe intermediate step during a migration:
  nothing has to be rewritten, and it gives a baseline for the evaluation. It
  still costs a separate prompt, a lossy summary and a nested loop's latency.

## Where folded parts go

| Part of the old system | Place in the single loop |
|---|---|
| A specialist's steps, rules and judgment calls | A skill, loaded on demand |
| API calls, live data, results in a fixed format | A tool, grouped by user intent rather than one per API |
| Hard prerequisites, validation, approval flows | As few as necessary; those that remain become checks inside the tool that return an instruction the model can act on |
| Per-role or per-permission agents | A permission check in each tool with a plain, model-readable refusal |
| Reference material needed now and then | A knowledge base behind a search or lookup tool, or reference files inside a skill |
| Router or intent classifier | Clear skill and tool descriptions |
| Planner or fixed multi-step pipeline | The model's own plan in context; ordering knowledge in skills |
| Identity, tone and rules that hold everywhere | The one system prompt |
| Cheap context needed almost every time | Deterministic code that loads it, for example entity resolution |
| Mechanical work such as payload building or stream parsing | Code inside the tools |

Code that fetches reference material and pastes it into the prompt usually
means the model should look the material up itself. Tool choice tends to
suffer once roughly 30 to 50 tool definitions sit in context at once; move
tools behind search as the catalog approaches that range.

## Failure modes to name

- **Lossy handoffs.** Context passed between agents loses detail, and accuracy
  drops with every hop, like a game of telephone.
- **Sprawl.** Many overlapping agents without standards or clear owners.
- **The patchwork prompt.** Every team adds a sentence to a shared prompt
  until the rules contradict each other and the tone drifts.
- **Local evaluations.** Each team measures only its own subtask, so nobody
  measures whether the whole task gets done.
- **Latency.** Each nested loop adds wall time; one reported consolidation
  ran about twice as fast as the multi-agent version.
- **Over-built pipelines.** An intent classifier, a fixed reasoning chain,
  fixed customer segments and an orchestrator doing work the model no longer
  needs. A clear system prompt, four or five lean data tools and strict output
  checks often cover the same use case.

## Ownership

A small central owner keeps the system prompt and the end-to-end evaluation,
and reviews every new skill, tool and evaluation case before release. Each
domain names one responsible owner for its skills and tools, keeps them
distinct from other domains' skills and ships evaluation cases with each
skill. Skills that nothing loads are removed.
