"""Find one known person in bytes: as written, escaped, encoded, compressed, hashed or cut short.

Copies are found by decoding what is in the file and looking again, not by searching for a list of
encoded values: a list fails when encodings are wrapped in each other, compressed or broken across lines.
"""

import binascii
import hashlib
import html
import re
import zlib
from bisect import bisect_left
from collections.abc import Iterator
from itertools import chain
from typing import NamedTuple

# shortcut: a file is read whole; read in overlapping blocks when people have larger files than this.
LIMIT = 512 * 1024 * 1024  # for one file, and once more for everything that is unpacked from it
INNER_LIMIT = 16 * 1024 * 1024  # for one piece of compressed data inside other data
MAX_DEPTH = 8  # nested encodings, for example hex of gzip of JSON of URL-encoded text
SHORTEST = 8  # a cut value counts from here on
CUT, CHANGED, PART = "cut short", "start of it, then other text", "first or last name only"
TOO_DEEP = f"more than {MAX_DEPTH} encodings inside each other"
WINDOW = 4096  # bytes read around an escape sequence
MAX_ESCAPES = 16384  # escape sequences undone at once; those in the WINDOW behind them are undone one level deeper

# Lines of an encoded block can be indented or quoted, as in YAML and mail.
BREAK = rb"\r?\n[ \t>]{0,16}"
HEX_LINE = re.compile(rb"[0-9A-Fa-f]{8,}")
HEX = re.compile(
    rb"[0-9A-Fa-f]{32,}(?:" + BREAK + rb"[0-9A-Fa-f]{32,})*" + BREAK + rb"[0-9A-Fa-f]+"
    rb"|[0-9A-Fa-f]{8,}"
)
BASE64 = re.compile(
    rb"[A-Za-z0-9+/_-]{32,}(?:" + BREAK + rb"[A-Za-z0-9+/_-]{32,})*" + BREAK + rb"[A-Za-z0-9+/_-]+={0,2}"
    rb"|[A-Za-z0-9+/_-]{11,}"
)
WIDE = re.compile(rb"(?:[\t\n\r -~]\0{1,3}){7,}[\t\n\r -~]?")  # UTF-16 and UTF-32
LONG_TEXT = re.compile(rb"[\t\n\r -~]{32}")
READABLE = re.compile(rb"[\t\n\r -~]{8}|(?:[\t\n\r -~]\0{1,3}){7}")
PACKED = re.compile(rb"\x1f\x8b\x08[\0-\x1f](?s:.{4})[\0\2\4][\0-\x1f\xff]|\x78[\x01\x5e\x9c\xda]")
# Formats that hold text in a way this program does not undo.
CLOSED = {
    "PDF": rb"%PDF-[0-9]\.[0-9]",
    "pg_dump custom format; use plain SQL": rb"PGDMP[\0-\x09]",
    "Parquet": rb"PAR1\x15",
    "bzip2": rb"BZh[1-9](?:1AY&SY|\x17rE8P\x90)",
    "xz": rb"\xfd7zXZ\0",
    "zstd": rb"\x28\xb5\x2f\xfd[\0\4\x20\x24\x40\x44\x60\x64\x80\x84\xa0\xa4\xc0\xc4\xe0\xe4]",
    "lz4": rb"\x04\x22\x4d\x18[\x40-\x7f][\x40\x50\x60\x70]",
    "7-Zip": rb"7z\xbc\xaf\x27\x1c",
    "RAR": rb"Rar!\x1a\x07",
    "zip": rb"PK\x03\x04[\x0a-\x3f]\0",
}
CLOSED_START = re.compile(b"|".join(b"(%b)" % magic for magic in CLOSED.values()))
ESCAPE = re.compile(
    rb"%(?P<url>[0-9A-Fa-f]{2})"
    rb"|=(?P<mail>[0-9A-F]{2}|\r?\n)"
    rb"|\\(?P<string>u[0-9A-Fa-f]{4}|x[0-9A-Fa-f]{2}|[/\\nrt])"
    rb"|(?P<html>&(?:#[0-9]{1,7}|#[xX][0-9A-Fa-f]{1,6}|[A-Za-z]{2,8});)"
)
ESCAPE_NAMES = {"url": "URL-encoded", "mail": "quoted-printable", "string": "string-escaped", "html": "HTML-escaped"}
STRING_ESCAPES = {b"/": b"/", b"\\": b"\\", b"n": b"\n", b"r": b"\r", b"t": b"\t"}
BREAKS = b"\r\n\t >="
URL_SAFE = bytes.maketrans(b"-_", b"+/")
ALGORITHMS = ("md5", "sha1", "sha256", "sha512")


