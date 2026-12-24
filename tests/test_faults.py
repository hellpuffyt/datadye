"""Break the program on purpose, one place at a time. The other tests have to notice every fault."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FAULTS = {
    "Base64 at one alignment only": ("scan.py", "for skip in range(4):", "for skip in range(1):"),
    "hex at one alignment only": ("scan.py", "for skip in (0, 1):", "for skip in (0,):"),
    "no URL-safe Base64": ("scan.py", "translate(URL_SAFE, ", "translate(None, "),
    "no Base64 across lines": ("scan.py", "{60,76}", "{99}"),
    "no nested encodings": ("scan.py", "MAX_DEPTH = 4", "MAX_DEPTH = 1"),
    "no compressed data in tokens": ("scan.py", "if unpacked:", "if not unpacked:"),
    "one algorithm missing": ("scan.py", '("md5", "sha1"', '("sha1"'),
    "short hash counts as certain": ("scan.py", "size >= 12)", "size >= 8)"),
    "start of a longer hash counts": ("scan.py", "(size >= 8 and size == len(text))", "size >= 8"),
    "similar address counts": ("scan.py", "not text[size : size + 1].isalnum()", "True"),
    "phone inside a longer number counts": ("scan.py", '")(?![0-9])"', '")"'),
    "every escape counts as a copy": ("scan.py", "places[first] < hit.end", "True"),
    "only the first gzip member": ("scan.py", "data = stream.unused_data", 'data = b"" and stream.unused_data'),
    "cut-off gzip is not reported": ("scan.py", '"compressed data is cut off"', '""'),
    "closed formats are not reported": ("files.py", "unread.append((name, kind))", "pass"),
    "tar is not reported": ("files.py", 'unread.append((name, "tar', 'str((name, "tar'),
    "large files are cut in silence": ("files.py", "if len(data) > LIMIT:", "if False:"),
    "rows of a dump are read as SQL": ("files.py", "if copying and not", "if False and not"),
    "person file is searched too": ("files.py", "path.samefile(person_file)", "False"),
    "missing person is not a failure": ("cli.py", "result.unread or missing or", "result.unread or"),
    "possible copies fail the build": ("cli.py", "in result.findings if finding.sure", "in result.findings"),
    "any person is accepted": ("person.py", " or person != invent(seed)", ""),
    "file names are printed raw": ("cli.py", 'c if c.isprintable() else "?"', "c"),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_fault_is_noticed(tmp_path, fault):
    name, old, new = FAULTS[fault]
    shutil.copytree(ROOT / "src", tmp_path / "src")
    shutil.copytree(ROOT / "tests", tmp_path / "tests")
    shutil.copytree(ROOT / "examples", tmp_path / "examples")
    file = tmp_path / "src" / "datadye" / name
    source = file.read_text()
    assert source.count(old) == 1
    file.write_text(source.replace(old, new))
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-xq", "-p", "no:cacheprovider", "tests/test_find.py"],
        cwd=tmp_path,
        env=os.environ | {"PYTHONPATH": str(tmp_path / "src")},
        capture_output=True,
        text=True,
    )
    assert run.returncode == 1 and " failed" in run.stdout, run.stdout + run.stderr
