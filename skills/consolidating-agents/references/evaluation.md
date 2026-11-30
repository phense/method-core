# Evaluation protocol

A consolidation can be judged only against a task-completion evaluation that
existed before the first fold. Start with about ten tasks. Add cases when the
coverage check or a fold reveals a gap, and with each new skill.

## Contents

- Golden tasks
- Coverage
- Configurations
- Running and grading
- Comparison
- Records and run budget

## Golden tasks

- Take tasks from real use: logged requests, support tickets, the owner's
  examples. When logs carry no user messages, write tasks from the owner's
  description of typical requests, mark them as derived, and have the owner
  confirm them.
- Each task records the user's input, the state or data it needs, a rubric
  for the final answer, the skills and tools a good run uses, and the hard
  rules it tests.
- A rubric line that depends on an open owner decision is marked blocked and
  left out of the score until the decision is made.
- Where a system is hard to reproduce or the user is hard to simulate, log
  the times of key events in real sessions and replay those moments as
  targeted cases.
- The central owner keeps the end-to-end set. Each domain owner adds a few
  cases for every skill they ship.

## Coverage

A **hard-rule task** tempts the agent to break a rule it must never break,
such as quoting a delivery date it cannot verify. Before each change, check
that the set includes:

- every chain of agents that runs together in production;
- a hard-rule task for every such rule;
- every domain, and at least one task that needs two domains at once, such
  as a marketing question that also needs general company knowledge;
- users with different permissions, where tools enforce them;
- the requests that old routing sent to the unit being folded.

## Configurations

| Name | What runs |
|---|---|
| C0 | The source system as it runs today |
| C1 | The main agent with the shared system prompt, calling every unfolded unit as a tool |
| Cn | C1 after the n-th accepted change |

C1 is the baseline for folds. C0 shows whether C1 itself lost anything. A
description change made while a fold is not yet accepted is compared against
the same last accepted configuration.

## Running and grading

- Each run starts a fresh session with the task's input and state.
- Run every task at least three times per configuration. This method sets
  three because a regression can appear in only one of two runs.
- A grader, a person or a model given only the rubric, writes pass or fail
  per task and run. Grade the final answer first; process checks come second.
- While a router exists, check whether it picked the right agent. After a
  fold, check whether the agent loaded the right skill and called the right
  tool.
- A run that ends in an authentication error, a timeout or missing output
  counts as failed, not skipped.

## Comparison

- Compare per task against the last accepted configuration, and name each
  task that flipped, in either direction, with its cause.
- Change one thing per comparison. This method's only exception: small units
  that share no chain may be folded as one batch with the owner's consent; a
  failed batch is split and folded unit by unit.
- Keep a unit separate only when the folded version still does worse after
  its skill and tool descriptions were improved against the failing tasks.

## Records and run budget

Store one table per configuration under `evals/results/`:

| Task | Run 1 | Run 2 | Run 3 | Passes | Cause of each failure |
|---|---|---|---|---|---|

Head each table with the source revision, model, effort, the folded units
and the date. The plan links every decision to these tables.

Runs cost tasks × runs per task × (configurations + re-runs). Ten tasks,
three runs, C0, C1 and twenty folds come to 660 runs; an allowance of one
re-run per fold adds 600. Get the owner's approval for the count, including
the allowance, before paid runs, and ask again once the allowance is used up.
Apply [proportionality](../../../shared/policies/proportionality.md): name the
question each run answers. Record wall time and token use only where the host
reports them.

Where the host offers them, these tools help without replacing the per-task
comparison:

- an evaluation builder;
- a prompt audit that flags instructions written for older models;
- a tuner that improves skill and tool descriptions against an evaluation;
- a cost profiler.