class Hit(NamedTuple):
    start: int
    end: int
    field: str
    form: str
    sure: bool


def decompress(data: bytes, start: int, limit: int) -> tuple[bytes, int, str]:
    """Undo gzip or zlib. Return what could be read, where it ends, and what was wrong."""
    parts: list[bytes] = []
    view, position, room = memoryview(data), start, limit
    while True:
        stream, size = zlib.decompressobj(zlib.MAX_WBITS | 32), 256
        while not stream.eof:
            chunk = view[position : position + size]
            if not chunk:
                return b"".join(parts), position, "compressed data is cut off"
            try:
                parts.append(stream.decompress(chunk, room + 1))
            except zlib.error:
                return b"".join(parts), position, "damaged compressed data"
            position, size = position + len(chunk), min(size * 2, 1 << 20)
            room -= len(parts[-1])
            if room < 0:
                return b"".join(parts), position, "too much"
        position -= len(stream.unused_data)
        if data[position : position + 2] != b"\x1f\x8b":  # else the next member of the same gzip file
            return b"".join(parts), position, ""


def unescape(match: re.Match[bytes]) -> bytes:
    kind, body = match.lastgroup, match[match.lastgroup or 0]
    if kind == "html":
        return html.unescape(body.decode("ascii")).encode("utf-8", "replace")
    if kind == "string":
        return STRING_ESCAPES.get(body) or chr(int(body[1:], 16)).encode("utf-8", "replace")
    return b"" if body.endswith(b"\n") else bytes([int(body, 16)])


