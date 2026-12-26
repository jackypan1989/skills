# Build performance & disk usage

Sources: [Cargo Book – Optimizing Build Performance](https://doc.rust-lang.org/cargo/guide/build-performance.html),
[Rust Performance Book – Compile Times](https://nnethercote.github.io/perf-book/compile-times.html),
[Kobzol – Disable debuginfo to improve compile times](https://kobzol.github.io/rust/rustc/2025/05/20/disable-debuginfo-to-improve-rust-compile-times).

## Diagnose first

```bash
du -sh target/* | sort -h                    # which profile/target is biggest
du -sh ~/.rustup/toolchains/* ~/.cargo/registry ~/.cargo/git
cargo build -p <crate> --timings             # writes target/cargo-timings/*.html, shows slowest deps
cargo tree -d                                # dependencies compiled in two versions
```

## A. Disk

| Action | Effect | How |
|---|---|---|
| Line-tables-only debuginfo in dev | target/debug ~30–50% smaller, and faster builds | `[profile.dev] debug = "line-tables-only"`. Backtraces keep file and line, but lldb/gdb lose local variables, so skip this if you step through code in a debugger |
| No debuginfo for dependencies | Dependency debuginfo is usually the biggest disk hog | `[profile.dev.package."*"] debug = false` |
| Sweep stale artifacts | Can free several GB | Depends on the Cargo version, see [Sweeping](#sweeping) |
| Remove unused toolchains | 0.5–1.6 GB each | `rustup toolchain list`, then `rustup toolchain uninstall <ver>`. Check that no project's `rust-toolchain.toml` pins it first |
| `~/.cargo` download cache | Auto-GC since Cargo 1.88 | Nothing to do |
| Few worktrees with their own `target/` | 2–3 GB each | Remove `target/` along with the worktree when you're done. Don't share one to save space, see [Worktrees](#worktrees) |

### Sweeping

Check `cargo --version` first. Cargo 1.100 [moved build artifacts](https://github.com/rust-lang/cargo/pull/17354) to `target/<profile>/build/<pkg>/<hash>/`.

- **Cargo 1.99 and older:** `cargo install cargo-sweep` once, then `cargo sweep --time 14` (not used in 14 days) or `cargo sweep --installed` (from uninstalled toolchains).
- **Cargo 1.100 and newer:** cargo-sweep 0.8.0 doesn't know the new layout. It reports "Cleaned nothing" and exits successfully, however old the artifacts are ([support is an open PR](https://github.com/holmgr/cargo-sweep/pull/150)). Use [`scripts/sweep-units.sh`](../scripts/sweep-units.sh) from this skill, while no cargo process is running:

```bash
<skill-dir>/scripts/sweep-units.sh --days 14 target            # dry run: lists units and total size
<skill-dir>/scripts/sweep-units.sh --days 14 --delete target   # confirm with the user first
```

The script goes by file access times. If the dry run lists nearly every unit of a project in active use, the filesystem isn't recording them; don't delete, because it would cost a full rebuild.

### Worktrees

Don't point two worktrees of one repo at the same `CARGO_TARGET_DIR` or `build.build-dir`. Workspace crates get the same hash in both, and cargo decides freshness by file times, so it can reuse the other worktree's result. On Cargo 1.100.1, editing worktree B to contain a type error, then running `cargo check` in A and then in B, printed `Finished` in B. With its own target dir, B failed as it should.

To share compiled dependencies across worktrees, use sccache instead (see section B).

## B. CPU / build speed

| Action | Notes |
|---|---|
| Use `cargo check` while iterating | Skips codegen and linking |
| Keep release pipelines out of the dev loop | If a dev server's build hook runs `--release` (e.g. `wrangler dev` → build script), add a dev build script without `--release` and point a dev env at it |
| Cap parallel jobs so the machine stays responsive | Set `[build] jobs = -2` in `~/.cargo/config.toml` (negative means "all cores minus N", Cargo 1.68+), or use `nice -n 10 cargo ...` |
| macOS: add terminals to **Developer Tools** | System Settings → Privacy & Security → Developer Tools → add Terminal/iTerm/VS Code/Ghostty. This stops XProtect from scanning every new binary, including build scripts. Only do it for tools you trust |
| macOS: keep Spotlight out of `target/` | Add `target/` under System Settings → Spotlight → Privacy. Cargo already excludes newly created `target/` dirs from Time Machine; run `tmutil addexclusion target` only for old ones |
| macOS linker | ld-prime (Xcode 15+) is already fast, so mold/lld aren't needed |
| Linux linker | x86_64 Linux uses lld by default since Rust 1.90. On other targets or older toolchains, try `mold` (`-C link-arg=-fuse-ld=mold`); it's optional |
| Optimize deps in dev (optional) | `[profile.dev.package."*"] opt-level = 1` makes dev binaries faster but the first build slower. Only use it if dev runtime is too slow |
| sccache | Little gain for a single project and costs extra disk. Only worth it when many projects or worktrees share dependencies |
| Nightly parallel frontend | `RUSTFLAGS="-Zthreads=8"` is nightly-only. Not worth switching toolchains for |

## C. rust-analyzer (a hidden CPU hog)

- It runs `cargo check` on every save. `"rust-analyzer.check.command": "clippy"` makes each save heavier, so prefer `check`.
- For wasm-only projects, set `"rust-analyzer.cargo.target": "wasm32-unknown-unknown"` so RA doesn't build a separate host copy.
- `"rust-analyzer.cargo.targetDir": true` moves RA into `target/rust-analyzer`. That removes lock fights with the terminal but **doubles disk**. Enable it only if "Blocking waiting for file lock" happens often.
- `"rust-analyzer.checkOnSave": false` turns save-checks off completely; run checks manually instead.

## D. Recommended profile snippet (confirm before applying)

```toml
[profile.dev]
debug = "line-tables-only"

[profile.dev.package."*"]
debug = false
```

`[profile.*]` is only honored in the workspace root `Cargo.toml`; in a member crate it is ignored (cargo prints a "profiles for the non root package will be ignored" warning). Custom profiles with `inherits = "dev"` (e.g. Dioxus's `wasm-dev` / `server-dev`) pick this up automatically.
