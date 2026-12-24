"""Fail if the git tree holds something that looks like a secret or a private file. Folio may become a public repo.

    git ls-files ──▶ for each tracked file:
                       name is .env / *.db / private_docs/ ...   → problem
                       text matches a key pattern (sk-..., Bearer ..., long hex) → problem
                   ──▶ print file:line and the KIND of match (never the value), exit 1 if any

Run:  cd backend && uv run python scripts/check_secrets.py      (CI runs it on every push)
A false alarm? Add the file's path to ALLOW with a comment saying why.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PATTERNS = {
    "API key (sk-...)": re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    "Bearer token": re.compile(r"Bearer\s+[A-Za-z0-9_\-\.=]{20,}"),
    "long hex key": re.compile(r"\b[0-9a-fA-F]{40,}\b"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    "Twilio SID": re.compile(r"\bAC[0-9a-f]{32}\b"),
    "JWT": re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "filled-in secret setting": re.compile(
        # NAME = value, where value is a literal (not code such as re.compile(...)).
        r"^[ \t]*[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|AUTH_TOKEN)[ \t]*=[ \t]*['\"]?"
        r"([A-Za-z0-9_\-./+=:]{8,})(?![\w(])",
        re.M,
    ),
}
BAD_NAMES = re.compile(r"(^|/)(\.env(\..+)?|.*\.db|.*\.sqlite3?|.*\.pem|.*\.key)$|(^|/)private_docs/")
ALLOWED_NAMES = {".env.example"}
# Obvious non-secrets (test values, placeholders, the synthetic dataset password).
PLACEHOLDER = re.compile(r"test|fake|example|placeholder|changeme|change-me|dummy|synthetic|your[-_]|xxx", re.I)
ALLOW: set[str] = {
    "backend/uv.lock",  # package hashes are long hex by design
    "frontend/package-lock.json",  # same: integrity hashes
}
MAX_BYTES = 2_000_000  # big binaries are skipped for the text scan (their names are still checked)


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
    return [p for p in out.stdout.decode().split("\0") if p]


def scan() -> list[str]:
    problems = []
    for rel in tracked_files():
        if BAD_NAMES.search(rel) and Path(rel).name not in ALLOWED_NAMES:
            problems.append(f"{rel}: this kind of file must not be committed")
        if rel in ALLOW:
            continue
        path = ROOT / rel
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            continue
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue  # binary file
        for kind, pattern in PATTERNS.items():
            for m in pattern.finditer(text):
                if PLACEHOLDER.search(m.group(m.lastindex or 0)):
                    continue
                line = text.count("\n", 0, m.start()) + 1
                problems.append(f"{rel}:{line}: looks like a {kind}")  # the value itself is never printed
    return problems


def main() -> int:
    problems = scan()
    for p in problems:
        print(p)
    print(f"check_secrets: {len(problems)} problem(s) in {len(tracked_files())} tracked files")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
