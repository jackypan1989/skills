# skills

Project-agnostic agent skills. They work with Claude Code, Cursor, Codex, and any other agent supported by the [`skills`](https://github.com/vercel-labs/skills) CLI.

## Skills

| Skill | What it does |
|---|---|
| [`rust-dev`](skills/rust-dev/SKILL.md) | A Rust workflow with a strict disk/CPU budget. It uses `cargo check` over `build`, scopes commands to one crate, avoids casual release builds and full `cargo clean`, and runs one cargo process at a time. It also covers ownership-first design and clippy hygiene. [`references/build-perf.md`](skills/rust-dev/references/build-perf.md) covers debuginfo profiles, sweeping stale artifacts (including Cargo 1.100's new layout), worktrees, job limits, linkers, macOS XProtect/Spotlight, and rust-analyzer tuning. |
| [`rust-guardrails`](skills/rust-guardrails/SKILL.md) | Turns the mistakes agents keep repeating in a Rust project into types, clippy rules, or CI checks. It mines git history and review comments for repeats, picks the strongest guard that works, and uses [`prove-guard.sh`](skills/rust-guardrails/scripts/prove-guard.sh) to put a past mistake back and confirm the guard fails. |
| [`agent-cli`](skills/agent-cli/SKILL.md) | Designs and audits command-line tools that agents run unattended: no prompts, JSON output, clear exit codes, errors that say what to do next, `--dry-run`, and safe retries. Audits run the real binary with [`probe-cli.py`](skills/agent-cli/scripts/probe-cli.py), which gives it no terminal and an empty stdin and reports hangs, prompts, stray colors, and errors that exit 0. |
| [`skill-eval`](skills/skill-eval/SKILL.md) | Finds out whether a skill helps, then cuts what doesn't. It runs the same tasks with the full skill, a trimmed copy, and no skill, checks the results against a rule fixed beforehand, and blinds the outputs for a judge. [`scripts/skill_eval.py`](skills/skill-eval/scripts/skill_eval.py) builds the workspaces, runs them with a cost ceiling, and prints the comparison. |
| [`rust-verify`](skills/rust-verify/SKILL.md) | Checks unsafe code, concurrency, and parsers where ordinary tests miss the bug. It picks proptest, Miri, loom, or Kani from the question, says what each one can't see, and breaks the real code once to prove the check can fail. [`references/recipes.md`](skills/rust-verify/references/recipes.md) has setup, templates, and the cases where each tool passes without checking anything. |

## Install

### With the `skills` CLI (any agent)

```bash
# all skills
npx skills add jackypan1989/skills

# one skill, installed globally for every project
npx skills add jackypan1989/skills --skill rust-dev -g

# update later
npx skills update
```

### As a Claude Code plugin

```
/plugin marketplace add jackypan1989/skills
/plugin install rust-dev@jackypan1989-skills
/plugin install rust-guardrails@jackypan1989-skills
/plugin install agent-cli@jackypan1989-skills
/plugin install skill-eval@jackypan1989-skills
/plugin install rust-verify@jackypan1989-skills
```

### Manually

Copy `skills/<name>/` into `~/.claude/skills/` (personal) or `.claude/skills/` (per project).

## Layout

```
skills/<name>/SKILL.md          # the skill itself (YAML frontmatter + instructions)
skills/<name>/references/*.md   # extra detail, loaded on demand
skills/<name>/scripts/*         # helper scripts the skill runs
.claude-plugin/marketplace.json # Claude Code plugin manifest
```

To add a skill:

1. Create `skills/<name>/SKILL.md`.
2. Add an entry to `plugins` in `.claude-plugin/marketplace.json`.
3. Add a table row and a `/plugin install` line to this README.
4. Run `python3 scripts/check_skills.py` (needs PyYAML). CI runs the same check on every pull request.

## Credits

`rust-dev` draws on these skills and references:

- [Jeffallan/claude-skills: `rust-engineer`](https://github.com/Jeffallan/claude-skills) (MIT): core workflow and MUST / MUST NOT rules
- [actionbook/rust-skills](https://github.com/actionbook/rust-skills): the "ask why before fixing" approach and performance priorities
- [apollographql/skills: `rust-best-practices`](https://github.com/apollographql/skills/tree/main/skills/rust-best-practices) (MIT): linked for detailed rules
- [Cargo Book: Optimizing Build Performance](https://doc.rust-lang.org/cargo/guide/build-performance.html) and the [Rust Performance Book](https://nnethercote.github.io/perf-book/compile-times.html)

`rust-guardrails` adapts the approach of [`correct`](https://github.com/cursor/plugins/blob/main/pstack/skills/correct/SKILL.md) from Lauren Tan's pstack (MIT) to Rust.

`agent-cli` draws on:

- [awesome-headless-agents](https://github.com/jackypan1989/awesome-headless-agents): the headless test
- [The Complete Guide to pstack, part 1](https://www.techtwitter.com/articles/the-complete-guide-to-pstack-pt-1-2094457600259842065) by Lauren Tan: subcommands, `--dry-run`, and errors that tell the agent what to do instead
- [cursor/plugins: `cli-for-agents`](https://github.com/cursor/plugins/tree/main/cli-for-agent) (MIT): design checklist
- [Rewrite Your CLI for AI Agents](https://justin.poehnelt.com/posts/rewrite-your-cli-for-ai-agents/) by Justin Poehnelt: input validation and output limits

`skill-eval` draws on [Lauren Tan's pstack](https://github.com/cursor/plugins/tree/main/pstack) (MIT): the [`no-prose`](https://github.com/cursor/plugins/blob/main/pstack/skills/no-prose/SKILL.md) skill and its eval playbook

`rust-verify` adapts the approach of [`create-formal-verification-skill`](https://github.com/cursor/plugins/blob/main/pstack/skills/create-formal-verification-skill/SKILL.md) from Lauren Tan's pstack (MIT) to Rust. The tool limits come from the [Miri](https://github.com/rust-lang/miri), [loom](https://docs.rs/loom), [Kani](https://model-checking.github.io/kani/), and [proptest](https://proptest-rs.github.io/proptest/) docs.

## License

[MIT](LICENSE)
