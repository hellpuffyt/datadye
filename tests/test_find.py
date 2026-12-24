"""Plant one person with the tools applications use, then look for that person.

The planted copies come from the standard library's own encoders, never from datadye's code.
"""

import base64
import bz2
import gzip
import hashlib
import io
import json
import re
import sqlite3
import subprocess
import sys
import tarfile
import urllib.parse
import zipfile
import zlib
from email.message import EmailMessage
from pathlib import Path

import pytest

from datadye import files
from datadye.cli import main
from datadye.files import search
from datadye.person import invent, load
from datadye.scan import Finder

ROOT = Path(__file__).resolve().parent.parent
PERSON = invent("the person in these tests")
EMAIL, NAME, PHONE = PERSON["email"], PERSON["name"], PERSON["phone"]
FIRST, LAST = NAME.split()
DIGITS = re.sub(r"\D", "", PHONE)
SHA = hashlib.sha256(EMAIL.encode()).hexdigest()


def mail(encoding):
    message = EmailMessage()
    message["Subject"] = "Your order"
    message.set_content(
        f"Grüße, wir schreiben Ihnen heute an die Adresse {EMAIL} wegen der Bestellung.\n", cte=encoding
    )
    return message.as_bytes()


def packed(data):
    return base64.b64encode(data)


COPIES = {
    "plain": (f"INFO signup {EMAIL} ok", "email", "as written"),
    "upper case": (EMAIL.upper(), "email", "as written"),
    "name": (f"Dear {NAME},", "name", "as written"),
    "form": (urllib.parse.urlencode({"n": NAME}), "name", "as written"),
    "surname": (f"surname={LAST}", "name", "first or last name only"),
    "phone": (PHONE, "phone", "as written"),
    "phone in a form": (urllib.parse.urlencode({"p": PHONE}), "phone", "as written"),
    "phone 00": (f"00{DIGITS}", "phone", "as written"),
    "name in a path": (f"/u/{FIRST}%20{LAST}/edit", "name", "URL-encoded"),
    "phone digits": (f"tel={DIGITS};", "phone", "as written"),
    "phone national": (f"({DIGITS[1:4]}) {DIGITS[4:7]}-{DIGITS[7:]}", "phone", "as written"),
    "cut": (f"user {EMAIL[:14]}... ok", "email", "cut short"),
    "local part": (f"user {EMAIL.split('@')[0]} ok", "email", "cut short"),
    "url": (urllib.parse.quote(EMAIL, safe=""), "email", "URL-encoded"),
    "url twice": (urllib.parse.quote(urllib.parse.quote(EMAIL, safe="")), "email", "URL-encoded twice"),
    "html": (EMAIL.replace("@", "&#64;"), "email", "HTML-escaped"),
    "html hex": ("".join(f"&#x{ord(c):x};" for c in EMAIL), "email", "HTML-escaped"),
    "json": (json.dumps(EMAIL).replace("@", "\\u0040"), "email", "string-escaped"),
    "mail in JSON twice": (
        json.dumps(json.dumps(mail("quoted-printable").decode())),
        "email",
        "string-escaped, string-escaped, quoted-printable",
    ),
    "mail base64": (mail("base64"), "email", "Base64"),
    "mail quoted": (mail("quoted-printable"), "email", "quoted-printable"),
    "hex": (json.dumps({"to": EMAIL}).encode().hex(), "email", "hex"),
    "hex odd": ("a" + EMAIL.encode().hex(), "email", "hex"),
    "gzip in Base64": (packed(gzip.compress(EMAIL.encode())), "email", "Base64 of compressed data"),
    "zlib in hex": (zlib.compress(EMAIL.encode()).hex(), "email", "hex of compressed data"),
    "url in Base64": (packed(urllib.parse.quote(EMAIL, safe="").encode()), "email", "Base64, URL-encoded"),
    "sha256": (SHA, "email", "SHA-256 hash"),
    "sha256 upper": (SHA.upper(), "email", "SHA-256 hash"),
    "sha256 Base64": (packed(bytes.fromhex(SHA)), "email", "Base64 of SHA-256 hash"),
    "sha256 cut": (f"user:{SHA[:12]} ok", "email", "SHA-256 hash, first 12 digits"),
    "md5 upper-case text": (hashlib.md5(EMAIL.upper().encode()).hexdigest(), "email", "MD5 hash"),
    "sha1 phone": (hashlib.sha1(("+" + DIGITS).encode()).hexdigest(), "phone", "SHA-1 hash"),
    "sha512 surname": (hashlib.sha512(LAST.lower().encode()).hexdigest(), "name", "SHA-512 hash"),
}


@pytest.fixture
def finder():
    return Finder(PERSON)


def found(finder, data):
    data = data.encode() if isinstance(data, str) else data
    return {(hit.field, hit.form, hit.sure) for hit in finder.find(data)}


@pytest.mark.parametrize("copy", COPIES)
def test_copy_is_found_once_and_named(finder, copy):
    data, field, form = COPIES[copy]
    assert found(finder, data) == {(field, form, True)}


