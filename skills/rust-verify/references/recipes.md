# Recipes

Tested with proptest 1.12, loom 0.7.3, Kani 0.69, and Miri nightly 2026-12-25.

If you use loom or Kani, declare the `cfg` names, or rustc warns about them:

```toml
[lints.rust]
unexpected_cfgs = { level = "warn", check-cfg = ['cfg(loom)', 'cfg(kani)'] }
```

## proptest

```toml
[dev-dependencies]
proptest = "1"
```

```rust
proptest! {
    #[test]
    fn never_panics(b in proptest::collection::vec(any::<u8>(), 0..300)) {
        let _ = parse(&b);
    }

    #[test]
    fn round_trips(p in proptest::collection::vec(any::<u8>(), 0..=255)) {
        let bytes = encode(&p).unwrap();
        prop_assert_eq!(parse(&bytes), Some((&p[..], &[][..])));
    }
}
```

- **Good properties:** decode reverses encode, the output matches a slow but obvious version, an invariant holds after any list of operations. "Never panics" alone is weak.
- **Random bytes rarely get past the first check in a parser.** Also generate valid input, then cut it short or change one byte. In our test parser, 256 random inputs missed an off-by-one in the length check.
- **Search harder once** with `PROPTEST_CASES=20000 cargo test <filter>`. If a specific value matters, put it in the strategy: `prop_oneof![Just(0), Just(u8::MAX), any::<u8>()]`.
- **Commit `proptest-regressions/`.** It holds the seeds of past failures. A seed can stop reproducing the bug when the strategy changes, so also write the shrunken input as an ordinary test.

## Miri

Miri checks only what your tests execute, so write tests for the edges first: empty, one element, full, and drop in the middle of an operation.

| Need | Set in `MIRIFLAGS` |
|---|---|
| Try more thread schedules and addresses | `-Zmiri-many-seeds=0..16` |
| Repeat one failing seed | `-Zmiri-seed=<n>` |
| Read files, the clock, or environment variables | `-Zmiri-disable-isolation` |
| Check whether an aliasing error also breaks the newer rules | `-Zmiri-tree-borrows` |

- **Big-endian check:** `cargo +nightly miri test --target s390x-unknown-linux-gnu`. It needs no hardware or linker.
- **The first error stops the run,** so later tests haven't been checked. Fix it and run again.
- **Races:** Miri reports a race only if the threads reach it. A reader that polls once can finish before the writer starts, and then even 16 seeds find nothing. Make the reader loop until it sees the value, with `std::thread::yield_now()` in the loop.
- **`unsupported operation`** means Miri can't run that code, not that the code is wrong. Put `#[cfg_attr(miri, ignore)]` on that test only.
- **An aliasing error under Stacked Borrows only** (it passes with `-Zmiri-tree-borrows`) is still worth fixing. Neither set of rules is final.

**proptest under Miri** stops with an isolation error, because proptest looks for its regression file. It is also very slow. Use a small config:

```rust
fn config() -> ProptestConfig {
    if cfg!(miri) {
        ProptestConfig { cases: 8, failure_persistence: None, ..ProptestConfig::default() }
    } else {
        ProptestConfig::default()
    }
}

proptest! {
    #![proptest_config(config())]
    // tests
}
```

## loom

```toml
[target.'cfg(loom)'.dependencies]
loom = "0.7"
```

The code under test must use loom's types, so switch them in one module:

```rust
// src/sync.rs
#[cfg(loom)]
pub(crate) use loom::{cell::UnsafeCell, sync::atomic::{AtomicBool, Ordering}};
#[cfg(not(loom))]
pub(crate) use std::sync::atomic::{AtomicBool, Ordering};

// loom's UnsafeCell takes closures, so give std's the same shape.
#[cfg(not(loom))]
#[derive(Debug)]
pub(crate) struct UnsafeCell<T>(std::cell::UnsafeCell<T>);
#[cfg(not(loom))]
impl<T> UnsafeCell<T> {
    pub(crate) fn new(v: T) -> Self { Self(std::cell::UnsafeCell::new(v)) }
    pub(crate) fn with<R>(&self, f: impl FnOnce(*const T) -> R) -> R { f(self.0.get()) }
    pub(crate) fn with_mut<R>(&self, f: impl FnOnce(*mut T) -> R) -> R { f(self.0.get()) }
}
```

