#!/usr/bin/env python3
"""Run one command the way an unattended agent would, and report what breaks.

The command gets no terminal and an empty stdin, and is killed after a timeout.
The report is one JSON object on stdout. This script really runs the command:
only probe commands that are safe to run.

Exit codes: 0 no findings, 1 findings, 2 the probe itself could not run.
"""
import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

EXAMPLES = """examples:
  probe-cli.py --json -- mycli list --json
  probe-cli.py --expect fail --json -- mycli get no-such-id --json
  probe-cli.py --expect fail -- mycli deploy        # missing required flag
"""

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PROMPT = re.compile(
    r"(\[y/n\]|\(y/n\)|\(yes/no\)|press (enter|any key)|password:|passphrase:"
    r"|are you sure)[^\n]*\s*\Z",
    re.IGNORECASE,
)


def reject_constant(value):
    # Python accepts NaN and +/-Infinity by default, but JSON excludes them.
    raise ValueError(f"invalid JSON constant: {value}")


def parse_format(text):
    """Return 'empty', 'json', 'ndjson' or 'text'."""
    if not text.strip():
        return "empty"
    try:
        json.loads(text, parse_constant=reject_constant)
        return "json"
    except ValueError:
        pass
    try:
        for line in text.splitlines():
            if line.strip():
                json.loads(line, parse_constant=reject_constant)
        return "ndjson"
    except ValueError:
        return "text"


def describe(text):
    tail = ANSI.sub("", text).strip()[-300:]
    return {
        "bytes": len(text.encode("utf-8", "replace")),
        "format": parse_format(text),
        "ansi": bool(ANSI.search(text)),
        "tail": tail,
    }


def run(command, timeout):
    # Files, not pipes: a background child that keeps a pipe open can't stall us.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.monotonic()
        # A new session has no controlling terminal, so /dev/tty can't be opened.
        proc = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            start_new_session=True,
        )
        timed_out = False
        try:
            proc.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            # Also clears up children the command left behind.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            proc.wait()
        seconds = round(time.monotonic() - start, 2)
        out.seek(0)
        err.seek(0)
        stdout = out.read().decode("utf-8", "replace")
        stderr = err.read().decode("utf-8", "replace")
    return (None if timed_out else proc.returncode), stdout, stderr, seconds


def check(args, code, out, err):
    findings = []

    def add(rule, message):
        findings.append({"rule": rule, "message": message})

    if code is None:
        add("hang", f"no exit after {args.timeout:g}s: waiting for input, or just slow")
    elif code < 0:
        add("crash", f"killed by signal {-code}")
    elif args.expect == "ok" and code != 0:
        add("exit-code", f"expected success, got exit code {code}")
    elif args.expect == "fail" and code == 0:
        add("exit-code", "expected a failure, got exit code 0")

    if PROMPT.search(out["tail"]) or PROMPT.search(err["tail"]):
        add("prompt", "output ends in what looks like an interactive prompt")
    if out["ansi"] or err["ansi"]:
        add("ansi", "color or cursor codes in output that is not a terminal")
    if out["bytes"] > args.max_bytes:
        add("large-output", f"stdout is {out['bytes']} bytes, over {args.max_bytes}")

    structured = ("json", "ndjson")
    if args.expect == "fail":
        if code and out["format"] == err["format"] == "empty":
            add("silent-failure", "failed without printing any error")
        elif args.json and out["format"] not in structured and err["format"] not in structured:
            add("json", "the error is not JSON on stdout or stderr")
    elif args.json and out["format"] not in structured:
        add("json", f"stdout is {out['format']}, not JSON or NDJSON")
    return findings


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--expect", choices=["ok", "fail"], default="ok",
                        help="whether the command should succeed (default: ok)")
    parser.add_argument("--json", action="store_true",
                        help="require JSON or NDJSON output")
    parser.add_argument("--timeout", type=float, default=20, metavar="SECONDS",
                        help="kill the command after this long (default: 20)")
    parser.add_argument("--max-bytes", type=int, default=30000, metavar="N",
                        help="largest acceptable stdout (default: 30000)")
    parser.add_argument("command", nargs="+", metavar="-- command",
                        help="the command to probe, after --")
    args = parser.parse_args()

    try:
        code, stdout, stderr, seconds = run(args.command, args.timeout)
    except OSError as error:
        print(f"cannot run {args.command[0]}: {error.strerror}", file=sys.stderr)
        return 2

    out, err = describe(stdout), describe(stderr)
    findings = check(args, code, out, err)
    print(json.dumps({
        "command": args.command,
        "exit_code": code,
        "seconds": seconds,
        "stdout": out,
        "stderr": err,
        "findings": findings,
    }, indent=2, ensure_ascii=False))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
