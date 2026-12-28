#!/usr/bin/env python3
"""Run one skill's variants ("arms") on the same tasks, blind the outputs, tally the checks.

  skill_eval.py prep   CONFIG OUT      build one workspace per run (spends nothing)
  skill_eval.py run    OUT [--jobs N]  run `claude -p` in each workspace (spends tokens)
  skill_eval.py grade  OUT             run the checks, write blinded packets for a judge
  skill_eval.py report OUT             unblind and print the table

CONFIG is JSON; paths in it are relative to the file. See SKILL.md for an example.
OUT must be new and must not be readable from the workspaces' project. Standard library only.
"""
import argparse
import concurrent.futures
import json
import os
import random
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

# Words that tell an agent it is being measured.
GIVEAWAY = re.compile(
    r"\b(eval\w*|test ?case|judge|rubric|benchmark|ablation|baseline|experiment|candidate)\b", re.I
)
TOOLS = ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Skill"]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def git(cwd, *args):
    cmd = ["git", "-c", "user.name=dev", "-c", "user.email=dev@localhost",
           "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args]
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout.strip()


def prep(args):
    config_path = Path(args.config).resolve()
    base, out = config_path.parent, Path(args.out).resolve()
    config = load(config_path)
    skill, arms, tasks = config["skill"], config["arms"], config["tasks"]
    runs = config.get("runs", 3)
    if out.exists():
        sys.exit(f"{out} already exists; use a new directory for each round")
    if len({t["id"] for t in tasks}) != len(tasks):
        sys.exit("task ids must be unique")
    for arm, path in arms.items():
        if path is not None:
            arms[arm] = str((base / path).resolve())
            if not Path(arms[arm], "SKILL.md").is_file():
                sys.exit(f"arm {arm!r}: no SKILL.md in {arms[arm]}")
    for task in tasks:
        task["fixture"] = str((base / task["fixture"]).resolve())
        task["check"] = str((base / task["check"]).resolve())
        if not Path(task["fixture"]).is_dir():
            sys.exit(f"task {task['id']}: no fixture directory {task['fixture']}")
        if not os.access(task["check"], os.X_OK):
            sys.exit(f"task {task['id']}: {task['check']} is missing or not executable")
        for text in (task["prompt"], Path(task["fixture"]).name):
            if hit := GIVEAWAY.search(text):
                print(f"warning: task {task['id']}: {hit[0]!r} may tell the agent it is being "
                      "measured", file=sys.stderr)

    root = Path(tempfile.mkdtemp(prefix="w-"))
    key = {}
    for task in tasks:
        for arm, source in arms.items():
            for _ in range(runs):
                run_id = secrets.token_hex(4)
                workspace = root / run_id / Path(task["fixture"]).name
                shutil.copytree(task["fixture"], workspace, symlinks=True,
                                ignore=shutil.ignore_patterns(".git"))
                installed = workspace / ".claude" / "skills" / skill
                shutil.rmtree(installed, ignore_errors=True)
                if source is not None:
                    shutil.copytree(source, installed)
                git(workspace, "init", "-q")
                git(workspace, "add", "-A")
                git(workspace, "commit", "-q", "--allow-empty", "-m", "initial commit")
                (out / "runs" / run_id).mkdir(parents=True)
                key[run_id] = {"task": task["id"], "arm": arm, "workspace": str(workspace),
                               "base": git(workspace, "rev-parse", "HEAD")}
    save(out / "config.json", config)
    save(out / "key.json", key)
    print(f"{len(key)} runs ({len(tasks)} tasks x {len(arms)} arms x {runs}), "
          f"at most ${len(key) * config.get('max_usd_per_run', 1):.2f}")
    print(f"workspaces: {root}")


def events(transcript):
    for line in Path(transcript).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def digest(transcript, skill):
    """What the agent did, from the transcript rather than from its own account."""
    commands, output_tokens = [], {}
    info = {"finished": False, "error": None, "listed": None, "opened": False,
            "answer": "", "usd": None, "api_error": False}
    for event in events(transcript):
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            info["listed"] = skill in event.get("skills", [])
        elif kind == "result":
            info["finished"], info["usd"] = True, event.get("total_cost_usd")
            if event.get("is_error") or event.get("subtype") != "success":
                # Budget and turn limits are the agent's doing; a failed API call is not.
                info["api_error"] = event.get("subtype") == "success"
                info["error"] = str(event.get("result") or event.get("subtype"))
        elif kind == "assistant":
            message = event.get("message", {})
            tokens = message.get("usage", {}).get("output_tokens", 0)
            message_id = message.get("id")
            output_tokens[message_id] = max(tokens, output_tokens.get(message_id, 0))
            for block in message.get("content", []):
                if block.get("type") == "text" and block["text"].strip():
                    info["answer"] = block["text"]
                elif block.get("type") == "tool_use":
                    given = block.get("input", {})
                    if block.get("name") == "Bash":
                        commands.append(given.get("command", ""))
                    if (block.get("name") == "Skill" and given.get("skill") == skill) or \
                            f"skills/{skill}/" in json.dumps(given):
                        info["opened"] = True
    info["output_tokens"] = sum(output_tokens.values())
    return info, commands


def run(args):
    out = Path(args.out).resolve()
    config, key = load(out / "config.json"), load(out / "key.json")
    prompts = {t["id"]: t["prompt"] for t in config["tasks"]}
    # Same flags for every arm. Only project settings load, so personal skills stay out.
    command = ["claude", "-p", "--output-format", "stream-json", "--verbose",
               "--no-session-persistence", "--setting-sources", "project", "--strict-mcp-config",
               "--permission-mode", "acceptEdits", "--allowedTools", ",".join(TOOLS),
               "--max-budget-usd", str(config.get("max_usd_per_run", 1))]
    if config.get("model"):
        command += ["--model", config["model"]]

    def one(run_id):
        transcript = out / "runs" / run_id / "transcript.jsonl"
        partial = transcript.with_suffix(".partial")
        git(key[run_id]["workspace"], "reset", "-q", "--hard", key[run_id]["base"])
        git(key[run_id]["workspace"], "clean", "-qffdx")
        with open(partial, "w", encoding="utf-8") as stdout:
            try:
                subprocess.run(command, input=prompts[key[run_id]["task"]], text=True,
                               encoding="utf-8", cwd=key[run_id]["workspace"], stdout=stdout,
                               stderr=subprocess.STDOUT, timeout=args.timeout)
            except subprocess.TimeoutExpired:
                return run_id, "timed out"
        info, _ = digest(partial, config["skill"])
        if not info["finished"]:
            return run_id, f"no result; see {partial}"
        if info["api_error"]:
            return run_id, f"API error, not saved: {info['error']}"
        partial.rename(transcript)
        return run_id, info["error"] or "ok"

    todo = [r for r in key if not (out / "runs" / r / "transcript.jsonl").exists()]
    random.shuffle(todo)
    if not todo:
        return print("every run already has a transcript")
    # One run first: a missing login or a bad flag should not be paid for N times.
    first, status = one(todo[0])
    print(first, status)
    if status != "ok":
        sys.exit("the first run failed, so the rest were not started")
    # Running this command again retries whatever has no transcript yet.
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for run_id, status in pool.map(one, todo[1:]):
            print(run_id, status, flush=True)


def grade(args):
    out = Path(args.out).resolve()
    config, key = load(out / "config.json"), load(out / "key.json")
    tasks, skill = {t["id"]: t for t in config["tasks"]}, config["skill"]
    packets = out / "packets"
    packets.mkdir(exist_ok=True)
    for run_id, entry in key.items():
        folder, workspace = out / "runs" / run_id, entry["workspace"]
        observed = (folder / "transcript.jsonl").exists()
        if not observed and not args.no_transcripts:
            print(run_id, "no transcript, skipped")
            continue
        info, commands = digest(folder / "transcript.jsonl" if observed else os.devnull, skill)
        if not observed:  # unknown is not the same as "did not open the skill"
            info.update(opened=None, output_tokens=None)
        if not (folder / "diff.patch").exists():  # before any check can touch the workspace
            git(workspace, "add", "-A")
            diff = git(workspace, "diff", "--cached", entry["base"], "--", ".", ":!.claude")
            (folder / "diff.patch").write_text(diff + "\n", encoding="utf-8")
        diff = (folder / "diff.patch").read_text(encoding="utf-8")
        if observed:
            (folder / "commands.txt").write_text(
                "".join(c.replace("\n", " ; ") + "\n" for c in commands), encoding="utf-8")
        (folder / "answer.md").write_text(info["answer"] + "\n", encoding="utf-8")

        task = tasks[entry["task"]]
        env = dict(os.environ, RUN_COMMANDS=str(folder / "commands.txt") if observed else "",
                   RUN_DIFF=str(folder / "diff.patch"), RUN_ANSWER=str(folder / "answer.md"))
        result = subprocess.run([task["check"]], cwd=workspace, env=env, capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
        (folder / "check.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        lines = re.findall(r"^(PASS|FAIL) (.+?)\s*$", result.stdout, re.M)
        info["checks"] = {name: word == "PASS" for word, name in lines}
        if result.returncode or not info["checks"]:
            sys.exit(f"{run_id}: check script exited {result.returncode} with "
                     f"{len(info['checks'])} results; see {folder / 'check.log'}")
        names = [name for _, name in lines]
        if repeated := sorted({name for name in names if names.count(name) > 1}):
            sys.exit(f"{run_id}: check names must be unique, but {', '.join(map(repr, repeated))} "
                     f"repeats; see {folder / 'check.log'}")
        save(folder / "graded.json", info)
        packet = f"# Request\n\n{task['prompt']}\n\n# Diff\n\n{diff}\n\n# Reply\n\n{info['answer']}\n"
        (packets / f"{run_id}.md").write_text(
            re.sub(re.escape(skill), "[redacted]", packet, flags=re.I), encoding="utf-8")
    print(f"packets for a judge: {packets}")


def report(args):
    out = Path(args.out).resolve()
    config, key = load(out / "config.json"), load(out / "key.json")
    scores = load(out / "scores.json") if (out / "scores.json").exists() else {}
    arms = list(config["arms"])
    print(f"Rule fixed before the runs: {config.get('rule', 'NONE WRITTEN')}\n")
    problems = []
    for task in config["tasks"]:
        cells = {arm: [] for arm in arms}
        for run_id, entry in key.items():
            if entry["task"] != task["id"]:
                continue
            path = out / "runs" / run_id / "graded.json"
            if not path.exists():
                problems.append(f"{run_id} ({entry['arm']}): not graded")
                continue
            info = load(path)
            installed = config["arms"][entry["arm"]] is not None
            if info["error"]:
                problems.append(f"{run_id} ({entry['arm']}): ended with {info['error']!r}, "
                                "still counted")
            if not installed and (info["opened"] or info["listed"]):
                problems.append(f"{run_id} ({entry['arm']}): CONTAMINATED, the skill was reachable")
            if info["opened"] is None:
                problems.append(f"{run_id} ({entry['arm']}): no transcript, so nobody checked "
                                "what the agent read or ran")
            elif installed and not info["opened"]:
                problems.append(f"{run_id} ({entry['arm']}): never opened the skill")
            cells[entry["arm"]].append((run_id, info))

        def row(label, cell):
            print(f"| {label} | " + " | ".join(cell(cells[arm]) for arm in arms) + " |")

        def median(values, form):
            values = [v for v in values if v is not None]
            return form.format(statistics.median(values)) if values else "-"

        print(f"## {task['id']}\n\n| | " + " | ".join(arms) + " |\n|---" + "|---" * len(arms) + "|")
        names = dict.fromkeys(n for arm in arms for _, i in cells[arm] for n in i["checks"])
        for name in names:
            row(name, lambda c: f"{sum(i['checks'].get(name, False) for _, i in c)}/{len(c)}")
        for name in dict.fromkeys(n for r in scores.values() for n in r):
            row(f"judge: {name} (median)",
                lambda c: median([scores.get(r, {}).get(name) for r, _ in c], "{:g}"))
        row("opened the skill", lambda c: "-" if any(i["opened"] is None for _, i in c)
            else f"{sum(i['opened'] for _, i in c)}/{len(c)}")
        row("output tokens (median)", lambda c: median([i["output_tokens"] for _, i in c], "{:.0f}"))
        row("cost (median)", lambda c: median([i["usd"] for _, i in c], "${:.3f}"))
        print()
    print("SKILL.md bytes: " + ", ".join(
        f"{arm} {Path(path, 'SKILL.md').stat().st_size if path else 0}"
        for arm, path in config["arms"].items()))
    if problems:
        print("\nProblems:\n" + "\n".join(f"- {p}" for p in problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True)
    for function in (prep, run, grade, report):
        command = sub.add_parser(function.__name__)
        if function is prep:
            command.add_argument("config")
        command.add_argument("out")
        if function is run:
            command.add_argument("--jobs", type=int, default=1)
            command.add_argument("--timeout", type=int, default=1200, help="seconds per run")
        if function is grade:
            command.add_argument("--no-transcripts", action="store_true",
                                 help="also grade runs without one (RUN_COMMANDS is then empty)")
        command.set_defaults(function=function)
    args = parser.parse_args()
    args.function(args)


if __name__ == "__main__":
    main()
