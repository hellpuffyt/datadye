"""Open the files, name the place of each hit, and say what could not be read."""

import io
import os
import re
import stat
import zipfile
import zlib
from bisect import bisect_right
from collections.abc import Iterator
from fnmatch import fnmatchcase
from pathlib import Path
from typing import NamedTuple

from datadye.scan import LIMIT, Finder, decompress

# Formats that hold text in a way this program does not undo.
CLOSED = {
    b"%PDF-": "PDF",
    b"PGDMP": "pg_dump custom format; use plain SQL",
    b"PAR1": "Parquet",
    b"BZh": "bzip2",
    b"\xfd7zXZ\x00": "xz",
    b"\x28\xb5\x2f\xfd": "zstd",
    b"\x04\x22\x4d\x18": "lz4",
    b"7z\xbc\xaf\x27\x1c": "7-Zip",
    b"Rar!\x1a\x07": "RAR",
}
STATEMENT = re.compile(
    rb"^(?:(?P<copy>COPY)[ ]+(?P<copied>[^\s(]+)"
    rb"|(?:INSERT(?:[ ]+IGNORE)?[ ]+INTO|REPLACE[ ]+INTO)[ ]+(?P<inserted>[^\s(]+)"
    rb"|(?P<end>\\\.)|(?:CREATE|ALTER|DROP|SET|SELECT|UPDATE|DELETE|--))",
    re.MULTILINE,
)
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


def search(paths: list[Path], finder: Finder, skip: list[str], person_file: Path) -> Result:
    """Search files and directories. Nothing is left out in silence."""
    searched = 0
    findings: list[Finding] = []
    unread: list[tuple[str, str]] = []
    for path, problem in walk(paths, unread):
        name = path.as_posix()
        if any(fnmatchcase(name, pattern) for pattern in skip):
            continue
        try:
            if not problem and person_file.exists() and path.samefile(person_file):
                continue
            if not problem and not stat.S_ISREG(path.stat().st_mode):
                problem = "not a regular file"
            if problem:
                raise OSError(problem)
            with path.open("rb") as file:
                data = file.read(LIMIT + 1)
        except OSError as error:
            unread.append((name, error.strerror or str(error)))
            continue
        if len(data) > LIMIT:
            unread.append((name, f"only the first {LIMIT >> 20} MiB"))
            data = data[:LIMIT]
        searched += 1
        findings += look(name, data, finder, unread, 0)
    return Result(searched, findings, unread)


def walk(paths: list[Path], unread: list[tuple[str, str]]) -> Iterator[tuple[Path, str]]:
    def failed(error: OSError) -> None:
        unread.append((Path(error.filename).as_posix(), error.strerror or "cannot be listed"))

    seen = set()
    for path in paths:
        if not path.is_dir():
            files = [(path, "")]
        else:
            files = []
            for folder, folders, names in os.walk(path, onerror=failed):
                folders.sort()
                files += [(Path(folder, f), "link to a directory") for f in folders if Path(folder, f).is_symlink()]
                files += [(Path(folder, name), "") for name in sorted(names)]
        for file, problem in files:
            if file not in seen:
                seen.add(file)
                yield file, problem


def look(name: str, data: bytes, finder: Finder, unread: list[tuple[str, str]], nesting: int) -> list[Finding]:
    """Search one file or archive member, after opening the containers that Python can open."""
    if nesting > MAX_NESTING:
        unread.append((name, "too many archives inside each other"))
        return []
    if data[:2] == b"\x1f\x8b":
        plain, problem = decompress(data, LIMIT)
        if problem:
            unread.append((name, problem))
        return look(name, plain, finder, unread, nesting + 1)
    if data[:4] == b"PK\x03\x04":
        return look_in_zip(name, data, finder, unread, nesting + 1)
    for magic, kind in CLOSED.items():
        if data.startswith(magic):
            unread.append((name, kind))
            return []
    if data[257:262] == b"ustar":  # its members can be compressed again
        unread.append((name, "tar archive; unpack it first"))
        return []
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        data = data.decode("utf-16", "replace").encode("utf-8", "replace")

    binary = b"\0" in data[:8192]
    tables = [] if binary or ".sql" not in name.lower() else list(find_tables(data))
    groups: dict[tuple[str, str, str, bool], list[int]] = {}
    for hit in finder.find(data):
        index = bisect_right(tables, (hit.start, "\U0010ffff")) - 1
        table = tables[index][1] if index >= 0 else ""
        place = f"{name}:{table}" if table else name
        groups.setdefault((place, hit.field, hit.form, hit.sure), []).append(hit.start)
    findings = [
        Finding(place, None if binary else data.count(b"\n", 0, min(starts)) + 1, field, form, sure, len(starts))
        for (place, field, form, sure), starts in groups.items()
    ]
    return sorted(findings, key=lambda finding: (finding.line or 0, finding.place, finding.field, finding.form))


def look_in_zip(name: str, data: bytes, finder: Finder, unread: list[tuple[str, str]], nesting: int) -> list[Finding]:
    findings = []
    room = LIMIT
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for member in archive.infolist():
                place = f"{name}!{member.filename}"
                try:
                    with archive.open(member) as file:
                        plain = file.read(room + 1)
                except (OSError, EOFError, RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error) as error:
                    unread.append((place, str(error)))
                    continue
                if len(plain) > room:
                    unread.append((name, f"only the first {LIMIT >> 20} MiB"))
                    break
                room -= len(plain)
                findings += look(place, plain, finder, unread, nesting)
    except (zipfile.BadZipFile, ValueError) as error:
        unread.append((name, str(error)))
    return findings


def find_tables(dump: bytes) -> Iterator[tuple[int, str]]:
    """Say from which byte on a plain SQL dump fills which table."""
    copying = False
    for match in STATEMENT.finditer(dump):
        if copying and not match["end"]:
            continue  # a row of data that looks like SQL
        copying = bool(match["copy"])
        table = match["copied"] or match["inserted"] or b""
        yield match.start(), re.sub(r'["`\[\]]', "", table.decode("utf-8", "replace"))
