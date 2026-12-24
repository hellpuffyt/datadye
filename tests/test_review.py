"""One test for each way in which a run once sounded clean, crashed or cost too much. See the journal."""

import base64
import bz2
import gzip
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import tracemalloc
import urllib.parse
import zipfile
import zlib
from pathlib import Path

import pytest
from test_find import DIGITS, EMAIL, NAME, PERSON, SHA, found, places, report

from datadye.cli import main
from datadye.scan import MAX_ESCAPES, Finder

RAW_SHA = bytes.fromhex(SHA)
PREFIXES = ["/ab/", "/avatar/", "key-1-", "session_", "GET /collect/v1/", "cache:7", "a" * 9]


@pytest.fixture
def finder():
    return Finder(PERSON)


@pytest.fixture
def run(tmp_path, capsys):
    """Search the files that a test has put into a folder. A second file shows that the person was used."""
    folder = tmp_path / "in"
    folder.mkdir()
    (tmp_path / "person.json").write_text(json.dumps(PERSON))
    (tmp_path / "used.txt").write_text(EMAIL)

    def search(*arguments):
        used = str(tmp_path / "used.txt")
        code = main(["find", str(tmp_path / "person.json"), str(folder), used, "--expect", used, "--json", *arguments])
        return code, report(capsys)

    search.folder = folder
    return search


# H1: text attached to the front of encoded data


@pytest.mark.parametrize("prefix", PREFIXES)
@pytest.mark.parametrize(
    "token",
    [
        base64.b64encode(gzip.compress(EMAIL.encode())),
        base64.b64encode(gzip.compress(EMAIL.encode())[:9] + b"\x13" + gzip.compress(EMAIL.encode())[10:]),
        base64.urlsafe_b64encode(zlib.compress(EMAIL.encode())),
        base64.b64encode(urllib.parse.quote(EMAIL, safe="").encode()),
        base64.encodebytes(b"some more text here " * 5 + EMAIL.encode() + b" and some more text" * 5),
        base64.urlsafe_b64encode(RAW_SHA),
        SHA.encode(),
        gzip.compress(EMAIL.encode()).hex().encode(),
    ],
    ids=["gzip", "gzip from macOS", "zlib", "url", "wrapped", "sha256 Base64", "sha256 hex", "gzip hex"],
)
def test_text_in_front_of_a_token(finder, prefix, token):
    assert "email" in {field for field, _, sure in found(finder, prefix.encode() + token + b".png") if sure}


# H2: user names made from the address


def test_user_names_made_from_the_address(finder):
    local = EMAIL.split("@")[0]
    for name in (local + "2", local.replace(".", ""), local.replace(".", "_"), EMAIL[:14] + "zz"):
        assert [(field, sure) for field, _, sure in found(finder, f"user={name};")] == [("email", True)], name
    assert {sure for _, _, sure in found(finder, f"user={EMAIL[:8]}x")} == {False}


# H3: what is inside an encoding is found or reported


def zipped(data):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a.txt", data)
    return buffer.getvalue()


def nested(data, times):
    for _ in range(times):
        data = base64.b64encode(data)
    return data


INNER = {
    "Base64 five times": nested(EMAIL.encode(), 5),
    "Latin-1 around a hash": base64.b64encode(f'{{"city":"Köln","u":"{SHA}"}}'.encode("latin-1")),
    "Latin-1 around Base64": base64.b64encode("Köln ".encode("latin-1") + base64.b64encode(EMAIL.encode())),
    "UTF-16 in Base64": base64.b64encode(f"Köln {EMAIL}".encode("utf-16-le")),
    "UTF-16 without mark": f"id\n{EMAIL}\n".encode("utf-16-le"),
    "UTF-16 big-endian without mark": f"id\n{EMAIL}".encode("utf-16-be"),
    "UTF-32": f"id\n{EMAIL}\n".encode("utf-32"),
    "zlib file": zlib.compress(b"blob 40\0" + EMAIL.encode()),
    "zip with a program in front": b"#!/bin/sh\nexit 0\n" + zipped(EMAIL),
    "gzip after a header": b"HEAD\x00\x01" + gzip.compress(EMAIL.encode()),
}


