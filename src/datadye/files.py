"""Open the files, name the place of each hit, and say what could not be read."""

import io
import os
import re
import stat
import struct
import zipfile
from bisect import bisect_right
from collections.abc import Iterator
from fnmatch import fnmatchcase
from pathlib import Path
from typing import NamedTuple

from datadye import scan
from datadye.scan import CLOSED, CLOSED_START, Finder, wrap

NAME = rb"""(?P<%b>["`\[]?[A-Za-z_][\w$]{0,62}["`\]]?(?:\.["`\[]?[A-Za-z_][\w$]{0,62}["`\]]?){0,2})"""
COLUMNS = rb"\s*(?:\([^()\n]*\)\s*)?"
STATEMENT = re.compile(
    rb"^(?:COPY[ ]+" + NAME % b"copied" + COLUMNS + rb"FROM[ ]+stdin"
    rb"|(?:INSERT(?:[ ]+IGNORE)?[ ]+INTO|REPLACE[ ]+INTO)[ ]+"
    + NAME % b"inserted"
    + COLUMNS
    + rb"(?:VALUES|SELECT|OVERRIDING)"
    rb"|(?P<end>\\\.)|(?:COPY|INSERT|REPLACE|CREATE|ALTER|DROP|SET|SELECT|UPDATE|DELETE|--))",
    re.MULTILINE,
)
ASCII = re.compile(rb"[ -~]{8}")
MAX_NESTING = 5


class Finding(NamedTuple):
    place: str  # file, file!member of an archive, or dump.sql:table
    line: int | None  # None in binary data
    field: str
    form: str
    sure: bool
    times: int


class Result(NamedTuple):
    searched: int
    findings: list[Finding]
    unread: list[tuple[str, str]]
    skipped: list[str]


def matches(place: str, patterns: list[str]) -> bool:
    return any(place == pattern or fnmatchcase(place, pattern) for pattern in patterns)


def search(paths: list[Path], finder: Finder, skip: list[str], person_file: Path) -> Result:
    """Search files and directories, and their names. List what could not be read or was skipped."""
    result = Result(0, [], [], [])
    searched = 0
    for path, problem in walk(paths, result.unread):
        name = path.as_posix()
        if matches(name, skip):
            result.skipped.append(name)
            continue
        finder.start_file()
        try:
            if not problem and person_file.exists() and path.samefile(person_file):
                continue
            result.findings.extend(look_at_name(name, name if path in paths else path.name, finder))
            if not problem and path.is_dir():
                continue
            if not problem and not stat.S_ISREG(path.stat().st_mode):
                problem = "not a regular file"
            if problem:
                raise OSError(problem)
            with path.open("rb") as file:
                data = file.read(scan.LIMIT + 1)
        except OSError as error:
            result.unread.append((name, error.strerror or str(error)))
            continue
        if len(data) > scan.LIMIT:
            result.unread.append((name, f"only the first {scan.LIMIT >> 20} MiB"))
            data = data[: scan.LIMIT]
        searched += 1
        result.findings.extend(look(name, data, finder, result.unread, 0))
    return result._replace(searched=searched)


def look_at_name(place: str, name: str, finder: Finder) -> list[Finding]:
    hits = {(hit.field, wrap("in the name", hit.form), hit.sure) for hit in finder.find(os.fsencode(name))}
    return [Finding(place, None, field, form, sure, 1) for field, form, sure in sorted(hits)]


def walk(paths: list[Path], unread: list[tuple[str, str]]) -> Iterator[tuple[Path, str]]:
    """List files, and folders because of their names."""

    def failed(error: OSError) -> None:
        unread.append((Path(error.filename).as_posix(), error.strerror or "cannot be listed"))

    seen = set()
    for path in paths:
        files = [(path, "")]
        if path.is_dir():
            for folder, folders, names in os.walk(path, onerror=failed):
                folders.sort()
                for name in sorted(folders + names):
                    file = Path(folder, name)
                    files.append((file, "link to a directory" if name in folders and file.is_symlink() else ""))
        for file, problem in files:
            if file not in seen:
                seen.add(file)
                yield file, problem


