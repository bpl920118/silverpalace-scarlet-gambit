#!/usr/bin/env python3
"""Unified repository verification script.
Used by both .githooks/pre-commit and .github/workflows/verify.yml.
Checks:
  1. Valid UTF-8 JSON for all .json files in data/, tests/, schemas/.
  2. No banned legacy terms in repo text files (excluding tools/verify.py itself).
  3. checksum.py and policy_v3_3.py pass from both repo root and tools/.
"""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BANNED_TERMS = ["孔雀", "星星", "月亮", "情報員", "散逸"]
SCAN_EXTS = {".json", ".md", ".py"}
SKIP_DIRS = {".git", "__pycache__", ".github"}


def check_json_files() -> list[str]:
    errors = []
    for folder in ("data", "tests", "schemas"):
        base = REPO / folder
        if not base.exists():
            continue
        for p in sorted(base.rglob("*.json")):
            try:
                json.loads(p.read_text(encoding="utf-8"))
            except Exception as e:
                errors.append(f"Invalid JSON {p.relative_to(REPO)}: {e}")
    return errors


def check_legacy_terms() -> list[str]:
    errors = []
    self_path = Path(__file__).resolve()
    for p in sorted(REPO.rglob("*")):
        if not p.is_file():
            continue
        if any(part in SKIP_DIRS for part in p.relative_to(REPO).parts):
            continue
        if p.resolve() == self_path:
            continue
        if p.suffix not in SCAN_EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except Exception:
            continue
        for term in BANNED_TERMS:
            if term in text:
                errors.append(f"Legacy term '{term}' found in {p.relative_to(REPO)}")
    return errors


def check_scripts() -> list[str]:
    errors = []
    runs = [
        ("root -> checksum.py", REPO, [sys.executable, "tools/checksum.py", "--run", "tests/real_game_tests.json"]),
        ("root -> policy_v3_3.py", REPO, [sys.executable, "tools/policy_v3_3.py"]),
        ("tools/ -> checksum.py", REPO / "tools", [sys.executable, "checksum.py", "--run", "../tests/real_game_tests.json"]),
        ("tools/ -> policy_v3_3.py", REPO / "tools", [sys.executable, "policy_v3_3.py"]),
    ]
    for label, cwd, cmd in runs:
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
        if r.returncode != 0:
            errors.append(f"{label} failed (rc={r.returncode}): {r.stderr.strip() or r.stdout.strip()}")
    return errors


def main() -> int:
    errors = []
    errors.extend(check_json_files())
    errors.extend(check_legacy_terms())
    errors.extend(check_scripts())
    if errors:
        print("VERIFY FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("VERIFY OK: JSON valid, no legacy terms, checksum & policy passed (root + tools/).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
