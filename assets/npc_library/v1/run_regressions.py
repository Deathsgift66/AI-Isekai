"""Reproducible NPC + full-runtime regression entry point.

Run from any directory in a real repository checkout:
    python assets/npc_library/v1/run_regressions.py
    python assets/npc_library/v1/run_regressions.py --full

Dependencies match .github/workflows/tests.yml. No package installation, model
calls, NPC authoring, image generation or repository changes are performed.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]


def run(argv):
    start = time.monotonic()
    print("\n>>>", " ".join(argv), flush=True)
    result = subprocess.run(argv, cwd=REPO, check=False)
    return {"command": argv, "exit_code": result.returncode,
            "elapsed_seconds": round(time.monotonic() - start, 3)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="also execute the full repository pytest suite")
    args = parser.parse_args(argv)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                          capture_output=True, text=True, check=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO,
                           capture_output=True, text=True, check=True).stdout.strip()
    commands = [
        [sys.executable, str(ROOT / "npc_library.py"), "contract-status"],
        [sys.executable, str(ROOT / "npc_library.py"), "world-capabilities"],
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT), "-p", "test_production_*.py", "-v"],
        [sys.executable, str(ROOT / "master_quality_audit.py"), "--self-test"],
        [sys.executable, str(ROOT / "master_quality_audit.py")],
        [sys.executable, str(ROOT / "npc_library.py"), "validate"],
        [sys.executable, str(ROOT / "npc_library.py"), "romance-audit"],
        [sys.executable, "-m", "pytest", "-q", "runtime/tests/test_npc_library.py"],
    ]
    if args.full:
        commands.append([sys.executable, "-m", "pytest", "-q"])
    results = [run(command) for command in commands]
    final_head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                                capture_output=True, text=True, check=True).stdout.strip()
    final_dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO,
                                 capture_output=True, text=True, check=True).stdout.strip()
    print("\nREGRESSION REPORT")
    print(json.dumps({"head": head, "tracked_worktree_dirty_at_start": bool(dirty),
                      "python": sys.version, "full_suite_requested": args.full,
                      "results": results,
                      "all_commands_passed": all(r["exit_code"] == 0 for r in results),
                      "final_head": final_head, "tracked_worktree_dirty_at_end": bool(final_dirty),
                      "clean_revision_verified": args.full and not dirty and not final_dirty and head == final_head and all(r["exit_code"] == 0 for r in results)}, indent=2))
    return int(any(r["exit_code"] != 0 for r in results) or (args.full and (dirty or final_dirty or head != final_head)))


if __name__ == "__main__":
    sys.exit(main())
