# Semgrep rule tests: run `semgrep --test tools/semgrep/`. Not part of the package.
from pathlib import Path

path = Path("x")
# ruleid: library-must-not-write-files
path.write_bytes(b"")
# ruleid: library-must-not-write-files
open(path, "wb")
# ruleid: library-must-not-write-files
open(path, mode="a")
# ok: library-must-not-write-files
path.read_bytes()
# ok: library-must-not-write-files
open(path, "rb")
