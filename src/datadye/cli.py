"""The command line."""

import argparse
import json
import os
import sys
from fnmatch import fnmatchcase
from pathlib import Path

from datadye import __version__
from datadye.files import Finding, search
from datadye.person import invent, load
from datadye.scan import Finder


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="datadye",
        description="Follow one invented person through logs, database dumps, exports and mail.",
    )
    parser.add_argument("--version", action="version", version=f"datadye {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    commands.add_parser("new", help="print a new invented person as JSON")
    find = commands.add_parser("find", help="find every copy of that person in files")
    find.add_argument("person", type=Path, help="the file made with 'datadye new'")
    find.add_argument("paths", type=Path, nargs="+", metavar="path", help="files and directories to search")
    find.add_argument(
        "--expect",
        action="append",
        default=[],
        metavar="PLACE",
        help="where this person belongs, for example 'dump.sql:users' or 'mail/*'; it is a problem if the person "
        "is not there. Can be repeated.",
    )
    find.add_argument(
        "--skip", action="append", default=[], metavar="PATH", help="do not search these files; repeatable"
    )
    find.add_argument("--json", action="store_true", help="print one JSON object")
    options = parser.parse_args(arguments)

    if options.command == "new":
        print(json.dumps(invent(), indent=2))
        return 0
    try:
        person = load(options.person)
    except ValueError as error:
        print(f"datadye: {error}", file=sys.stderr)
        return 2

    result = search(options.paths, Finder(person), options.skip, options.person)
    sure = [finding for finding in result.findings if finding.sure]
    wrong = [f for f in sure if not any(fnmatchcase(f.place, pattern) for pattern in options.expect)]
    expected = [f for f in sure if f not in wrong]
    possible = [f for f in result.findings if not f.sure]
    missing = [pattern for pattern in options.expect if not any(fnmatchcase(f.place, pattern) for f in sure)]
    incomplete = bool(result.unread or missing or not result.searched)
    code = 1 if wrong else 2 if incomplete else 0

    if options.json:
        report = {
            "exit_code": code,
            "files_searched": result.searched,
            "unexpected": [f._asdict() for f in wrong],
            "expected": [f._asdict() for f in expected],
            "possible": [f._asdict() for f in possible],
            "expected_but_missing": missing,
            "not_searched": [{"place": place, "reason": reason} for place, reason in result.unread],
        }
        print(json.dumps(report, indent=2))
        return code

    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    section("Not expected here", "31;1", rows(wrong), color)
    section("Too short to be sure", "33;1", rows(possible), color)
    section("Expected, but the person is not there", "33;1", [[pattern] for pattern in missing], color)
    section("Not searched", "33;1", [list(item) for item in result.unread], color)
    section("Expected", "32", rows(expected), color)
    places = len({finding.place for finding in wrong})
    files = f"{result.searched} file{'' if result.searched == 1 else 's'} searched"
    if wrong:
        verdict = f"{person['name']} is in {places} place{'' if places == 1 else 's'} where nobody expected it"
    elif incomplete:
        verdict = "no unexpected copy found, but the search is incomplete"
    elif possible and not expected:
        verdict = "only copies that are too short to be sure"
    elif not expected:
        verdict = "this person is nowhere. Did the tests use it? --expect can check that"
    else:
        verdict = "no unexpected copy found"
    print(f"{files}: {verdict}.")
    return code


def rows(findings: list[Finding]) -> list[list[str]]:
    return [
        [
            f.place + (f" line {f.line}" if f.line else ""),
            f.field,
            f.form + (f" ({f.times} times)" if f.times > 1 else ""),
        ]
        for f in findings
    ]


def section(title: str, style: str, table: list[list[str]], color: bool) -> None:
    if not table:
        return
    print(f"\x1b[{style}m{title}\x1b[0m" if color else title)
    # A file name must not be able to control the terminal.
    clean = [["".join(c if c.isprintable() else "?" for c in cell) for cell in row] for row in table]
    widths = [max(map(len, column)) for column in zip(*clean, strict=True)]
    for row in clean:
        print("  " + "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip())
    print()
