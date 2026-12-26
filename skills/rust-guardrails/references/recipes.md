# Recipes

Checked with Cargo and Clippy 1.100. On an older toolchain, confirm that a lint or key exists before you use it. An unknown key in `clippy.toml` is an error that lists the valid ones.

## A. Mistake-to-lint table (level 3)

| Repeated mistake | Lint |
|---|---|
| `unwrap()` / `expect()` in production code | `clippy::unwrap_used`, `clippy::expect_used` (set `allow-unwrap-in-tests` / `allow-expect-in-tests` in `clippy.toml`) |
| `let _ =` hides a `Result` | `clippy::let_underscore_must_use` |
| A future is created but never awaited | `clippy::let_underscore_future`, plus rustc's `unused_must_use` |
| `map_err(\|_\| ...)` drops the cause | `clippy::map_err_ignore` |
| A `_ =>` arm hides a new enum variant | `clippy::wildcard_enum_match_arm` |
| `as` truncates a number | `clippy::cast_possible_truncation`, `clippy::cast_sign_loss` |
| A lock or `RefCell` borrow is held across `.await` | `clippy::await_holding_lock`, `clippy::await_holding_refcell_ref` |
| `unsafe` without a reason | `clippy::undocumented_unsafe_blocks` |
| Leftover `dbg!`, `todo!`, `println!` | `clippy::dbg_macro`, `clippy::todo`, `clippy::print_stdout` |
| `#[allow]` to get past a lint | `clippy::allow_attributes`, `clippy::allow_attributes_without_reason` |

```toml
# root Cargo.toml
[workspace.lints.clippy]
let_underscore_must_use = "deny"
disallowed_methods = "deny"

# every member's Cargo.toml
[lints]
workspace = true
```

A member without `[lints] workspace = true` gets none of these rules. Cargo 1.100 only warns about it, and `cargo clippy -- -D warnings` still exits 0. Set `CARGO_BUILD_WARNINGS=deny` in CI to make that warning fail the job.

## B. Ban list (level 4)

```toml
# clippy.toml in the workspace root
disallowed-methods = [
  { path = "std::env::var", reason = "read settings once, at startup", replacement = "crate::config::get" },
  { path = "std::thread::sleep", reason = "blocks the async executor; use tokio::time::sleep" },
]
disallowed-types  = [{ path = "std::collections::HashMap", reason = "output order must be stable", replacement = "std::collections::BTreeMap" }]
disallowed-macros = [{ path = "std::println", reason = "use tracing::info!" }]
disallowed-fields = [{ path = "my_crate::Config::secret", reason = "use Config::secret()" }]
await-holding-invalid-types = [{ path = "my_crate::Permit", reason = "drop it before .await" }]
```

- **Reasons can go missing.** `--message-format short` prints `reason` only when there is also a `replacement`. Use the default format in CI.
- **`replacement` is a real edit.** `cargo clippy --fix` inserts it, so give it only when the path takes the same arguments. Otherwise put the advice in `reason`.
- **Typos only warn.** A path that doesn't resolve gives "does not refer to a reachable function", and the rule does nothing.
- **The nearest `clippy.toml` wins, and files are not merged.** A crate with its own file loses every rule in the root file, so copy the shared rules into it.
- **The ban has no context.** It can't mean "only in async code" or "only in handlers". Move that code to its own crate with its own `clippy.toml`, or use a type.
- Banning a trait method also catches calls through concrete types and `dyn`.

## C. Types (levels 1 and 2)

Swapped or unchecked values:

```rust
pub struct UserId(u64); // private field: the only way in is `parse`

impl UserId {
    pub fn parse(raw: &str) -> Result<Self, ParseIdError> { /* validate here */ }
}
```

Don't add `From<u64>`, `Deref`, or a derived `Deserialize`: each one creates a way around `parse`. Use `#[serde(try_from = "String")]`.

Steps in the wrong order: make each step consume `self` and return the next type (`Draft::validate(self) -> Result<Validated, _>`), and define `send` only on `Validated`.

Keep a type guard from being undone with a `compile_fail` doctest:

````rust
/// ```compile_fail
/// let id = my_crate::UserId(42); // the field is private
/// ```
````

It passes on *any* compile error, including a typo. Stable Rust doesn't check the code in `compile_fail,E0603` either. Pair it with a normal doctest that uses the same imports, and keep the failing one to a single line. Doctests run only for library crates, and `--all-targets` skips them, so CI needs `cargo test --doc`.

## D. When clippy can't express it (level 5)

- **Dependencies:** `cargo-deny` with `[bans]`. Its `wrappers` list allows a banned crate only through the named crates.
- **Syntax patterns:** an `ast-grep` rule with a `message` that names the replacement. It matches syntax and doesn't resolve types, so renamed imports get past it.
- **Lists that must stay in sync:** first try to generate one from the other, or use an exhaustive `match`. Otherwise add a test that compares them.
- **Type-aware custom lints:** `dylint` works, but it ties the project to a nightly toolchain. Use it only when the class is frequent and nothing above catches it.