@pytest.mark.parametrize("name", INNER)
def test_inner_data_is_found(run, name):
    (run.folder / "data").write_bytes(INNER[name])
    code, result = run()
    assert code == 1 and result["unexpected"][0]["field"] == "email"


LONG = bytes(2 << 20) + EMAIL.encode()
UNSEEN = {
    "too many levels": nested(EMAIL.encode(), 12),
    "after the limit": base64.b64encode(gzip.compress(LONG)),
    "cut off": base64.b64encode(gzip.compress(b"start " * 9 + os.urandom(99) + EMAIL.encode())[:-60]),
    "damaged": base64.b64encode(gzip.compress(b"start " * 9 + EMAIL.encode())[:14] + b"\xff" * 50),
    "bzip2": base64.b64encode(bz2.compress(EMAIL.encode())),
    "zip": base64.b64encode(zipped(EMAIL)),
    "pdf": base64.b64encode(b"%PDF-1.7 ..."),
}


@pytest.mark.parametrize("name", UNSEEN)
def test_inner_data_that_is_not_searched_is_reported(run, name, monkeypatch):
    monkeypatch.setattr("datadye.scan.INNER_LIMIT", 1 << 20)
    (run.folder / "data").write_bytes(b"x=" + UNSEEN[name] + b"\n")
    code, result = run()
    assert code == 2 and places(result["not_searched"], run.folder) == ["data"]


def test_ordinary_text_is_not_called_incomplete(run):
    lines = [f'{n} GET /a%20b/{hashlib.md5(b"%d" % n).hexdigest()} "x^2 BZh &xq; \\"q\\"" {n:09}' for n in range(3000)]
    lines += [base64.b64encode(hashlib.sha512(line.encode()).digest()).decode() for line in lines]
    (run.folder / "app.log").write_text("\n".join(lines))
    code, result = run()
    assert code == 0 and result["not_searched"] == []


# H4: names of files, folders and archive members


def test_names_are_searched(run):
    (run.folder / f"{EMAIL}.jpg").write_text("picture")
    (run.folder / NAME.replace(" ", "_")).mkdir()
    (run.folder / "export.zip").write_bytes(b"")
    with zipfile.ZipFile(run.folder / "export.zip", "w") as archive:
        archive.writestr(f"users/{DIGITS}/a.txt", "x")
    code, result = run()
    assert code == 1
    assert {(item["field"], item["form"], item["line"]) for item in result["unexpected"]} == {
        ("email", "in the name", None),
        ("name", "in the name", None),
        ("phone", "in the name", None),
    }


# H5: a person who is nowhere


def test_a_person_who_is_nowhere_is_not_a_clean_result(tmp_path, capsys):
    (tmp_path / "person.json").write_text(json.dumps(PERSON))
    (tmp_path / "app.log").write_text("quiet\n")
    arguments = ["find", str(tmp_path / "person.json"), str(tmp_path / "app.log")]
    assert main(arguments) == 2
    assert "nowhere" in capsys.readouterr().out
    assert main([*arguments, "--json"]) == 2
    assert report(capsys)["person_found"] is False


# M1: damaged archives


def test_damaged_zip_member_does_not_stop_the_run(run):
    for method, name in ((zipfile.ZIP_LZMA, "a.zip"), (zipfile.ZIP_BZIP2, "b.zip"), (zipfile.ZIP_DEFLATED, "c.zip")):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", method) as archive:
            archive.writestr("a.txt", " ".join(map(str, range(400))))
            archive.writestr("b.txt", EMAIL)
        data = bytearray(buffer.getvalue())
        data[55:66] = bytes(byte ^ 0xFF for byte in data[55:66])
        (run.folder / name).write_bytes(data)
    code, result = run()
    assert code == 1
    assert places(result["unexpected"], run.folder) == ["a.zip!b.txt", "b.zip!b.txt", "c.zip!b.txt"]
    members = [place for place in places(result["not_searched"], run.folder) if "!" in place]
    assert members == ["a.zip!a.txt", "b.zip!a.txt", "c.zip!a.txt"]


