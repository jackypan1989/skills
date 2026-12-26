# Contract details

Sources: [Command Line Interface Guidelines](https://clig.dev),
[Rewrite Your CLI for AI Agents](https://justin.poehnelt.com/posts/rewrite-your-cli-for-ai-agents/) (Justin Poehnelt),
[The Complete Guide to pstack, part 1](https://www.techtwitter.com/articles/the-complete-guide-to-pstack-pt-1-2094457600259842065) (Lauren Tan).

These are defaults for a new CLI. In an existing one, keep whatever consistent convention it already has.

## A. JSON output

Success goes to stdout. Say when a list was cut off, and how to continue:

```json
{"items": [{"id": "dep_1", "status": "live"}], "truncated": true, "next_cursor": "abc"}
```

- Use the same field name for the same thing in every command, so the `id` from `list` can go straight into `get`.
- An empty list is a success: print the usual shape with `"items": []` and exit 0.
- Use ISO 8601 with a time zone for times, and put units in number names (`duration_ms`, `size_bytes`).
- For long or streaming results, print one JSON object per line (NDJSON), so a reader can stop early.
- Let callers select fields (`--fields id,status`, or `--json id,status` as in `gh`). Every unused field costs the agent context.

## B. Errors

In JSON mode, print the error as JSON too. Put it on stderr and leave stdout empty, so a pipeline never mistakes an error for data:

```json
{"error": {"code": "unknown_environment", "message": "unknown environment \"prod\"", "accepted": ["staging", "production"], "retryable": false}}
```

- `code` is stable and meant for programs. `message` is for reading and may change.
- `retryable` stops an agent from repeating a request that can never succeed. For rate limits, add `retry_after_seconds`.
- Report every validation problem at once. One error per run costs the agent one round trip each.
- Stack traces belong behind `--verbose`.

## C. Exit codes

Start small and list the codes in `--help`:

| Code | Meaning |
|---|---|
| 0 | It worked, including "already done" |
| 1 | It failed at run time |
| 2 | The command was called wrong. Retrying it unchanged is pointless |

Add another code only when callers would branch on it, such as "check ran and found problems" versus "check could not run". For partial failure, exit non-zero and list what succeeded and what didn't, so the caller retries only the rest.

## D. Dry run

- Share one code path: build the plan, then either print it or apply it. A separate dry-run path drifts from the real one.
- Validate everything the real run would, including permissions where the API allows it.
- Print the plan in the same format as the result, marked with `"dry_run": true`.
- If a side effect can't be previewed, say so in the output.

## E. Input

Agents make different mistakes from people: they invent IDs, paste a whole URL where an ID belongs, and escape things twice. Validate before any network call or write:

- Reject control characters, and reject `?`, `#`, `%`, and `/` in IDs whose format doesn't allow them.
- For a path that must stay inside a directory, resolve it (including symlinks) before checking. Looking for `..` in the string is not enough.
- Accept nested or long input from a file or stdin (`--input payload.json`, `--input -`), because quoting JSON inside a shell argument is easy to get wrong.
- Reject unknown flags and unknown JSON keys by name, with the closest match. Ignoring them hides a typo.

## F. Text from outside

Output that contains text other people wrote (issues, emails, web pages) can carry instructions aimed at the agent. Keep it in its own JSON field, never mixed into the CLI's own messages or hints. That doesn't make it safe, but it lets the caller tell the two apart.

## G. Help

- Put examples in every subcommand's help, with values that work.
- Mark which flags are required, list the accepted values, and show defaults.
- Say whether the command writes anything.
- For a large CLI, add a machine-readable description (such as `mycli schema <command>`) generated from the argument parser, so it can't go stale.