@pytest.mark.parametrize("before", range(8))
@pytest.mark.parametrize("encode", [base64.b64encode, base64.urlsafe_b64encode])
def test_base64_at_every_position(finder, encode, before):
    token = encode(json.dumps({"ü" * before: 1, "x" * before: EMAIL}, ensure_ascii=False).encode()).rstrip(b"=")
    for glued in range(4):
        assert ("email", "Base64", True) in found(finder, b"A" * glued + token)


def test_short_hash_is_only_possible(finder):
    assert found(finder, f"user={SHA[:8]} ok") == {("email", "SHA-256 hash, first 8 digits", False)}
    assert found(finder, f"user={SHA[:7]} ok") == set()
    assert found(finder, SHA[:8] + "0" * 56) == set()


def test_other_people_are_not_found(finder):
    for number in range(300):
        other = invent(f"somebody else {number}")
        if other["phone"] == PHONE:
            continue
        text = json.dumps(other) + hashlib.sha256(other["email"].encode()).hexdigest()
        assert found(finder, text) == set()
        assert found(finder, packed(text.encode())) == set()
    assert found(finder, EMAIL[:14] + "zz@example.com") == set()
    assert found(finder, f"9{DIGITS[1:]}") == found(finder, f"{DIGITS}0") == set()


def test_copies_that_touch_are_all_found(finder):
    both = {("email", "as written", True), ("phone", "as written", True)}
    assert found(finder, f"email={EMAIL}&phone={DIGITS}&again={EMAIL}") == both
    assert len(list(finder.find(f"{EMAIL}|{EMAIL}/{EMAIL}".encode()))) == 3


def test_unrelated_escape_next_to_a_plain_copy_is_not_a_second_copy(finder):
    assert found(finder, f"q=a%20b&u={EMAIL}&r=c%20d") == {("email", "as written", True)}


# Whole files


def look(tmp_path, *arguments, person=PERSON):
    (tmp_path / "person.json").write_text(json.dumps(person))
    code = main(["find", str(tmp_path / "person.json"), str(tmp_path / "in"), "--json", *arguments])
    return code


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "in").mkdir()
    return tmp_path / "in"


def report(capsys):
    return json.loads(capsys.readouterr().out)


def places(items, folder):
    return [item["place"].removeprefix(folder.as_posix() + "/") for item in items]


