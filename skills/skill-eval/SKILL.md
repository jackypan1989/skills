---
name: skill-eval
description: >
  Measure whether an agent skill earns its tokens, then cut the parts that don't. Runs the same tasks
  with the full skill, a trimmed copy, and no skill, blinds the outputs, and prunes by a rule fixed
  beforehand. Use when asked to evaluate, benchmark, ablate, trim, slim down, or prune an existing
  skill or SKILL.md, or when someone asks "does this skill actually help?" or "which parts of
  this skill matter?". Not for writing a new skill from scratch.
allowed-tools: Bash(git:*) Read Write Edit Glob Grep
---

# Skill Eval (cut what doesn't help)

Every line of a skill costs context each time it loads, and most lines look useful to whoever wrote them. This skill finds out by comparison: same task, same model, with and without the text.

Each run is a full agent session, so do the free pass first and keep the paid rounds small.

## 1. Free pass: read before you run

Label every claim in the skill:

| Label | Action |
|---|---|
| Wrong or outdated (dead link, removed flag, command that fails) | Fix or delete now. Run the commands to find out |
| Said twice, or already enforced by the project's compiler, linter, or CI | Delete now |
| Could be enforced by a lint, type, test, or script | Build the check, see it fail on a real violation, then delete the text |
| Guard against a rare, expensive failure (data loss, secrets, production) | Keep. Ordinary tasks never trigger it, so a tie proves nothing. Test it only with a task built to provoke that failure |
| Generic advice a current model probably follows anyway | Removal candidate: test it |
| Specific, surprising, or project-only knowledge | Probably what makes the skill work: test it last |

Stop here if nothing is left to test.

## 2. Design one small round

**Arms.** Use three copies of the skill:
- `full`: the skill as it is
- `trimmed`: the skill without *all* removal candidates at once. If it holds up, one round settles every candidate. If it doesn't, put half of them back and repeat
- `none`: no skill. If `none` does as well as `full`, the tasks are too easy or the skill does nothing; find out which before cutting

**Tasks.** Pick one to three real requests in which the text under test should change what the agent does. Word them the way a user would. Don't mention the skill, and keep words like "eval", "test case", or "benchmark" out of prompts, file names, and directories.

**Checks.** For each task, write a script that prints `PASS name` or `FAIL name` lines, each name once, and exits 0. It runs in the finished workspace with these variables:
- `RUN_COMMANDS`: file with the Bash commands the agent ran, one per line. Use it for workflow rules such as "never `cargo clean`"
- `RUN_DIFF`: file with the changes the agent made
- `RUN_ANSWER`: file with its final message

Try each check on a known good and a known bad solution before spending anything. A pattern like "no `.clone()`" also fails correct code.

**Rule.** Write down what result deletes the text before you see any result. A sensible default for three runs per arm: *delete the candidates unless `full` beats `trimmed` by at least 2 of 3 runs on some check. The round only counts if `none` fails some check.*

Put it in `config.json`, outside the repo you are testing against (paths are relative to this file):

```json
{
  "skill": "rust-dev",
  "arms": {"full": "arms/full", "trimmed": "arms/trimmed", "none": null},
  "tasks": [
    {"id": "ledger", "prompt": "The workspace doesn't compile, can you fix it?",
     "fixture": "ledger", "check": "check-ledger.sh"}
  ],
  "runs": 3,
  "model": "sonnet",
  "max_usd_per_run": 1,
  "rule": "Delete sections 1-3 unless full beats trimmed by 2 of 3 runs on some check. Void if none passes everything."
}
```

Test on the model people use the skill with. A result from one model doesn't carry over to another.

## 3. Run it

`<skill-dir>` is the folder holding this file:

```bash
python3 <skill-dir>/scripts/skill_eval.py prep config.json out   # builds the workspaces, prints run count and cost ceiling
python3 <skill-dir>/scripts/skill_eval.py run out --jobs 2       # spends tokens
python3 <skill-dir>/scripts/skill_eval.py grade out
python3 <skill-dir>/scripts/skill_eval.py report out
```

- **Tell the user the run count and cost ceiling that `prep` prints, and get a yes before `run`**, unless they already set a budget.
- `run` gives the agents unattended Bash. Use a container or VM if the task or fixture isn't yours.
- Pilot with `"runs": 1`. If `none` passes every check, make the task harder before paying for more runs.
- `run` needs a signed-in `claude` CLI. It loads project settings only, so personal skills don't leak into any arm. After an API error, the same command retries just the missing runs.

**Without the CLI** (another agent, or a sandbox that isn't signed in): after `prep`, start one fresh subagent per workspace listed in `out/key.json`. Send the task prompt plus the workspace path, and for arms that have the skill, one line pointing at its `SKILL.md`. This tests the content, not whether the description triggers. Copy each transcript to `out/runs/<id>/transcript.jsonl`. If you can't get transcripts, use `grade --no-transcripts`: workflow rules then stay **untested**, and the agent's own account of what it ran doesn't count.

**Judge, only for what a script can't check.** Give a fresh agent, ideally on a different model, the files in `out/packets/` and three to six criteria, but not `key.json`, the arms, or your guess. Have it write `out/scores.json` as `{"<id>": {"<criterion>": 4}}`, then run `report` again.

## 4. Decide

Read every diff yourself before trusting the table, then go through its "Problems" list:

| What you see | What it means |
|---|---|
| `none` could reach the skill | Contaminated. Discard the run |
| An arm never opened its skill | The description didn't trigger. Fix that first; the content wasn't tested |
| Every arm passes everything | Ceiling effect. The task can't tell the arms apart, so it is no reason to delete |
| A check fails on code you consider correct | The check is wrong. Fix it and grade *all* arms again |
| Arms differ by a single run | Noise. Don't explain it, and don't re-run until it looks right |
| `trimmed` ties `full`, and both beat `none` | The cut text did nothing here. Delete it |
| `trimmed` or `none` beats `full` | The extra text hurts. Delete it |

Apply the rule you wrote down, even if you like the text. If the rule turns out to be bad, say so and start a new round with a new one. If runs keep failing the same way, add a check or script to the project, not another paragraph to the skill.

Report: the table, runs and cost, what you deleted with bytes before and after, and what remains untested. Make the cuts a separate commit so they are easy to revert.
