#!/usr/bin/env python3
"""Refuse to push a batch that would be rejected on arrival.

Two things have already refused this project's push and both are cheap to catch locally:

1. GitHub Push Protection rejects any commit containing a provider-shaped token literal, even a
   synthetic one in a test fixture. It cannot tell a fixture from a credential.
2. The push token has no `workflow` scope, so any commit touching `.github/workflows/` is
   refused outright.

Run this before pushing, with the range you are about to send:

    python3 scripts/check_push_range.py [origin/main..HEAD]

Exit 0 means the range is safe to push; 1 means it would be refused and why.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_artifact_secrets import scan_text  # noqa: E402


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout


def main() -> int:
    rng = sys.argv[1] if len(sys.argv) > 1 else "origin/main..HEAD"
    commits = [c for c in git("rev-list", "--reverse", rng).split() if c]
    if not commits:
        print(f"nothing to push in {rng}")
        return 0

    problems: list[str] = []

    for sha in commits:
        diff = git("show", "--format=", "--unified=0", sha)
        added = [line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]
        for line in added:
            for name, value in scan_text(line):
                # A bare role name is a weak signal: a real Supabase leak is a JWT carrying it,
                # and the jwt pattern catches that. Blocking on the word alone would stop a
                # push that GitHub itself accepts.
                if name == "supabase-service-role" and value == "service_role":
                    continue
                subject = git("log", "-1", "--format=%s", sha).strip()[:60]
                problems.append(f"secret-shaped {name} ({len(value)} chars) in {sha[:7]} {subject}")

    workflows = [p for p in git("diff", "--name-only", rng, "--", ".github/workflows").split() if p]
    for path in workflows:
        problems.append(f"workflow file in range: {path} (the push token has no workflow scope)")

    if problems:
        print(f"REFUSED: {len(problems)} problem(s) in {rng}")
        for problem in problems:
            print(f"  {problem}")
        print("Fix the range before pushing: assemble fixtures from fragments at run time, and "
              "keep workflow files out of the batch until a workflow-scoped token exists.")
        return 1

    print(f"push range clean: {rng} ({len(commits)} commit(s), no secret-shaped literals, no workflows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
