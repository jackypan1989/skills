---
name: rust-dev
description: >
  Rust workflow with a strict disk/CPU budget. Use when writing, modifying, reviewing, or
  debugging Rust code; running cargo check/build/test/clippy; fixing ownership, borrow, lifetime,
  error-handling, or async issues; editing Cargo.toml or profiles; or when builds are slow, target/ is
  huge, disk or CPU is maxed out, rust-analyzer is sluggish, or cargo prints "Blocking waiting for file lock".
  Invoke for: Rust, Cargo, cargo check, clippy, compile time, build performance, disk usage, target dir, wasm.
allowed-tools: Bash(cargo:*) Bash(rustc:*) Bash(rustup:*) Bash(du:*) Bash(pgrep:*) Bash(sysctl:*) Bash(nproc:*) Read Write Edit Glob Grep
---

# Rust Dev (resource-frugal)

A merge of the top-ranked Rust skills, plus a strict disk/CPU budget:
- **rust-engineer** from [`Jeffallan/claude-skills`](https://github.com/Jeffallan/claude-skills): core workflow and MUST / MUST NOT
- [`actionbook/rust-skills`](https://github.com/actionbook/rust-skills): ask "why" before fixing, performance priorities
- **rust-best-practices** from [`apollographql/skills`](https://github.com/apollographql/skills/tree/main/skills/rust-best-practices): detailed rules. Read its chapters if that skill is installed, or open the link

**Precedence:** project instructions (CLAUDE.md, AGENTS.md, project scripts and docs) override this skill. If a project requires workspace-wide clippy, its own target-dir or worktree policy, a cleanup script, or background builds, follow the project. Within this skill, Section 0 overrides the other sections.

---

## 0. Resource budget (follow before every cargo invocation)

Rust builds fill disks fast: a single mid-sized workspace's `target/` easily passes 3 GB, and every toolchain in `~/.rustup` costs 0.5–1.6 GB. Find the core count if you need it: `sysctl -n hw.ncpu` (macOS) or `nproc` (Linux).

### First, learn the project (once per session, cheap)
- Read the root `Cargo.toml`: workspace members, `[profile.*]` settings, and each crate's target (host or `wasm32-unknown-unknown`)
- Check for `rust-toolchain.toml`, `.cargo/config.toml`, `package.json` scripts, `wrangler.toml`, `Dioxus.toml`, `Makefile`/`justfile`
- **Find out which dev commands trigger release builds.** For example, `wrangler dev` runs `[build] command`, and that is often a `--release` script. Never run those casually.

### Rules

| Rule | Why |
|---|---|
| **Use `cargo check`, not `cargo build`**, unless an artifact is actually needed | Skipping codegen and linking cuts CPU and disk use to roughly ⅓–½ |
| **Always scope to one crate**: `cargo check -p <crate>` | Only use `--workspace` when the change really crosses crates |
| Pass `--target` for non-host crates (e.g. `--target wasm32-unknown-unknown`) | This reuses the cache the real build tool uses, instead of building a second host copy |
| **No `--release`**, no release bundling (e.g. `dx bundle --release`, `worker-build --release`, `npm run build`), unless the user or project instructions ask for it | Release profiles with `lto = true` + `codegen-units = 1` are the most expensive builds there are |
| **No full `cargo clean`** unless the user or project instructions ask for it | Rebuilding the whole dependency tree from scratch is expensive. For stale artifacts, sweep instead ([references/build-perf.md](references/build-perf.md), section A; `cargo sweep` alone does nothing on Cargo 1.100+). If one crate's build state is corrupt (stale `OUT_DIR`, a broken incremental cache, an ICE after a toolchain change), use `cargo clean -p <crate>` |
| **One cargo process at a time.** Don't run cargo in parallel or in the background | Concurrent runs fight over the `target/` lock and waste CPU |
| Before building, check whether a watcher is already compiling (command below) | If one is running, don't start a competing build. Read its output if you can; otherwise run only the scoped `cargo check` |
| **Never set a fresh `CARGO_TARGET_DIR`.** Avoid building in a second git worktree; if you must, let it have its own `target/` | Each extra target dir costs 2–3 GB plus a full rebuild |
| **Never share one `CARGO_TARGET_DIR` or `build.build-dir` between worktrees of the same repo** | Cargo can treat the other worktree's build as fresh, so `cargo check` passes on code that doesn't compile |
| Narrow tests: `cargo test -p <crate> <filter>` | Run the full suite only once, at the end |
| Run clippy once, when finishing: `cargo clippy -p <crate> --all-targets -- -D warnings` | Not after every edit |
| Keep output short: `--message-format short` for `check`, or pipe through `tail -40`. Leave clippy on its default format | Saves context and avoids re-running just to read errors. The short format can drop the `reason` of a project's banned functions, which says what to use instead |
| **Before adding a dependency**, ask: is `default-features = false` enough? Can std do it? | Every dependency adds compile time and disk, and bloats wasm output |

Watcher check (macOS and Linux):
```bash
pgrep -fl '[d]x serve|[c]argo[ -]watch|[b]acon|[t]runk serve'
```
Keep the brackets: without them the pattern matches the shell that runs this command, so it always reports a watcher. rust-analyzer is left out on purpose: it runs whenever an editor is open, and you can't read its results.

Minimal-cost verification loop:
```bash
cargo check  -p <crate> [--target <triple>] --message-format short
cargo test   -p <crate> <filter>                        # host-runnable crates only
cargo clippy -p <crate> --all-targets -- -D warnings    # once, when finishing
cargo fmt --check
```

---

## 1. Core workflow (from rust-engineer)

1. **Analyze ownership.** Who owns the data? Borrow or move? Annotate lifetimes only where inference fails.
2. **Design types and traits.** Make illegal states unrepresentable (newtypes, enums, type state).
3. **Implement safely.** Keep `unsafe` to a minimum, and give every `unsafe` block a `// SAFETY:` comment stating its invariants.
4. **Handle errors.** Use `Result` + `?`. Use `thiserror` in libraries and `anyhow` in binaries.
5. **Validate** with the Section 0 loop.

## 2. Ask "why" before fixing (from actionbook/rust-skills)

On a compile error, ask what the design is trying to express. Don't reach for `.clone()` or `Rc<RefCell<_>>` just to make it compile.
- E0382 (use after move): does this need ownership at all? Pass `&T` instead.
- E0499/E0502 (borrow conflict): should the struct be split, or the borrow scope shortened?
- E0597 (doesn't live long enough): who should own this data?
- `Send`/`Sync` errors: does this really cross threads? On wasm32 it usually doesn't.

Performance priority: **algorithm (10–1000×) > data structure (2–10×) > allocations (2–5×) > cache (1.5–3×)**. Measure first.

## 3. MUST / MUST NOT

**MUST**
- Take `&str` and `&[T]` parameters instead of `String` and `Vec<T>`. Use `Cow<'_, T>` when ownership is ambiguous.
- Pre-size with `Vec::with_capacity`. Chain iterators and avoid intermediate `.collect()` calls.
- Write doc comments on public APIs and unit tests for pure logic.
- In workspaces, pin shared dependency versions in `[workspace.dependencies]` so the same crate doesn't compile twice.

**MUST NOT**
- `unwrap()` in production code (tests are fine; otherwise use `expect("reason")`)
- `.clone()` just to silence the borrow checker
- Blocking calls inside async code
- Ignoring clippy. To make an exception, use `#[expect(<lint>, reason = "...")]`, not `#[allow]`.
- Pulling in a heavy dependency for a small feature, especially for wasm targets

## 4. More

- `unsafe`, atomics, hand-written synchronization, or parsers of untrusted input → the `rust-verify` skill, if installed
- The same mistake keeps coming back → the `rust-guardrails` skill, if installed
- Slow builds, full disk, profile tuning, rust-analyzer settings → [references/build-perf.md](references/build-perf.md)
- Detailed rules (clippy config, error hierarchies, dispatch choices) → [apollographql rust-best-practices](https://github.com/apollographql/skills/tree/main/skills/rust-best-practices)
