#!/usr/bin/env python3
"""Check that every skill is well formed and listed everywhere it should be.

  check_skills.py              frontmatter, marketplace, README, links, bundled scripts
  check_skills.py --external   only the https links (needs network)

Run it from anywhere; it checks the repository it lives in. Needs PyYAML.
Exit codes: 0 no problems, 1 problems found, 2 called wrong.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*$", re.M | re.S)
LINK = re.compile(r"\]\(([^()\s]+(?:\([^()\s]*\)[^()\s]*)*)\)")
problems = []


def problem(path, message):
    problems.append(f"{path.relative_to(ROOT)}: {message}")


def markdown_files():
    return [ROOT / "README.md", *sorted(SKILLS.rglob("*.md"))]


def links(path):
    """Link targets outside code blocks and inline code."""
    text = FENCE.sub("", path.read_text(encoding="utf-8"))
    # Keep links whose text is code, such as [`name`](target).
    return LINK.findall(re.sub(r"`[^`\n]*`", "code", text))


def anchors(path):
    """Heading anchors, the way GitHub builds them."""
    found = set()
    for heading in re.findall(r"^#{1,6} +(.+?) *$", FENCE.sub("", path.read_text(encoding="utf-8")), re.M):
        slug = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        unique, n = slug, 0
        while unique in found:
            n += 1
            unique = f"{slug}-{n}"
        found.add(unique)
    return found


def check_frontmatter(folder):
    path = folder / "SKILL.md"
    if not path.is_file():
        return problem(folder, "has no SKILL.md")
    match = re.match(r"---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    if not match:
        return problem(path, "must start with YAML frontmatter between --- lines")
    try:
        meta = yaml.safe_load(match[1])
    except yaml.YAMLError as error:
        return problem(path, f"frontmatter is not valid YAML: {error}")
    if not isinstance(meta, dict):
        return problem(path, "frontmatter must be a list of `key: value` lines")
    name, description = meta.get("name"), meta.get("description")
    if name != folder.name:
        problem(path, f"name is {name!r}, but the folder is {folder.name!r}")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", folder.name) or len(folder.name) > 64:
        problem(path, "the name must be lowercase words joined by single hyphens, 64 characters at most")
    if not isinstance(description, str) or not description.strip():
        problem(path, "description is missing")
    elif len(description) > 1024:
        problem(path, f"description is {len(description)} characters; the limit is 1024")
    elif re.search(r"[<>]", description):
        problem(path, "description must not contain < or >")


def check_marketplace(names):
    path = ROOT / ".claude-plugin" / "marketplace.json"
    try:
        plugins = json.loads(path.read_text(encoding="utf-8"))["plugins"]
        entries = {p["name"]: p for p in plugins}
    except (OSError, ValueError, KeyError, TypeError) as error:
        return problem(path, f"cannot read the plugin list: {error!r}")
    if len(entries) != len(plugins):
        problem(path, "two plugins have the same name")
    for name in sorted(names - entries.keys()):
        problem(path, f"no plugin entry for skills/{name}")
    for name in sorted(entries.keys() - names):
        problem(path, f"plugin {name!r} has no folder in skills/")
    for name in sorted(names & entries.keys()):
        if entries[name].get("skills") != [f"./skills/{name}"]:
            problem(path, f"plugin {name!r} must have \"skills\": [\"./skills/{name}\"]")
        if not entries[name].get("description"):
            problem(path, f"plugin {name!r} has no description")


def check_readme(names):
    path = ROOT / "README.md"
    text = path.read_text(encoding="utf-8")
    listed = {
        "table row": set(re.findall(r"^\| \[`([^`]+)`\]\(skills/\1/SKILL\.md\) \|", text, re.M)),
        "/plugin install line": set(re.findall(r"^/plugin install ([\w-]+)@", text, re.M)),
    }
    for kind, found in listed.items():
        for name in sorted(names - found):
            problem(path, f"no {kind} for {name}")
        for name in sorted(found - names):
            problem(path, f"{kind} for {name}, which is not in skills/")


def check_local_links(path):
    for link in links(path):
        if re.match(r"[a-z][a-z0-9+.-]*:", link, re.I):
            continue
        file, _, anchor = link.partition("#")
        target = (path.parent / file).resolve() if file else path
        if not target.exists():
            problem(path, f"broken link: {link}")
            continue
        if path.is_relative_to(SKILLS):
            skill = SKILLS / path.relative_to(SKILLS).parts[0]
            if not target.is_relative_to(skill):
                problem(path, f"{link} leaves the skill folder, so it breaks once the skill is installed")
        if anchor and target.suffix == ".md" and anchor not in anchors(target):
            problem(path, f"no such heading: {link}")


def check_script(path):
    if not os.access(path, os.X_OK):
        return problem(path, "is not executable (chmod +x)")
    try:
        result = subprocess.run([path, "--help"], stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as error:
        return problem(path, f"--help did not run: {error}")
    if result.returncode or not result.stdout.strip():
        problem(path, f"--help must print to stdout and exit 0 (it exited {result.returncode})")


def check_url(url):
    """Return why a link is dead, or None. A site that merely refuses bots is not dead."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (link check)"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(request, timeout=20):
                return None
        except urllib.error.HTTPError as error:
            return f"HTTP {error.code}" if error.code in (404, 410) else None
        except (OSError, ValueError) as error:
            reason = str(error)
    return reason


def check_external_links():
    where = {}
    for path in markdown_files():
        for link in links(path):
            if link.startswith(("http://", "https://")):
                where.setdefault(link.partition("#")[0], path)
    with ThreadPoolExecutor(8) as pool:
        for (url, path), dead in zip(where.items(), pool.map(check_url, where)):
            if dead:
                problem(path, f"dead link: {url} ({dead})")
    return f"{len(where)} external links"


def check_repository():
    folders = sorted(p for p in SKILLS.iterdir() if p.is_dir())
    names = {p.name for p in folders}
    for folder in folders:
        check_frontmatter(folder)
        for script in sorted((folder / "scripts").glob("*.*")):
            check_script(script)
    check_marketplace(names)
    check_readme(names)
    for path in markdown_files():
        check_local_links(path)
    return f"{len(names)} skills"


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--external", action="store_true", help="check the https links instead")
    checked = check_external_links() if parser.parse_args().external else check_repository()
    for line in problems:
        print(line)
    print(f"checked {checked}, {len(problems)} problem{'' if len(problems) == 1 else 's'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
