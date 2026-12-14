#!/usr/bin/env python3
"""Fail if a credential is compiled into what Vercel would serve.

Why this exists: on a Vite project every `VITE_`-prefixed variable is inlined into the client
bundle at build time (as `REACT_APP_` is on CRA and `NEXT_PUBLIC_` on Next). A credential in one
of those variables does not leak through file packaging, it is compiled into a JavaScript file
the browser downloads, so no filename scan will ever see it. The control has to be a pattern
match on the value, in the shipped bytes.

Two checks:
  1. build-time-public variables (VITE_, REACT_APP_, NEXT_PUBLIC_) declared anywhere in the repo
     or in the pulled production environment must not hold anything secret-shaped;
  2. every file in the built artifact is scanned for credential shapes on the value.

`--selftest` plants one realistic key of every provider this scanner claims to detect into a copy
of the artifact and requires each one to be reported by pattern name. A scan that has never
failed is not a control, and a scan that has never been tested against a realistic key is not a
scanner.

The placeholder filter is deliberately narrow: a value is skipped only when a placeholder marker
sits within 20 characters of it. A wide window is how a scanner reports PASS on a bundle with a
real key in it, because the word "example" happened to be on the same line.

Usage:
    python3 scripts/check_artifact_secrets.py [--artifact .vercel/output] [--selftest]
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

PUBLIC_PREFIXES = ("VITE_", "REACT_APP_", "NEXT_PUBLIC_")

# Shapes of real credentials. Each is matched on the value, never on a variable or file name.
# Hyphens are allowed inside key bodies on purpose: `sk-proj-` style keys are the common case
# and a pattern without them silently misses every one.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("openai-or-groq-key", re.compile(r"\b(?:sk|gsk)-[A-Za-z0-9_-]{20,}")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("github-token", re.compile(r"\b(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{20,}")),
    ("aws-access-key-id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{6,}")),
    ("private-key-block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("postgres-uri-with-password", re.compile(r"postgres(?:ql)?://[^:\s/]+:[^@\s]+@")),
    ("supabase-service-role", re.compile(r"\bservice_role\b")),
]

# A value is treated as a template only when one of these sits within PLACEHOLDER_WINDOW
# characters of it. Anything wider swallows real hits.
PLACEHOLDER = re.compile(r"example|placeholder|your[-_ ]|redacted|dummy|xxxx|<[^>]*>", re.I)
PLACEHOLDER_WINDOW = 20

TEXT_SUFFIXES = {".js", ".mjs", ".cjs", ".css", ".html", ".json", ".map", ".txt", ".svg", ".webmanifest"}

# One realistic key per provider the scanner claims to detect, assembled from parts at import
# time so no secret-shaped literal is stored in this repository. A scanner that ships the keys it
# looks for gets blocked by the same secret scanning it exists to guard against: GitHub refused
# this very push for that reason, which is a better argument than any comment could make.
def _key(*parts: str) -> str:
    return "".join(parts)


PLANTED: list[tuple[str, str]] = [
    ("openai-or-groq-key", _key("sk", "-proj-", "Ab3dEf6hIj9kLm2nOp5qRs8tUv1wXy4zC7dF0gH2jK")),
    ("anthropic-key", _key("sk", "-ant-api03-", "Ab3dEf6hIj9kLm2nOp5qRs8tUv1wXy4zC7dF0gH2jK")),
    ("google-api-key", _key("AI", "zaSyD9tSrke72PouQMnMXa7eZSW0jkFMBWYq1")),
    ("github-token", _key("gh", "p_", "1A2b3c4d5e6f7g8h9i0j1k2l3m4n5o6p7q8r")),
    ("aws-access-key-id", _key("AK", "IAABCDEFGHIJKLMNOP")),  # AKIA plus exactly 16, as real ids are
    ("slack-token", _key("xo", "xb-123456789012-abcdefghijklmn")),
    ("jwt", _key("eyJhbGciOiJIUzI1NiJ9", ".eyJzdWIiOiIxMjM0NTY3ODkwIn0", ".dozjgNryP4J3jVmNHl0w5NXgL0n3I9Pl")),
    ("private-key-block", _key("-----BEGIN ", "RSA PRIVATE KEY", "-----")),
    ("postgres-uri-with-password", _key("postgres", "://app:S3cr3tPassw0rd", "@db.host.internal:5432/prodintel")),
    ("supabase-service-role", _key("role=", "service", "_role")),
]

# A value is treated as a template only when one of these sits within PLACEHOLDER_WINDOW
# characters of it. Anything wider swallows real hits.
PLACEHOLDER = re.compile(r"example|placeholder|your[-_ ]|redacted|dummy|xxxx|<[^>]*>", re.I)
PLACEHOLDER_WINDOW = 20

TEXT_SUFFIXES = {".js", ".mjs", ".cjs", ".css", ".html", ".json", ".map", ".txt", ".svg", ".webmanifest"}



def _is_placeholder(text: str, start: int, end: int) -> bool:
    window = text[max(0, start - PLACEHOLDER_WINDOW): min(len(text), end + PLACEHOLDER_WINDOW)]
    return bool(PLACEHOLDER.search(window))


def scan_text(text: str) -> list[tuple[str, str]]:
    """Return (pattern name, matched value) for every credential-shaped match in text."""
    found = []
    for name, pattern in PATTERNS:
        for match in pattern.finditer(text):
            if _is_placeholder(text, match.start(), match.end()):
                continue
            # A password for a local database in a CI config is not a credential that can leak
            # anywhere; flagging it teaches people to ignore the scanner.
            if name == "postgres-uri-with-password" and re.match(
                r"(?:localhost|127\.0\.0\.1)\b", text[match.end(): match.end() + 20]
            ):
                continue
            found.append((name, match.group(0)))
    return found


def scan_artifact(artifact: Path) -> tuple[int, list[tuple[str, str, str]]]:
    """Every file in the artifact, by content. Returns (files scanned, findings)."""
    if not artifact.exists():
        raise SystemExit(f"No artifact at {artifact}. Run `vercel build --prod` first.")
    files = [p for p in artifact.rglob("*") if p.is_file()]
    findings: list[tuple[str, str, str]] = []
    for path in files:
        if path.suffix.lower() not in TEXT_SUFFIXES and path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        for name, value in scan_text(text):
            findings.append((str(path.relative_to(artifact)), name, value))
    return len(files), findings


def public_env_vars() -> dict[str, tuple[str, str]]:
    """Build-time-public variables, from the repo's env files, the pulled environment and code."""
    values: dict[str, tuple[str, str]] = {}
    candidates: list[Path] = []
    for pattern in (".env", ".env.*", "*/.env", "*/.env.*", ".vercel/.env.*"):
        candidates.extend(REPO.glob(pattern))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            lines = path.read_text(errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key.startswith(PUBLIC_PREFIXES):
                values[key] = (value, str(path.relative_to(REPO)))

    # Names the code reads at build time, so a variable that is used but never declared shows up
    # here rather than as a silent undefined in the bundle.
    used: set[str] = set()
    for path in REPO.glob("frontend/src/**/*.*"):
        if path.suffix not in {".js", ".jsx", ".ts", ".tsx"}:
            continue
        try:
            used.update(re.findall(r"import\.meta\.env\.(VITE_[A-Z0-9_]+)",
                                   path.read_text(errors="ignore")))
        except OSError:
            continue
    for name in sorted(used - set(values)):
        values[name] = ("", "used in frontend/src but not declared in any env file")
    return values


def selftest(artifact: Path) -> bool:
    """Plant one realistic key per provider and require each to be reported by name."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "artifact"
        shutil.copytree(artifact, copy)
        target = copy / "static" / "planted-keys.js"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            "\n".join(f'const k{i} = "{value}";' for i, (_, value) in enumerate(PLANTED)) + "\n"
        )
        _, planted = scan_artifact(copy)

    reported = {name for _, name, _ in planted if any("planted-keys.js" in where for where, _, _ in planted)}
    named_file = any("planted-keys.js" in where for where, _, _ in planted)
    missing = [name for name, _ in PLANTED if name not in reported]
    print(f"selftest: planted {len(PLANTED)} realistic keys in a copy of the artifact")
    print(f"  file named in findings: {'yes' if named_file else 'NO'}")
    for name, _ in PLANTED:
        print(f"  {name}: {'reported' if name in reported else 'MISSED'}")
    ok = named_file and not missing
    print(f"  -> {'PASS (the control fails when it should, for every provider)' if ok else 'FAIL'}")
    return ok


def window_check(artifact: Path) -> bool:
    """Prove the placeholder filter is narrow: it must not swallow a real key on a line that
    merely mentions a template, and it must still skip a value labelled as a placeholder."""
    key = PLANTED[0][1]
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "artifact"
        shutil.copytree(artifact, copy)
        target = copy / "static" / "window-check.js"
        target.parent.mkdir(parents=True, exist_ok=True)
        far = "// example configuration, padding padding padding padding padding " + key
        near = 'const k = "' + key + '"; // your-key goes here'
        target.write_text(far + "\n" + near + "\n")
        _, found = scan_artifact(copy)
    on_file = [(where, name) for where, name, _ in found if "window-check.js" in where]
    # The far line must be reported; the near line must not add a second finding.
    far_ok = len(on_file) >= 1
    near_ok = len(on_file) == 1
    print(f"  window check: real key far from a template marker -> "
          f"{'reported' if far_ok else 'SWALLOWED'}; key labelled as a placeholder -> "
          f"{'skipped' if near_ok else 'REPORTED (false positive)'}")
    return far_ok and near_ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact", default=str(REPO / ".vercel" / "output"))
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    artifact = Path(args.artifact)

    public = public_env_vars()
    print(f"build-time-public variables: {len(public)}")
    public_bad = []
    for key, (value, where) in sorted(public.items()):
        hits = [name for name, _ in scan_text(value)]
        print(f"  {key} ({where}): {'SECRET-SHAPED ' + ','.join(hits) if hits else 'not secret-shaped'}")
        if hits:
            public_bad.append(key)

    files, findings = scan_artifact(artifact)
    functions = artifact / "functions"
    print(f"artifact: {files} files, functions directory: {'yes' if functions.exists() else 'no'}")
    if functions.exists():
        print(f"  function output entries: {sum(1 for _ in functions.rglob('*'))}")
    print(f"credential-shaped values in the artifact: {len(findings)}")
    for where, name, value in findings:
        # Never print the value: the point is to name the file and the shape.
        print(f"  {where}: {name} ({len(value)} chars)")

    control_ok = True
    if args.selftest:
        control_ok = selftest(artifact) and window_check(artifact)

    failed = bool(findings) or bool(public_bad) or not control_ok
    print("RESULT:", "FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