def look(name: str, data: bytes, finder: Finder, unread: list[tuple[str, str]], nesting: int) -> list[Finding]:
    """Search one file or archive member, after opening the containers that Python can open."""
    if nesting > MAX_NESTING:
        unread.append((name, "too many archives inside each other"))
        return []
    if data[:2] in (b"\x1f\x8b", b"\x78\x01", b"\x78\x5e", b"\x78\x9c", b"\x78\xda"):
        plain, end, problem = finder.unpack(data, 0, scan.LIMIT)
        is_gzip = data[:1] == b"\x1f"
        if is_gzip or not problem or len(plain) > 256:  # else it is text such as "x^2"
            if problem:
                unread.append((name, problem))
            behind = data[end:].strip(b"\0")
            return look(name, plain + b"\n" + behind if behind else plain, finder, unread, nesting + 1)
    findings: list[Finding] = []
    binary = b"\0" in data[:8192]
    zip_end = data.rfind(b"PK\x05\x06", -65557)
    if data[:4] == b"PK\x03\x04" or (zip_end >= 0 and zipfile.is_zipfile(io.BytesIO(data))):
        # What stands around the members still has to be searched: other text, a comment, a whole database.
        findings, data = look_in_zip(name, data, finder, unread, nesting + 1)
        binary = True
    closed = {match.start(): list(CLOSED)[(match.lastindex or 1) - 1] for match in CLOSED_START.finditer(data)}
    if 0 in closed and closed[0] != "zip":
        unread.append((name, closed[0]))
        return findings
    unread += [(name, f"holds {kind} data") for kind in sorted(set(closed.values()))]
    if data[257:262] == b"ustar":  # its members can be compressed again
        unread.append((name, "tar archive; unpack it first"))
        return findings
    if data[:2] in (b"\xff\xfe", b"\xfe\xff") and not ASCII.search(data):  # else it is a mixture; search it as bytes
        data = data.decode("utf-16", "replace").encode("utf-8", "replace")
        binary = False

    tables = [] if binary or ".sql" not in name.lower() else list(find_tables(data))
    groups: dict[tuple[str, str, str, bool], set[int]] = {}
    for hit in finder.find(data):
        index = bisect_right(tables, (hit.start, "\U0010ffff")) - 1
        table = tables[index][1] if index >= 0 else ""
        place = f"{name}:{table}" if table else name
        groups.setdefault((place, hit.field, hit.form, hit.sure), set()).add(hit.start)
    unread += [(name, problem) for problem in sorted(finder.problems)]
    finder.problems.clear()
    findings += [
        Finding(place, None if binary else data.count(b"\n", 0, min(starts)) + 1, field, form, sure, len(starts))
        for (place, field, form, sure), starts in groups.items()
    ]
    return sorted(findings, key=lambda finding: (finding.line or 0, finding.place, finding.field, finding.form))


def look_in_zip(
    name: str, data: bytes, finder: Finder, unread: list[tuple[str, str]], nesting: int
) -> tuple[list[Finding], bytes]:
    """Search the members. Return the findings and all bytes that do not belong to a member that was read."""
    findings = []
    done: list[tuple[int, int]] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entry = archive.start_dir
            for member in archive.infolist():
                place = f"{name}!{member.filename}"
                findings += look_at_name(place, member.filename, finder)
                lengths = struct.unpack("<3H", data[entry + 28 : entry + 34])  # name, extra field, comment
                done.append((entry + 46, entry + 46 + lengths[0]))
                entry += 46 + sum(lengths)
                start = member.header_offset
                if data[start : start + 4] == b"PK\3\4":
                    done.append((start, start + 30))
                try:
                    with archive.open(member) as file:
                        plain = file.read(finder.room + 1)
                except Exception as error:  # damaged archives fail in too many ways to list
                    unread.append((place, str(error) or type(error).__name__))
                    continue
                if len(plain) > finder.room:
                    unread.append((place, f"unpacks to more than {scan.LIMIT >> 20} MiB"))
                    plain = plain[: finder.room]
                finder.room -= len(plain)
                lengths = struct.unpack("<2H", data[start + 26 : start + 30])  # name, extra field
                done.append((start, start + 30 + lengths[0]))
                start += 30 + sum(lengths)
                done.append((start, start + member.compress_size))
                if plain:
                    findings += look(place, plain, finder, unread, nesting)
    except Exception as error:
        unread.append((name, str(error) or type(error).__name__))
    rest, position = [], 0
    for start, end in sorted(done):
        rest.append(data[position:start])
        position = max(position, end)
    return findings, b"\0".join([*rest, data[position:]])


def find_tables(dump: bytes) -> Iterator[tuple[int, str]]:
    """Say from which byte on a plain SQL dump fills which table."""
    copying = False
    for match in STATEMENT.finditer(dump):
        if copying and not match["end"]:
            continue  # a row of data that looks like SQL
        copying = bool(match["copied"])
        table = match["copied"] or match["inserted"] or b""
        yield match.start(), re.sub(r'["`\[\]]', "", table.decode("utf-8", "replace"))