class Finder:
    def __init__(self, person: dict[str, str]):
        self.start_file()
        email, name, phone = person["email"], person["name"], person["phone"]
        first, last = name.split()
        digits = re.sub(r"\D", "", phone)
        national = digits[1:]
        area, exchange, line = national[:3], national[3:6], national[6:]
        gap = rb"[\s().+_/-]{0,3}"
        self.email = email
        dialled = gap.join(b"%c" % digit for digit in national.encode())
        self.plain = re.compile(
            b"(?P<email>" + re.escape(email[:SHORTEST].encode()) + b")"
            b"|(?P<name>" + first.encode() + rb"[\s+_.,-]{1,3}" + last.encode() + b")"
            b"|(?P<part>" + first.encode() + b"|" + last.encode() + b")"
            rb"|(?<![0-9])(?P<phone>(?:(?:00)?1" + gap + b")?" + dialled + rb")(?![0-9])",
            re.IGNORECASE,
        )
        inputs = {
            "email": [email, email.split("@")[0]],
            "name": [name, first, last, first + last, f"{last} {first}", f"{last}, {first}"],
            "phone": [
                phone,
                "+" + digits,
                digits,
                national,
                "00" + digits,
                f"{area}-{exchange}-{line}",
                f"({area}) {exchange}-{line}",
            ],
        }
        self.digests: dict[str, tuple[str, str, str]] = {}
        for field, texts in inputs.items():
            for text in {case for t in texts for case in (t, t.lower(), t.upper())}:
                for algorithm in ALGORITHMS:
                    digest = hashlib.new(algorithm, text.encode(), usedforsecurity=False).hexdigest()
                    self.digests[digest[:8]] = (digest, field, algorithm.upper().replace("SHA", "SHA-"))

    def start_file(self) -> None:
        self.room = LIMIT
        self.problems: set[str] = set()

    def unpack(self, data: bytes, start: int, limit: int) -> tuple[bytes, int, str]:
        """Decompress within what is left of the budget of this file."""
        plain, end, problem = decompress(data, start, min(limit, self.room))
        if problem == "too much":
            problem = f"unpacks to more than {(LIMIT if limit >= self.room else limit) >> 20} MiB"
        self.room = max(0, self.room - len(plain))
        return plain, end, problem

    def find(self, data: bytes, depth: int = 0, places: list[int] | None = None) -> Iterator[Hit]:
        """Find all copies. With places, only decode what touches one of these positions."""
        escaped = list(self.find_escaped(data, depth))
        escapes = {edge for hit in escaped for edge in (hit.start, hit.end)}
        starts = set()
        for hit in chain(self.find_plain(data), self.find_hex(data, depth, places)):
            starts.add(hit.start)
            # "ann.lee%40example.com" is one escaped address, not also one that was cut short at the "%"
            if hit.form not in (CUT, CHANGED, PART) or escapes.isdisjoint(range(hit.start - 8, hit.end + 9)):
                yield hit
        yield from self.find_base64(data, depth, places)
        yield from self.find_wide(data, depth, places)
        yield from self.find_packed(data, depth)
        for hit in escaped:
            # One byte long: it stands right behind an escape. Leave it out if it was visible without that.
            if hit.end - hit.start > 1 or starts.isdisjoint(range(hit.start - 5, hit.start + 1)):
                yield hit

    @staticmethod
    def touches(match: re.Match[bytes], places: list[int] | None) -> bool:
        if places is None:
            return True
        index = bisect_left(places, match.start() - 1)
        return index < len(places) and places[index] <= match.end()

    def find_plain(self, data: bytes) -> Iterator[Hit]:
        for match in self.plain.finditer(data):
            field = str(match.lastgroup)
            if field == "email":  # the pattern is only its first part; see how much more is there
                text = data[match.start() : match.start() + len(self.email) + 1].decode("latin-1").lower()
                size = common(text, self.email)
                end = match.start() + size
                whole = size == len(self.email)
                changed = not whole and text[size : size + 1].isalnum()  # "ann.lee2" or "annlee"
                form = "as written" if whole else CHANGED if changed else CUT
                yield Hit(match.start(), end, field, form, not changed or size > SHORTEST)
            elif field == "part":
                yield Hit(*match.span(), "name", PART, True)
            else:
                yield Hit(*match.span(), field, "as written", True)

    def find_digest(self, text: str, span: tuple[int, int], step: int = 1) -> Iterator[Hit]:
        """Look for a hash in hex digits. Behind other digits it needs at least 12 of its own."""
        for start in range(0, max(1, len(text) - 11), step):
            if text[start : start + 8] not in self.digests:
                continue
            digest, field, algorithm = self.digests[text[start : start + 8]]
            size = common(text[start : start + len(digest)], digest)
            if size == len(digest):
                yield Hit(*span, field, f"{algorithm} hash", True)
            elif size >= 12 or size == len(text):
                yield Hit(*span, field, f"{algorithm} hash, first {size} digits", size >= 12)

    def find_hex(self, data: bytes, depth: int, places: list[int] | None) -> Iterator[Hit]:
        for match in HEX.finditer(data):
            if not self.touches(match, places):
                continue
            token = match[0].translate(None, BREAKS)
            hits: list[Hit] = []
            for line in HEX_LINE.finditer(data, *match.span()):
                hits += self.find_digest(line[0].decode().lower(), line.span())
            yield from hits or self.find_digest(token.decode().lower(), match.span())
            if len(token) >= 2 * SHORTEST:
                for skip in (0, 1):
                    even = token[skip : len(token) - (len(token) - skip) % 2]
                    yield from self.inside(binascii.unhexlify(even), "hex", match.span(), depth)

    def find_base64(self, data: bytes, depth: int, places: list[int] | None) -> Iterator[Hit]:
        for match in BASE64.finditer(data):
            if not self.touches(match, places):
                continue
            token = match[0].translate(URL_SAFE, BREAKS)
            for skip in range(4):  # any text can be attached to the front, for example a path
                part = token[skip:]
                part = part[:-1] if len(part) % 4 == 1 else part
                decoded = binascii.a2b_base64(part + b"=" * (-len(part) % 4))
                for hit in self.find_digest(decoded.hex(), match.span(), 6):
                    yield hit._replace(form="Base64 of " + hit.form)
                yield from self.inside(decoded, "Base64", match.span(), depth)

    def find_wide(self, data: bytes, depth: int, places: list[int] | None) -> Iterator[Hit]:
        for match in WIDE.finditer(data):
            if self.touches(match, places):
                yield from self.inside(match[0].replace(b"\0", b""), "UTF-16", match.span(), depth)

    def find_packed(self, data: bytes, depth: int) -> Iterator[Hit]:
        end = 0
        for match in PACKED.finditer(data):
            if match.start() < end:
                continue  # inside the piece before
            plain, stop, problem = self.unpack(data, match.start(), INNER_LIMIT)
            is_gzip = match[0][0] == 0x1F
            if not is_gzip and problem and not LONG_TEXT.search(plain):
                continue  # two bytes that happen to look like the start of zlib data
            if problem:
                self.problems.add(problem)
            end = stop
            yield from self.inside(plain, "compressed", (match.start(), stop), depth)

    def inside(self, decoded: bytes, name: str, span: tuple[int, int], depth: int) -> Iterator[Hit]:
        """Look into decoded data, unless it is only noise."""
        closed = CLOSED_START.search(decoded)
        if closed:
            self.problems.add(f"holds {list(CLOSED)[(closed.lastindex or 1) - 1]} data inside {name}")
        if not READABLE.search(decoded) and not PACKED.search(decoded):
            return
        if depth == MAX_DEPTH:
            self.problems.add(TOO_DEEP)
        else:
            for hit in self.find(decoded, depth + 1):
                yield Hit(*span, hit.field, wrap(name, hit.form), hit.sure)

    def find_escaped(self, data: bytes, depth: int) -> Iterator[Hit]:
        window: list[re.Match[bytes]] = []
        for match in ESCAPE.finditer(data):
            if match.lastgroup == "html" and unescape(match) == match[0]:
                continue  # "&xq;" is not an HTML name
            if window and match.start() - window[-1].end() > 2 * WINDOW:
                yield from self.find_in_window(data, window, depth)
                window = []
            window.append(match)
            if len(window) == MAX_ESCAPES:
                yield from self.find_in_window(data, window, depth)
                window = []
        if window:
            yield from self.find_in_window(data, window, depth)

    def find_in_window(self, data: bytes, escapes: list[re.Match[bytes]], depth: int) -> Iterator[Hit]:
        """Undo the escapes of one stretch and keep what is only visible because of that."""
        if depth == MAX_DEPTH:
            if any(match.lastgroup != "mail" for match in escapes):  # "a=AB" looks like one by chance
                self.problems.add(TOO_DEEP)
            return
        position = max(0, escapes[0].start() - WINDOW)
        parts, places, size = [], [], 0
        for match in escapes:
            before, char = data[position : match.start()], unescape(match)
            size += len(before)
            places.append(size)
            size += len(char)
            parts += [before, char]
            position = match.end()
        parts.append(data[position : position + WINDOW])
        for hit in self.find(b"".join(parts), depth + 1, places):
            first = bisect_left(places, hit.start)
            if first < len(places) and places[first] < hit.end:
                escape = escapes[first]
                form = wrap(ESCAPE_NAMES[str(escape.lastgroup)], hit.form)
                yield Hit(escape.start(), escape.end(), hit.field, form, hit.sure)
            elif first and places[first - 1] == hit.start - 1:  # "%20" hid where a number starts
                end = escapes[first - 1].end()
                yield Hit(end, end + 1, hit.field, hit.form, hit.sure)


def common(left: str, right: str) -> int:
    size = 0
    for a, b in zip(left, right, strict=False):
        if a != b:
            break
        size += 1
    return size


def wrap(outer: str, inner: str) -> str:
    if outer == inner:
        return f"{outer} twice"
    return outer if inner == "as written" else f"{outer}, {inner}"
