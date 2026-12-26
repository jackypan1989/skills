---
name: rust-verify
description: >
  Check Rust code where ordinary tests miss the bug, by picking proptest, Miri, loom, or Kani to fit
  the question and proving the check can fail. Use when writing, changing, or reviewing unsafe code,
  raw pointers, atomics, lock-free or hand-written synchronization, parsers, decoders, or arithmetic
  on untrusted input; when a test is flaky because of a race; or when the user asks to verify, prove,
  model-check, or property-test Rust code.
  Invoke for: Rust unsafe, undefined behavior, soundness, data race, memory ordering, Miri, loom, Kani, proptest.
allowed-tools: Bash(cargo:*) Bash(rustc:*) Bash(rustup:*) Bash(git:*) Bash(du:*) Bash(df:*) Read Write Edit Glob Grep
---

# Rust Verify

An ordinary test checks the cases someone thought of. These tools check many more, but each one is blind to whole classes of bugs and still reports success. Pick the tool from the question, then make the check fail once before you trust it.

**Precedence:** project instructions (CLAUDE.md, AGENTS.md, existing test setup) override this skill. If the project already uses one of these tools, follow its setup. If `rust-dev` is installed, follow its build budget; the loom command below is the one place that needs `--release`.

## 1. Choose the target

If the user named the code, start there. Otherwise look for it:

```bash
git grep -nE 'unsafe (\{|fn|impl)|Ordering::(Relaxed|Acquire|Release|AcqRel)|from_raw_parts|MaybeUninit|transmute|get_unchecked' -- '*.rs'
git grep -nE 'fn (parse|decode|read|from_bytes|try_from)[a-z_]*' -- '*.rs'
```

Pick the one where a bug would hurt users most and tests are least likely to reach it. Then **write the property as one plain sentence** before you pick a tool, such as "a reader never sees the value before it is fully written". If you can't, read more code first.

Safe, single-threaded code with a few cases needs unit tests, not this skill.

## 2. Let the question pick the tool

| Question | Tool | A pass means |
|---|---|---|
| Does it hold for all sorts of inputs? (round trip, never panics, matches a simple version) | **proptest** | No failure in the inputs it sampled |
| Does this `unsafe` code cause undefined behavior? | **Miri** | No UB in the exact runs your tests made |
| Can threads interleave so that my own atomics or locks break? | **loom** | No failure in any interleaving it can model, for this small scenario |
| Does it hold for *every* input up to a size? (overflow, bounds, panics) | **Kani** | Proven up to the bound you set |

Start with the cheapest that can answer: proptest, then Miri, then loom or Kani. Often you need two:

- **`unsafe` behind a safe API:** Miri over tests that cover every branch and edge size. Add Kani if the safety argument is index or length arithmetic.
- **`unsafe` plus atomics:** loom for the ordering, Miri for the pointers.
- **Parser:** proptest first. Add Kani for a small piece such as a header or a length check. For a large grammar or deeply nested input, use [`cargo-fuzz`](https://rust-fuzz.github.io/book/cargo-fuzz.html) instead; Kani gets slow quickly there.
- **Too many threads or steps for loom:** [`shuttle`](https://github.com/awslabs/shuttle) samples schedules at random. It scales further, but a pass is not a proof.

### What each tool can't see

| Tool | Blind spot |
|---|---|
| proptest | Rare values. It tries 256 cases by default, so an off-by-one at one exact length can easily get through |
| Miri | Inputs and interleavings your tests don't run; most FFI and networking |
| loom | Anything that isn't a `loom` type: a `std` atomic makes a broken test **pass**. It treats `SeqCst` accesses as `AcqRel`, which causes false alarms, and it misses some `Relaxed` reorderings |
| Kani | Threads (it runs atomics as sequential code), aliasing rules, invalid values, unaligned pointers. **A Kani pass does not make `unsafe` code sound**, so run Miri too |

## 3. Install only what you picked

proptest and loom are ordinary dependencies. The others take disk space, so check `df -h` and tell the user before installing:

| Tool | Install | Disk |
|---|---|---|
| Miri | `rustup toolchain install nightly --profile minimal -c miri,rust-src` | about 0.8 GB |
| Kani | `cargo install --locked kani-verifier && cargo kani setup` | about 1 GB, including its own toolchain |

Don't change the project's default toolchain. Use `cargo +nightly miri`; Kani selects its own. Kani has prebuilt releases for x86-64 Linux and for macOS only.

## 4. Write the check

Setup, code, and tool-specific errors are in [references/recipes.md](references/recipes.md). Read the section for the tool you picked.

```bash
cargo test -p <crate> <filter>                                                    # proptest
cargo +nightly miri test -p <crate> <filter>                                      # Miri
RUSTFLAGS="--cfg loom" cargo test -p <crate> --test <loom_test> --release         # loom
cargo kani -p <crate> --harness <name> --output-format terse \
  -Z unstable-options --harness-timeout 2m                                        # Kani
```

- **Call the real code.** Don't copy the function into the test or model it by hand.
- **Keep it small.** Two threads with one or two operations each for loom; the smallest input that reaches every branch for Kani.
- Give each check a comment with the property, the bound, and the command that runs it.

## 5. Prove it can fail

Do this for every check, even if it passed the first time:

1. **Confirm it ran.** Look for the test name and a count above zero. `running 0 tests` exits 0, and that is what a loom test prints when `--cfg loom` is missing. For Kani, look for `1 successfully verified` and every `cover` satisfied.
2. **Break the real code** in the way the property forbids: `Release` to `Relaxed`, `<` to `<=`, or a removed bounds check. Commit or stash other work first so that you can undo exactly this change.
3. **Run the check.** It must fail, and for the reason you expect. A compile error doesn't count.
4. **Undo the break** and confirm that the check passes again.

If it still passes on broken code, the check has a gap. Look at the blind spots above, then fix the check or switch tools. Don't pick an easier break.

## 6. When it finds something

- **Decide whether it is real.** Turn the counterexample into a short list of steps in the code's own terms. If you can't, suspect the check: a missing precondition, or loom's `SeqCst` limit.
- **A real bug is a finding.** Report it. Don't narrow the inputs, add a `kani::assume`, or ignore the test to get a pass. Every `assume` must match something the callers guarantee.
- Fix the code only if the user asked for a fix. Keep the counterexample as an ordinary regression test.

## 7. Keep it running

Use the project's CI if there is one: proptest on every run, Miri and loom when the covered files change, Kani on a schedule if it takes minutes. Pin the nightly date and the Kani version, because both change what they report. Ask before adding a CI job that slows every pull request.

## Report

For each check, say:
- the property in one sentence, and why you picked this tool
- the result, with the bound: "every input up to 16 bytes" or "2 threads, 1 write each", never just "verified"
- the break you used and the error it produced
- what is still unchecked, including the tool's blind spots that matter here