```rust
// tests/loom_slot.rs
#![cfg(loom)]
use loom::{sync::Arc, thread};
use my_crate::Slot;

#[test]
fn reader_never_sees_unpublished() {
    loom::model(|| {
        let slot = Arc::new(Slot::new());
        let writer = slot.clone();
        // SAFETY: publish is called once.
        let t = thread::spawn(move || unsafe { writer.publish(7) });
        if let Some(v) = slot.get() {
            assert_eq!(v, 7);
        }
        t.join().unwrap();
        assert_eq!(slot.get(), Some(7));
    });
}
```

- **Before you trust a pass,** search the code under test for `std::sync`, `core::sync`, `parking_lot`, and `crossbeam`. loom doesn't see any of them.
- **`UnsafeCell` through `with` / `with_mut` is what catches data races.** With a wrong ordering, loom reports `Causality violation: Concurrent read and write accesses`.
- **`Model exceeded maximum number of branches`** usually means a spin loop. Call `loom::thread::yield_now()` inside the loop.
- **A failure on `SeqCst` loads and stores** can be a false alarm, because loom treats them as `AcqRel`. `fence(SeqCst)` is modeled correctly. Don't add a fence just to satisfy loom: work out by hand whether the interleaving is allowed, and say so in the report.
- **Too slow:** cut threads and operations first. Then set `LOOM_MAX_PREEMPTIONS=3` and mention that bound in the report.
- **`--cfg loom` applies to every dependency.** Some crates change under it; tokio removes `tokio::net`, for example, so a crate that uses it stops compiling. Move the synchronization code to its own small crate, or use a different name such as `--cfg my_crate_loom`.
- **Always pass `--test <name>`** so that ordinary tests don't touch loom types outside `loom::model`, which panics.

## Kani

```rust
#[cfg(kani)]
mod verification {
    /// Property: parse never panics, and its two parts cover the whole input.
    /// Bound: every input up to 100 bytes.
    #[kani::proof]
    fn parse_splits_exactly() {
        let buf: [u8; 100] = kani::any();
        let n = kani::any_where(|n| *n <= buf.len());
        let input = &buf[..n];
        let result = super::parse(input);
        kani::cover!(result.is_some());
        if let Some((payload, rest)) = result {
            assert!(payload.len() == input[0] as usize);
            assert!(1 + payload.len() + rest.len() == n);
        }
    }
}
```

- **Put a `kani::cover!` on each interesting path.** Assumptions that contradict each other leave nothing to check, and Kani still prints `VERIFICATION:- SUCCESSFUL` and exits 0. The only sign is `0 of 1 cover properties satisfied`.
- **The bound must be able to reach the bug.** An 8-byte input can never show a problem at length 77.
- **Loops:** add `#[kani::unwind(N)]` with N one more than the most iterations. `unwinding assertion` in the output means N is too small, not that the code is wrong. Never turn off the unwinding checks to get a pass.
- **Get the failing input:** add `-Z concrete-playback --concrete-playback=print`. It prints a unit test with the exact values.
- **Use `--harness-timeout`, not `timeout`.** Killing `cargo kani` from outside leaves its `cbmc` process running at 100% CPU. If that happens, find it with `pgrep -fl cbmc` and stop only the one you started.
- **`Kani currently does not support concurrency`** is a warning, not an error. Atomics run as sequential code, so the pass says nothing about races. A harness that spawns threads may never finish.
- **Too slow:** shrink the input, use smaller integer types, or prove the inner function on its own.
