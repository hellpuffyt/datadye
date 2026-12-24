"""Break the program on purpose, one place at a time. The other tests have to notice every fault."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# fault: file, right text, wrong text, name of the test that has to notice it
FAULTS = {
    "Base64 at one alignment only": (
        "scan.py",
        "for skip in range(4):",
        "for skip in range(1):",
        "base64_at_every_position",
    ),
    "hex at one alignment only": ("scan.py", "for skip in (0, 1):", "for skip in (0,):", "copy_is_found"),
    "no URL-safe Base64": ("scan.py", "translate(URL_SAFE, ", "translate(None, ", "text_in_front"),
    "no Base64 across lines": ("scan.py", "[A-Za-z0-9+/_-]{32,}(?:", "[A-Za-z0-9+/_-]{999,}(?:", "copy_is_found"),
    "hash only at the start": ("scan.py", "range(0, max(1, len(text) - 11), step)", "range(1)", "text_in_front"),
    "few nested encodings": ("scan.py", "MAX_DEPTH = 8", "MAX_DEPTH = 1", "copy_is_found"),
    "too deep is not reported": (
        "scan.py",
        "            self.problems.add(TOO_DEEP)\n        else:",
        "            pass\n        else:",
        "inner_data_that",
    ),
    "no compressed data inside": ("scan.py", "yield from self.find_packed(data, depth)", "pass", "copy_is_found"),
    "no UTF-16": ("scan.py", "yield from self.find_wide(data, depth, places)", "pass", "inner_data_is_found"),
    "inner problems are not reported": ("scan.py", "self.problems.add(problem)", "pass", "inner_data_that"),
    "inner closed formats are not reported": (
        "scan.py",
        "closed = CLOSED_START.search(decoded)",
        "closed = None",
        "inner_data_that",
    ),
    "one algorithm missing": ("scan.py", '("md5", "sha1"', '("sha1"', "copy_is_found"),
    "short hash counts as certain": ("scan.py", "size >= 12)", "size >= 8)", "short_hash"),
    "start of a longer hash counts": ("scan.py", "size >= 12 or size == len(text)", "size >= 8", "short_hash"),
    "changed address is dropped": (
        "scan.py",
        "form, not changed or size > SHORTEST)",
        "form, not changed)",
        "user_names",
    ),
    "phone inside a longer number counts": ("scan.py", '")(?![0-9])"', '")"', "other_people"),
    "every escape counts as a copy": ("scan.py", "places[first] < hit.end", "True", "unrelated_escape"),
    "all escapes are kept in memory": (
        "scan.py",
        "MAX_ESCAPES = 16384",
        "MAX_ESCAPES = 1 << 30",
        "little_memory",
    ),
    "only the first gzip member": (
        "scan.py",
        'position + 2] != b"\\x1f\\x8b"',
        'position + 2] != b""',
        "archives_are_opened",
    ),
    "cut-off gzip is not reported": ("scan.py", '"compressed data is cut off"', '""', "cannot_be_read"),
    "each archive has its own budget": ("scan.py", "self.room = max(0, self.room - len(plain))", "pass", "one_budget"),
    "each zip has its own budget": ("files.py", "finder.room -= len(plain)", "pass", "one_budget"),
    "closed formats are not reported": (
        "files.py",
        "unread.append((name, closed[0])",
        "str((name, closed[0])",
        "cannot_be_read",
    ),
    "tar is not reported": ("files.py", 'unread.append((name, "tar', 'str((name, "tar', "cannot_be_read"),
    "large files are cut in silence": ("files.py", "if len(data) > scan.LIMIT:", "if False:", "size_limits"),
    "text around a zip is thrown away": (
        "files.py",
        'return findings, b"\\0".join([*rest, data[position:]])',
        'return findings, data[: data.find(b"PK")]',
        "stands_around",
    ),
    "text after gzip is thrown away": (
        "files.py",
        'plain + b"\\n" + behind if behind else plain',
        "plain",
        "stands_around",
    ),
    "members are searched twice": (
        "files.py",
        "for start, end in sorted(done):",
        "for start, end in []:",
        "reported_again",
    ),
    "formats in the middle are not reported": (
        "files.py",
        'f"holds {kind} data") for kind in sorted(set(closed.values()))',
        "kind) for kind in ()",
        "closed_format",
    ),
    "hex in one line only": ("scan.py", 'rb"[0-9A-Fa-f]{32,}(?:"', 'rb"[0-9A-Fa-f]{999,}(?:"', "broken_across"),
    "names are not searched": (
        "files.py",
        "result.findings.extend(look_at_name(",
        "str(look_at_name(",
        "names_are_searched",
    ),
    "member names are not searched": (
        "files.py",
        "findings += look_at_name(",
        "look_at_name(",
        "names_are_searched",
    ),
    "damaged members stop the run": (
        "files.py",
        "Exception as error:  # damaged",
        "OSError as error:  # damaged",
        "damaged_zip",
    ),
    "any text is a table name": ("files.py", 'rb"(?:VALUES|SELECT|OVERRIDING)"', 'rb""', "text_is_not_printed"),
    "rows of a dump are read as SQL": ("files.py", "if copying and not", "if False and not", "tables_of_a_dump"),
    "person file is searched too": ("files.py", "path.samefile(person_file)", "False", "person_file"),
    "paths are only patterns": ("files.py", "place == pattern or", "", "brackets"),
    "missing person is not a failure": ("cli.py", "result.unread or missing or", "result.unread or", "expected_place"),
    "nowhere is a clean result": ("cli.py", "or missing or not sure else", "or missing else", "nowhere"),
    "possible copies fail the build": (
        "cli.py",
        "in result.findings if finding.sure",
        "in result.findings",
        "possible_copies",
    ),
    "any person is accepted": ("person.py", " or person != invent(seed)", "", "only_invented"),
    "file names are printed raw": ("cli.py", 'c if c.isprintable() else "?"', "c", "control_the_terminal"),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_fault_is_noticed(tmp_path, fault):
    name, old, new, test = FAULTS[fault]
    shutil.copytree(ROOT / "src", tmp_path / "src")
    shutil.copytree(ROOT / "tests", tmp_path / "tests")
    shutil.copytree(ROOT / "examples", tmp_path / "examples")
    file = tmp_path / "src" / "datadye" / name
    source = file.read_text()
    assert source.count(old) == 1
    file.write_text(source.replace(old, new))
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-xq",
            "-k",
            test,
            "-p",
            "no:cacheprovider",
            "tests/test_find.py",
            "tests/test_review.py",
        ],
        cwd=tmp_path,
        env=os.environ | {"PYTHONPATH": str(tmp_path / "src")},
        capture_output=True,
        text=True,
    )
    assert run.returncode == 1 and " failed" in run.stdout, run.stdout + run.stderr