# M2: words of other people in place of a table name


@pytest.mark.parametrize("line", ["other.person@real.example said", "other.person said", "other.person (at home)"])
def test_text_is_not_printed_as_a_table_name(run, line):
    (run.folder / "t.sql").write_text(f"INSERT INTO notes VALUES (1,'mail\nINSERT INTO {line}\n{EMAIL}');\n")
    code, result = run()
    assert code == 1 and "other" not in json.dumps(result)


# M3: time and memory


def seconds(finder, data):
    start = time.process_time()
    list(finder.find(data))
    return time.process_time() - start


def test_many_gzip_members_take_linear_time(run):
    (run.folder / "a.gz").write_bytes(gzip.compress(b"") * 80_000)
    start = time.process_time()
    assert run()[0] == 0
    assert time.process_time() - start < 1.5


def test_one_budget_for_a_file_and_all_that_is_in_it(run, monkeypatch):
    monkeypatch.setattr("datadye.scan.LIMIT", 1 << 20)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for number in range(5):
            archive.writestr(f"{number}.zip", zipped(b" " * (1 << 18)))
    (run.folder / "a.zip").write_bytes(buffer.getvalue())
    tokens = [base64.b64encode(gzip.compress(b" " * (1 << 18))) for _ in range(5)]
    (run.folder / "b.log").write_bytes(b"\n".join(tokens))
    code, result = run()
    assert code == 2
    assert {item["reason"] for item in result["not_searched"]} == {"unpacks to more than 1 MiB"}
    assert {item["place"][-5:] for item in result["not_searched"]} >= {"b.log", "a.txt"}


def test_escaped_text_needs_little_memory(finder):
    data = b"%41" * 120_000 + urllib.parse.quote(EMAIL, safe="").encode() + b"%41" * 30_000
    tracemalloc.start()
    assert ("email", "URL-encoded", True) in found(finder, data)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 20 * len(data)


def test_a_copy_across_two_rounds_of_escapes(finder):
    whole = "".join(f"%{ord(character):02x}" for character in EMAIL).encode()
    for before in range(5, 35, 7):
        assert ("email", "URL-encoded", True) in found(finder, b"%41" * (MAX_ESCAPES - before) + b" " + whole)


# Low


def test_brackets_in_a_path_are_taken_literally(run):
    (run.folder / "[id]").mkdir()
    (run.folder / "[id]" / "p.log").write_text(EMAIL)
    assert run("--expect", str(run.folder / "[id]" / "p.log"))[0] == 0


def test_skipped_files_are_listed(run):
    (run.folder / "a.pdf").write_text(EMAIL)
    code, result = run("--skip", "*.pdf")
    assert code == 0 and result["skipped"] == [(run.folder / "a.pdf").as_posix()]


def test_closed_pipe_and_plain_ascii_terminal(run):
    (run.folder / "Köln.log").write_text(EMAIL)
    command = [sys.executable, "-m", "datadye", "find", str(run.folder.parent / "person.json"), str(run.folder)]
    ascii_only = os.environ | {"PYTHONIOENCODING": "ascii"}
    result = subprocess.run(command, env=ascii_only, capture_output=True, text=True)
    assert result.returncode == 1 and "\\xf6ln.log" in result.stdout and not result.stderr
    read, write = os.pipe()
    os.close(read)
    result = subprocess.run(command, stdout=write, stderr=subprocess.PIPE, text=True)
    os.close(write)
    assert result.returncode == 1 and not result.stderr


# Second review: whatever stands around a container is searched as well


def commented(comment):
    data = zipped("nothing here")
    return data[:-2] + len(comment).to_bytes(2, "little") + comment


def database(blob):
    with tempfile.TemporaryDirectory() as folder:
        db = sqlite3.connect(Path(folder, "a.db"))
        db.execute("CREATE TABLE files (body BLOB)")
        db.execute("INSERT INTO files VALUES (?)", (blob,))
        db.execute("CREATE TABLE users (email)")
        db.execute("INSERT INTO users VALUES (?)", (EMAIL,))
        db.commit()
        db.close()
        return Path(folder, "a.db").read_bytes()


