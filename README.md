# skills

Project-agnostic agent skills. They work with Claude Code, Cursor, Codex, and any other agent supported by the [`skills`](https://github.com/vercel-labs/skills) CLI.

## Skills

| Skill | What it does |
|---|---|
| [`rust-dev`](skills/rust-dev/SKILL.md) | A Rust workflow with a strict disk/CPU budget. It uses `cargo check` over `build`, scopes commands to one crate, avoids casual release builds and full `cargo clean`, and runs one cargo process at a time. It also covers ownership-first design and clippy hygiene. [`references/build-perf.md`](skills/rust-dev/references/build-perf.md) covers debuginfo profiles, sweeping stale artifacts (including Cargo 1.100's new layout), worktrees, job limits, linkers, macOS XProtect/Spotlight, and rust-analyzer tuning. |
| [`skill-eval`](skills/skill-eval/SKILL.md) | Finds out whether a skill helps, then cuts what doesn't. It runs the same tasks with the full skill, a trimmed copy, and no skill, checks the results against a rule fixed beforehand, and blinds the outputs for a judge. [`scripts/skill_eval.py`](skills/skill-eval/scripts/skill_eval.py) builds the workspaces, runs them with a cost ceiling, and prints the comparison. |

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

To add a skill, create `skills/<name>/SKILL.md` and add an entry to `plugins` in `.claude-plugin/marketplace.json`.

## Credits

`rust-dev` draws on these skills and references:

- [Jeffallan/claude-skills: `rust-engineer`](https://github.com/Jeffallan/claude-skills) (MIT): core workflow and MUST / MUST NOT rules
- [actionbook/rust-skills](https://github.com/actionbook/rust-skills): the "ask why before fixing" approach and performance priorities
- [apollographql/skills: `rust-best-practices`](https://github.com/apollographql/skills/tree/main/skills/rust-best-practices) (MIT): linked for detailed rules
- [Cargo Book: Optimizing Build Performance](https://doc.rust-lang.org/cargo/guide/build-performance.html) and the [Rust Performance Book](https://nnethercote.github.io/perf-book/compile-times.html)

`skill-eval` draws on [Lauren Tan's pstack](https://github.com/cursor/plugins/tree/main/pstack) (MIT): the [`no-prose`](https://github.com/cursor/plugins/blob/main/pstack/skills/no-prose/SKILL.md) skill and its eval playbook

## License

[MIT](LICENSE)
