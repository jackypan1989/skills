---
name: agent-cli
description: >
  Design or audit command-line tools that AI agents run unattended. Use when building a CLI, adding
  a subcommand, or wrapping an API or script for an agent; when an agent hangs on a prompt, misreads
  output, or retries a failing command; or when asked whether a CLI is agent-friendly, headless, or
  scriptable. Audits run the real binary with a bundled probe instead of only reading the code.
  Invoke for: agent CLI, headless CLI, --json output, --dry-run, exit codes, --help text, non-interactive, no TTY.
allowed-tools: Read Write Edit Glob Grep
---

# Agent CLI

An agent has no terminal, can't answer a prompt, and knows only what the command prints. This skill covers two jobs:

- **Design** a new CLI or subcommand: Sections 1 and 2, then prove it with Section 3.
- **Audit** an existing one: Section 3, then fix what fails using Sections 2 and 4.

**Precedence:** project instructions (CLAUDE.md, AGENTS.md) and the CLI's existing conventions override this skill. If the tool already uses `-o json`, extend that. Don't add a second `--json`.

---

## 1. Before writing a new CLI

1. **Check that one is needed.** An existing tool plus `jq` may already do the job. [awesome-headless-agents](https://github.com/jackypan1989/awesome-headless-agents) lists tools that run without a GUI.
2. **Write the 3–5 commands the agent will actually run**, with their output, before any code. If a common task needs several calls plus parsing to join them, change the commands.
3. **Mark each command as read, write, or destructive.** That decides which rules below apply.

## 2. The contract

The first four rules come from the headless test in awesome-headless-agents. A CLI that breaks one of them can't be trusted unattended, so fix those first.

| Rule | What it means |
|---|---|
| **Runs unattended** | Every input can be given as a flag, a file, or stdin. With no TTY, a missing value is an immediate error, never a prompt. No pager, editor, or browser opens |
| **Machine-readable output** | A JSON mode on every command that returns data. Only data goes to stdout; progress, warnings, and logs go to stderr |
| **Predictable failure** | Non-zero exit on any failure, including partial failure. Usage errors have a different code from runtime errors |
| **Scriptable auth** | Credentials come from an environment variable, a file, or stdin, not from a flag value, which leaks into process lists and logs. A missing credential error names the variable to set |
| **Errors say what to do next** | Name the bad value, the accepted values, and the command that fixes it |
| **Writes can be previewed** | `--dry-run` on every write runs the same validation as the real run, prints the planned changes, and changes nothing |
| **Destructive commands need an explicit flag** | Without a TTY, refuse and name the flag (such as `--yes`). Never treat an empty stdin as consent |
| **Retries are safe** | Running a command twice ends in the same state as once, or the second run says the work was already done |
| **Output is bounded** | Lists have a default limit and say when results were cut off and how to get the rest. Let callers pick fields |
| **Help is layered** | Top-level `--help` lists subcommands in one line each. Each subcommand's `--help` has its flags and at least one example that can be pasted and run |

An error an agent can act on:

```text
error: unknown environment "prod"
  accepted: staging, production
  try: mycli deploy --env production --tag v1.2.3
```

JSON shapes, exit codes, dry-run pitfalls, and input validation → [references/contract.md](references/contract.md)

## 3. Audit by running it

Reading the code misses hangs, colors, and errors that exit 0. Run the binary with [scripts/probe-cli.py](scripts/probe-cli.py) (Python 3.9+, macOS and Linux). It runs one command with no terminal and an empty stdin, kills it after a timeout, and reports the exit code, output format, and problems as JSON.

**The probe really runs the command.** Agree on what is safe before starting:

- Read commands and `--help`: run freely.
- Writes: only against a test account, a temporary directory, or a local server. If there is none, mark the rule "not tested" and say why.
- Destructive commands: only on a throwaway item you just created. You are testing whether the CLI refuses, so assume it won't. The same goes for a write with a missing flag: it may guess the value and run.
- Never run `--dry-run` on real data first. A broken dry run is a real run. Read its code path, then try it on test data.
- Reports include the end of the output, so don't probe commands that print secrets.

Steps:

1. List the commands from `--help`. Pick the ones agents will use, covering at least one read, one write, and one destructive command.
2. Run these probes on each, where they apply (`<skill-dir>` is the folder holding this file):

```bash
P=<skill-dir>/scripts/probe-cli.py
# Safe on a real account
python3 $P -- mycli list --help                                    # help works and is not huge
python3 $P --json -- mycli list --json                             # clean JSON on stdout
python3 $P --expect fail --json -- mycli get no-such-id --json     # errors are JSON in JSON mode
python3 $P --expect fail -- env -u MYCLI_TOKEN mycli list          # missing auth names the variable
# Test environment only
python3 $P --expect fail -- mycli deploy                           # missing flag: fails fast, no prompt
python3 $P --expect fail -- mycli delete <throwaway-item>          # refuses without --yes
```

3. Check by hand what the probe can't judge:
   - Read each error in `stderr.tail` as if you knew nothing else. Does it tell you the next command?
   - Compare state before and after `--dry-run`. Nothing may change.
   - Run a write twice. The second run must not duplicate anything.
   - Ask for a list longer than the limit. The output must say it was cut off.
4. Report using this table, worst first. Every "fail" needs the command and what it printed. Never mark a rule "pass" from reading code alone.

| Rule | Result | Evidence | Fix |
|---|---|---|---|
| Runs unattended | fail | `mycli deploy` hung for 20s at `Environment?` | Error out when `--env` is missing and stdin is not a TTY |
| Retries are safe | not tested | No test account for `mycli create` | n/a |

A finding is a lead, not a verdict. A probe that times out may only be slow, and `git diff --exit-code` exits 1 by design. If a documented exit code explains the finding, it's a pass.

## 4. Fix without breaking callers

- **Existing output is an API.** Scripts parse it. Add a JSON mode next to the text output instead of changing the text. Adding JSON fields is safe; renaming or removing them is not.
- **Keep interactive mode for people.** Prompt only when stdin is a TTY and the value is missing.
- **Turn every fixed finding into a test** in the project's own test suite: run the built binary with an empty stdin, then assert on the exit code and parsed stdout. Otherwise the next command added will prompt again.
- Re-run the failing probe and show that it now passes.

## 5. MUST NOT

- Print anything except the JSON document (or one JSON value per line) on stdout in JSON mode, including "Done!" and update notices
- Exit 0 after printing an error
- Skip validation in `--dry-run`, or let it write "just" a cache entry or a log row that other commands read
- Detect specific agents by environment variable to change behavior. Check for a TTY and honor explicit flags
- Add a flag to every command for a need nobody has. Fix what a probe or a real agent run showed

## Related

[`cli-for-agents`](https://github.com/cursor/plugins/tree/main/cli-for-agent) by Cursor is a shorter design checklist. This skill adds the probe, evidence-based audits, and compatibility rules.
