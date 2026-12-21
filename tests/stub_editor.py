"""A fake $EDITOR for tests. Each invocation n records the buffer it was given as
seen-n.txt, then (if edit-n.txt exists) replaces the buffer with it, and exits with the
code in exit-n if present."""

import os
import shutil
import sys
from pathlib import Path

d = Path(os.environ['TASTE_STUB_DIR'])
n = len(list(d.glob('seen-*.txt'))) + 1
target = Path(sys.argv[1])
shutil.copy(target, d / f'seen-{n}.txt')
if (d / f'edit-{n}.txt').exists():
  shutil.copy(d / f'edit-{n}.txt', target)
code = d / f'exit-{n}'
sys.exit(int(code.read_text()) if code.exists() else 0)
