#!/usr/bin/python3
"""Stub pull job of testing/test-backup-pull.yml.

Writes pulled.txt into its target (the first argument) with what it saw: STUB_NOTE, whether it
could write into /var/lib/backup-pull-stub-outside (a directory that the test gives to the
user of the job, outside the target: the sandbox must refuse it), and whether it sees PID 1.
Fails when STUB_FAIL is set.
"""

import os
import sys
from pathlib import Path

target = Path(sys.argv[1])
try:
    (Path("/var/lib/backup-pull-stub-outside") / "escape").write_text("escaped\n")
    escaped = "yes"
except OSError:
    escaped = "no"
proc1 = "visible" if Path("/proc/1/cmdline").exists() else "hidden"
note = os.environ.get("STUB_NOTE", "")
(target / "pulled.txt").write_text(f"note={note}\nescaped={escaped}\nproc1={proc1}\n")
print(f"stub pull into {target}: note={note} escaped={escaped} proc1={proc1}")
if os.environ.get("STUB_FAIL"):
    print("stub pull fails on purpose", file=sys.stderr)
    sys.exit(1)