def test_archives_are_opened(folder, tmp_path, capsys):
    (folder / "old.log.gz").write_bytes(gzip.compress(b"start\n") + gzip.compress(EMAIL.encode()))
    with zipfile.ZipFile(folder / "export.xlsx", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/sharedStrings.xml", f"<t>{EMAIL}</t>")
    (folder / "excel.csv").write_bytes(f"id\n{EMAIL}\n".encode("utf-16"))
    assert look(tmp_path) == 1
    result = report(capsys)
    assert places(result["unexpected"], folder) == ["excel.csv", "export.xlsx!xl/sharedStrings.xml", "old.log.gz"]
    assert [item["line"] for item in result["unexpected"]] == [2, 1, 2]
    assert result["files_searched"] == 3


def test_what_cannot_be_read_is_never_called_clean(folder, tmp_path, capsys):
    (folder / "a.bz2").write_bytes(bz2.compress(EMAIL.encode()))
    (folder / "b.pdf").write_bytes(b"%PDF-1.7 ...")
    (folder / "c.dump").write_bytes(b"PGDMP\x01\x0e")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        archive.addfile(tarfile.TarInfo("x"))
    (folder / "d.tar.gz").write_bytes(gzip.compress(buffer.getvalue()))
    (folder / "e.gz").write_bytes(gzip.compress(b"x" * 9000)[:-12])
    (folder / "f.zip").write_bytes(b"PK\x03\x04 damaged")
    (folder / "gone").symlink_to("nowhere")
    nested = b"end"
    for _ in range(8):
        nested = gzip.compress(nested)
    (folder / "nested.gz").write_bytes(nested)
    assert look(tmp_path) == 2
    names = ["a.bz2", "b.pdf", "c.dump", "d.tar.gz", "e.gz", "f.zip", "gone", "nested.gz"]
    assert places(report(capsys)["not_searched"], folder) == names
    assert look(tmp_path, "--skip", "*/in/*") == 2  # nothing at all was searched
    assert report(capsys)["files_searched"] == 0


def test_the_readable_part_of_a_damaged_file_is_searched(folder, tmp_path, capsys):
    (folder / "app.log.gz").write_bytes(gzip.compress(EMAIL.encode() + b"\n" + bytes(9000))[:-12])
    assert look(tmp_path) == 1
    result = report(capsys)
    assert len(result["unexpected"]) == len(result["not_searched"]) == 1


def test_size_limits_are_reported(folder, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(files, "LIMIT", 1 << 20)
    late = b"\0" * (1 << 20) + EMAIL.encode()
    (folder / "big.bin").write_bytes(late)
    (folder / "bomb.gz").write_bytes(gzip.compress(late))
    with zipfile.ZipFile(folder / "bomb.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("x", late)
    assert look(tmp_path) == 2
    assert places(report(capsys)["not_searched"], folder) == ["big.bin", "bomb.gz", "bomb.zip"]


DUMP = f"""\
CREATE TABLE users (email text);
COPY public.users (id, email) FROM stdin;
1\t{EMAIL}
INSERT INTO audit VALUES looks like SQL but is a row\t{EMAIL}
\\.
COPY public.audit_log (id, body) FROM stdin;
1\t\\\\x{EMAIL.encode().hex()}
\\.
INSERT INTO `carts` VALUES (1,'{EMAIL}');
-- {EMAIL}
"""


def test_tables_of_a_dump_are_named(folder, tmp_path, capsys):
    (folder / "dump.sql").write_text(DUMP)
    assert look(tmp_path, "--expect", "*/dump.sql:public.users") == 1
    result = report(capsys)
    assert [(item["line"], item["times"]) for item in result["expected"]] == [(3, 2)]
    assert places(result["unexpected"], folder) == ["dump.sql:public.audit_log", "dump.sql:carts", "dump.sql"]


def test_expected_place_without_the_person_is_a_failure(folder, tmp_path, capsys):
    (folder / "dump.sql").write_text("COPY public.users (id) FROM stdin;\n\\.\n")
    assert look(tmp_path) == 0
    capsys.readouterr()
    assert look(tmp_path, "--expect", "*/dump.sql:public.users") == 2
    assert report(capsys)["expected_but_missing"] == ["*/dump.sql:public.users"]


def test_possible_copies_do_not_fail_the_build(folder, tmp_path, capsys):
    (folder / "app.log").write_text(f"user {SHA[:9]} ok\n")
    assert look(tmp_path) == 0
    assert len(report(capsys)["possible"]) == 1


@pytest.mark.parametrize("change", [{"email": "someone@example.com"}, {"name": "Jo Doe"}, {"seed": ""}, {"seed": None}])
def test_only_invented_people_are_accepted(folder, tmp_path, capsys, change):
    assert look(tmp_path, person=PERSON | change) == 2
    assert "invented" in capsys.readouterr().err


def test_new_people_are_different_and_usable(tmp_path, capsys):
    people = []
    for _ in range(20):
        assert main(["new"]) == 0
        (tmp_path / "person.json").write_text(capsys.readouterr().out)
        people.append(load(tmp_path / "person.json"))
    assert len({person["email"] for person in people}) == 20
    assert all(person["email"].endswith("@example.com") and " 555 01" in person["phone"] for person in people)


def test_file_names_cannot_control_the_terminal(folder, tmp_path, capsys):
    (folder / "a\x1b[2Jb.log").write_text(EMAIL)
    (tmp_path / "person.json").write_text(json.dumps(PERSON))
    assert main(["find", str(tmp_path / "person.json"), str(folder)]) == 1
    output = capsys.readouterr().out
    assert "a?[2Jb.log line 1" in output and "\x1b" not in output


def test_searching_changes_nothing(folder):
    (folder / "app.log").write_text(EMAIL)
    before = (folder / "app.log").stat()
    search([folder], Finder(PERSON), [], folder / "person.json")
    after = (folder / "app.log").stat()
    assert (before.st_mtime_ns, before.st_size) == (after.st_mtime_ns, after.st_size)
    assert [path.name for path in folder.iterdir()] == ["app.log"]


def test_the_person_file_itself_is_not_a_leak(folder, capsys):
    (folder / "person.json").write_text(json.dumps(PERSON))
    (folder / "app.log").write_text("quiet\n")
    assert main(["find", str(folder / "person.json"), str(folder)]) == 0
    assert "nowhere" in capsys.readouterr().out


def test_sqlite_file(folder, tmp_path, capsys):
    with sqlite3.connect(folder / "shop.db") as db:
        db.execute("CREATE TABLE users (email)")
        db.execute("INSERT INTO users VALUES (?)", (EMAIL,))
    db.close()
    assert look(tmp_path) == 1
    assert report(capsys)["unexpected"][0]["line"] is None


@pytest.mark.parametrize("fixed", [False, True])
def test_example_shop(tmp_path, capsys, fixed):
    (tmp_path / "person.json").write_text(json.dumps(PERSON))
    out = tmp_path / "in"
    script = [sys.executable, ROOT / "examples" / "shop.py", tmp_path / "person.json", out]
    subprocess.run(script + ["--fixed"] * fixed, check=True)
    assert look(tmp_path, "--expect", "*/dump.sql:users", "--expect", "*/mail/*") == (0 if fixed else 1)
    unexpected = report(capsys)["unexpected"]
    leaks = [
        ("app.log", "URL-encoded"),
        ("app.log", "Base64"),
        ("dump.sql:jobs", "hex"),
        ("partners.csv", "SHA-256 hash"),
        ("sms.log.1.gz", "as written"),
    ]
    forms = [item["form"] for item in unexpected]
    assert list(zip(places(unexpected, out), forms, strict=True)) == ([] if fixed else leaks)


@pytest.mark.parametrize("text", ["%25" * 100_000, "A" * 400_000, "&#64;" * 60_000, "f0" * 200_000, "=\n" * 100_000])
def test_repetitive_input_does_not_explode(finder, text):
    assert found(finder, text) == set()
