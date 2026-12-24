"""Find one known person in bytes: as written, escaped, encoded, compressed, hashed or cut short.

Copies are found by decoding what is in the file and looking again, not by searching for a list of
encoded values: a list fails when encodings are wrapped in each other, compressed or broken across lines.
"""

import binascii
import hashlib
import html
import re
import zlib
from bisect import bisect_right
from collections.abc import Iterator
from typing import NamedTuple

# shortcut: a file is read whole; read in overlapping blocks when people have larger files than this.
LIMIT = 512 * 1024 * 1024
INNER_LIMIT = 16 * 1024 * 1024  # for compressed data inside another encoding
MAX_DEPTH = 4  # nested encodings, for example hex of gzip of JSON of URL-encoded text
SHORTEST = 8  # a cut value counts from here on
CUT, PART = "cut short", "first or last name only"
WINDOW = 4096  # bytes read around an escape sequence

HEX = re.compile(rb"[0-9A-Fa-f]{8,}")
BASE64 = re.compile(rb"(?:[A-Za-z0-9+/]{60,76}\r?\n)+[A-Za-z0-9+/]+={0,2}|[A-Za-z0-9+/_-]{11,}")
ESCAPE = re.compile(
    rb"%(?P<url>[0-9A-Fa-f]{2})"
    rb"|=(?P<mail>[0-9A-F]{2}|\r?\n)"
    rb"|\\(?P<string>u[0-9A-Fa-f]{4}|x[0-9A-Fa-f]{2}|[/\\nrt])"
    rb"|(?P<html>&(?:#[0-9]{1,7}|#[xX][0-9A-Fa-f]{1,6}|[A-Za-z]{2,8});)"
)
ESCAPE_NAMES = {"url": "URL-encoded", "mail": "quoted-printable", "string": "string-escaped", "html": "HTML-escaped"}
STRING_ESCAPES = {b"/": b"/", b"\\": b"\\", b"n": b"\n", b"r": b"\r", b"t": b"\t"}
URL_SAFE = bytes.maketrans(b"-_", b"+/")
ALGORITHMS = ("md5", "sha1", "sha256", "sha512")


class Hit(NamedTuple):
    start: int
    end: int
    field: str
    form: str
    sure: bool


def decompress(data: bytes, limit: int) -> tuple[bytes, str]:
    """Undo gzip or zlib. Return what could be read, and what was wrong if that is not everything."""
    parts, room = [], limit
    while data:
        stream = zlib.decompressobj(zlib.MAX_WBITS | 32)
        try:
            parts.append(stream.decompress(data, room))
        except zlib.error:
            return b"".join(parts), "damaged compressed data"
        room -= len(parts[-1])
        if not stream.eof:
            return b"".join(parts), "compressed data is cut off" if room else f"only the first {limit >> 20} MiB"
        data = stream.unused_data.lstrip(b"\0")
        if data and not room:
            return b"".join(parts), f"only the first {limit >> 20} MiB"
    return b"".join(parts), ""


def unescape(match: re.Match[bytes]) -> bytes:
    kind, body = match.lastgroup, match[match.lastgroup or 0]
    if kind == "html":
        return html.unescape(body.decode("ascii")).encode("utf-8", "replace")
    if kind == "string":
        return STRING_ESCAPES.get(body) or chr(int(body[1:], 16)).encode("utf-8", "replace")
    return b"" if body.endswith(b"\n") else bytes([int(body, 16)])