FORM = b'\r\n--x\r\nContent-Disposition: form-data; name="email"\r\n\r\n' + EMAIL.encode() + b"\r\n--x--\r\n"
AROUND = {
    "form field after a zip": b"--x\r\n\r\n" + zipped("nothing here") + FORM,
    "SQLite file with a zip in it": database(zipped("nothing here")),
    "text with PK before a zip": b"PK=1 signup " + EMAIL.encode() + b"\n" + zipped("nothing here"),
    "text after a zip": zipped("nothing here") + EMAIL.encode(),
    "comment of a zip": commented(EMAIL.encode()),
    "text after gzip": gzip.compress(b"nothing here") + EMAIL.encode(),
    "text after zlib": zlib.compress(b"nothing here") + EMAIL.encode(),
    "ASCII after UTF-16": "\ufeffnothing here".encode("utf-16-le") + b"\n" + EMAIL.encode(),
    "Base64url below a long line": b"A" * 64
    + b"\n"
    + base64.urlsafe_b64encode(b"\xff\xfe\xfb>>>?" * 3 + EMAIL.encode()),
}


@pytest.mark.parametrize("name", AROUND)
def test_what_stands_around_a_container_is_searched(run, name):
    (run.folder / "data").write_bytes(AROUND[name])
    code, result = run()
    assert code == 1
    assert places(result["unexpected"], run.folder) == ["data"]
    assert result["unexpected"][0]["field"] == "email"


@pytest.mark.parametrize(
    "data",
    [
        zipped(EMAIL) + zipped("nothing here"),
        b"HEAD\0" + zipped(EMAIL) + b"\0" * 70_000,
        b"some text " + b"%PDF-1.7\n...",
        b"HEAD\0" + bz2.compress(EMAIL.encode()) + b"tail",
    ],
    ids=["two zips", "zip in a binary file", "PDF after text", "bzip2 in a binary file"],
)
def test_a_closed_format_in_the_middle_of_a_file_is_reported(run, data):
    (run.folder / "data").write_bytes(data)
    code, result = run()
    assert code == 2 and places(result["not_searched"], run.folder) == ["data"]


def test_a_member_is_not_reported_again_as_part_of_the_whole_file(run):
    with zipfile.ZipFile(run.folder / "a.zip", "w") as archive:  # stored, so it is also visible from outside
        archive.writestr(f"{EMAIL}.txt", EMAIL)
        archive.writestr("b.gz", gzip.compress(EMAIL.encode()))
        archive.writestr("c.zip", zipped(EMAIL))
    code, result = run("--expect", "*/a.zip!*")
    assert code == 0 and result["not_searched"] == []


LAYOUTS = {
    **{f"Base64 {width}": (base64.b64encode, width, "") for width in (40, 48, 57, 60, 64, 76, 80, 100, 128)},
    "Base64 indented": (base64.b64encode, 64, "    "),
    "Base64 quoted": (base64.b64encode, 76, "> "),
    "hex 60": (lambda data: data.hex().encode(), 60, ""),
    "hex 76 indented": (lambda data: data.hex().encode(), 76, "\t"),
}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_encoded_text_broken_across_lines(finder, layout):
    encode, width, before = LAYOUTS[layout]
    for position in range(150):
        text = encode(b"x" * position + b" " + EMAIL.encode() + b" " + b"y" * 60).decode()
        lines = "".join(f"{before}{text[i : i + width]}\n" for i in range(0, len(text), width))
        assert "email" in {field for field, _, sure in found(finder, f"key:\n{lines}end\n") if sure}, position


def test_each_hash_in_a_column_has_its_own_line(run):
    other = hashlib.sha256(b"other").hexdigest()
    (run.folder / "a.csv").write_text(f"{other}\n{SHA}\n{other}\n{SHA}\n{SHA[:8]}\n")
    result = run()[1]
    assert [(item["line"], item["times"]) for item in result["unexpected"]] == [(2, 2)]
    assert [item["line"] for item in result["possible"]] == [5]
