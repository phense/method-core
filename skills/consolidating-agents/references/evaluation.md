# Evaluation protocol

An agent system can be consolidated safely only against a task-completion
evaluation that existed before the first fold. This protocol keeps that
evaluation small at the start and honest throughout.

## Contents

- Golden tasks
- Coverage
- Grading
- Runs and comparison
- Records
- Cost and tooling

## Golden tasks

- Start with about ten tasks taken from real use. Ten is enough to begin; add
  cases when a fold reveals a gap.
- Each task records the user's input, the state or data it needs, a rubric for
  the final answer, the skills and tools a good run uses, and the rules that
  must hold.
- Where a system is hard to reproduce or the user is hard to simulate, log
  the timestamps of key events in real sessions and replay those moments as
  targeted cases.
- The central owner keeps the end-to-end set. Each domain owner adds a few
  cases for every skill they ship.

## Coverage

Before each fold, check that the set includes:

- every chain of agents that runs together in production;
- every rule the agent must never break, as a task that tempts it to;
- every domain, and at least one task that needs two domains at once, such as
  a marketing question that also needs general company knowledge;
- users with different permissions where tools enforce them;
- the requests that old routing sent to the unit being folded.

## Grading

- Grade the final answer against the rubric. Process checks come second.
- While a router still exists, track whether it picked the right agent. After
  a fold, check instead whether the agent loaded the right skill and called
  the right tool.
- A run that ends in an authentication error, a timeout or missing output is
  a failed run, not a skipped one.

## Runs and comparison

- Run every task at least three times per configuration. One regression in
  the source case appeared in only one of two runs.
- Compare per task against the previous state and name each task that
  flipped, in either direction, with its cause.
- Change one thing per comparison: one fold, or one description change, or
  one prompt change.
- Keep a unit separate only when the folded version still does worse after
  its skill and tool descriptions were improved against the failing tasks.

## Records

Store results under `evals/` next to the agent, with the configuration
(source revision, model, effort, which units are folded), the date, the pass
count per task and the cause of each flip. The consolidation plan links each
decision to these records.

## Cost and tooling

Apply [proportionality](../../../shared/policies/proportionality.md) to paid
runs: name the question a run answers and bound it. Record wall time and token
use only where the host reports them. The source article names host commands
that build such evaluations, audit prompts for instructions written for older
models, tune skill and tool descriptions against an evaluation and profile
cost. Use such tools when the host actually offers them; they do not replace
the per-task comparison.