class Finder:
    def __init__(self, person: dict[str, str]):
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

    def find(self, data: bytes, depth: int = 0) -> Iterator[Hit]:
        escaped = list(self.find_escaped(data, depth)) if depth < MAX_DEPTH else []
        escapes = {edge for hit in escaped for edge in (hit.start, hit.end)}
        for hit in self.find_plain(data):
            # "ann.lee%40example.com" is one escaped address, not also one that was cut short at the "%"
            if hit.form not in (CUT, PART) or escapes.isdisjoint(range(hit.start - 8, hit.end + 9)):
                yield hit
        yield from self.find_hex(data, depth)
        yield from self.find_base64(data, depth)
        yield from escaped

    def find_plain(self, data: bytes) -> Iterator[Hit]:
        for match in self.plain.finditer(data):
            field = str(match.lastgroup)
            if field == "email":  # the pattern is only its first part; see how much more is there
                text = data[match.start() : match.start() + len(self.email) + 1].decode("latin-1").lower()
                size = common(text, self.email)
                end = match.start() + size
                whole = size == len(self.email)
                if whole or not text[size : size + 1].isalnum():  # else it is a longer, different word
                    yield Hit(match.start(), end, field, "as written" if whole else CUT, True)
            elif field == "part":
                yield Hit(*match.span(), "name", PART, True)
            else:
                yield Hit(*match.span(), field, "as written", True)

    def find_digest(self, text: str, start: int, end: int) -> Iterator[Hit]:
        digest, field, algorithm = self.digests.get(text[:8], ("", "", ""))
        size = common(text, digest)
        if digest and size == len(digest):
            yield Hit(start, end, field, f"{algorithm} hash", True)
        elif size >= 12 or (size >= 8 and size == len(text)):
            yield Hit(start, end, field, f"{algorithm} hash, first {size} digits", size >= 12)

    def find_hex(self, data: bytes, depth: int) -> Iterator[Hit]:
        for match in HEX.finditer(data):
            token = match[0]
            yield from self.find_digest(token.decode().lower(), *match.span())
            if len(token) >= 2 * SHORTEST and depth < MAX_DEPTH:
                for skip in (0, 1):
                    even = token[skip : len(token) - (len(token) - skip) % 2]
                    yield from self.inside(binascii.unhexlify(even), "hex", match.span(), depth)

    def find_base64(self, data: bytes, depth: int) -> Iterator[Hit]:
        for match in BASE64.finditer(data):
            token = match[0].translate(URL_SAFE, b"\r\n=")
            for skip in range(4):  # other text can be glued to the front
                part = token[skip:]
                part = part[:-1] if len(part) % 4 == 1 else part
                decoded = binascii.a2b_base64(part + b"=" * (-len(part) % 4))
                if not skip:
                    for hit in self.find_digest(decoded.hex(), *match.span()):
                        yield hit._replace(form="Base64 of " + hit.form)
                if depth < MAX_DEPTH:
                    yield from self.inside(decoded, "Base64", match.span(), depth)

    def inside(self, decoded: bytes, name: str, span: tuple[int, int], depth: int) -> Iterator[Hit]:
        """Look into a decoded token. Only text and compressed data can hold another encoding."""
        if decoded[:3] == b"\x1f\x8b\x08" or decoded[:2] in (b"\x78\x01", b"\x78\x5e", b"\x78\x9c", b"\x78\xda"):
            unpacked, _ = decompress(decoded, INNER_LIMIT)
            if unpacked:
                decoded, name = unpacked, f"{name} of compressed data"
        hits = self.find(decoded, depth + 1) if is_text(decoded) else self.find_plain(decoded)
        for hit in hits:
            yield Hit(*span, hit.field, wrap(name, hit.form), hit.sure)

    def find_escaped(self, data: bytes, depth: int) -> Iterator[Hit]:
        window: list[re.Match[bytes]] = []
        for match in ESCAPE.finditer(data):
            if window and match.start() - window[-1].end() > 2 * WINDOW:
                yield from self.find_in_window(data, window, depth)
                window = []
            window.append(match)
        if window:
            yield from self.find_in_window(data, window, depth)

    def find_in_window(self, data: bytes, escapes: list[re.Match[bytes]], depth: int) -> Iterator[Hit]:
        """Undo the escapes of one stretch and keep what is only visible because of that."""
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
        for hit in self.find(b"".join(parts), depth + 1):
            first = bisect_right(places, hit.start - 1)
            if first < len(places) and places[first] < hit.end:
                escape = escapes[first]
                form = wrap(ESCAPE_NAMES[str(escape.lastgroup)], hit.form)
                yield Hit(escape.start(), escape.end(), hit.field, form, hit.sure)


def common(left: str, right: str) -> int:
    size = 0
    for a, b in zip(left, right, strict=False):
        if a != b:
            break
        size += 1
    return size


def is_text(data: bytes) -> bool:
    try:
        data.decode()
    except UnicodeDecodeError as error:
        return error.start >= len(data) - 3  # a token can end in the middle of a character
    return True


def wrap(outer: str, inner: str) -> str:
    if outer == inner:
        return f"{outer} twice"
    return outer if inner == "as written" else f"{outer}, {inner}"
