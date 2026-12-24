"""Search the planted samples of the tests with grep and a list of ready-made variants, then with datadye.

pip install -e '.[dev]'
python tools/compare_grep.py
"""

import base64
import gzip
import hashlib
import json
import quopri
import random
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

from datadye.scan import Finder

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from test_find import COPIES, DIGITS, EMAIL, NAME, PERSON, PHONE


def variants():
    """Everything a careful person can list without knowing what stands around the value."""
    area, exchange, line = DIGITS[1:4], DIGITS[4:7], DIGITS[7:]
    phones = [PHONE, DIGITS, DIGITS[1:], f"{area}-{exchange}-{line}", f"({area}) {exchange}-{line}"]
    for value in (EMAIL, EMAIL.split("@")[0], NAME, *NAME.split(), "+" + DIGITS, *phones):
        raw, quoted = value.encode(), urllib.parse.quote(value, safe="")
        yield from (value, quoted, urllib.parse.quote(quoted), urllib.parse.quote_plus(value), raw.hex())
        yield from (value.replace("@", "&#64;"), value.replace("@", "\\u0040"))
        for before in range(3):  # Base64 looks different at each of three positions; drop the unsure edges
            encoded = base64.b64encode(b"\0" * before + raw).decode().rstrip("=")
            yield encoded[(0, 2, 3)[before] : len(encoded) - 1]
        for text in (value, value.lower(), value.upper()):
            for name in ("md5", "sha1", "sha256", "sha512"):
                digest = hashlib.new(name, text.encode())
                yield digest.hexdigest()[:12]
                yield base64.b64encode(digest.digest()).decode().rstrip("=")[:-1]
    yield EMAIL[:8]


ENCODERS = {
    "JSON": lambda data: json.dumps({"id": 1, "body": data.decode()}).encode(),
    "URL": lambda data: urllib.parse.quote_from_bytes(data, safe="").encode(),
    "Base64": base64.b64encode,
    "mail Base64": base64.encodebytes,
    "mail quoted": quopri.encodestring,
    "hex": lambda data: data.hex().encode(),
    "gzip in Base64": lambda data: base64.b64encode(gzip.compress(data, mtime=0)),
}

# Copies that a list finds by chance or without looking at what stands around them
FOR_GREP = {
    "Base64 in lower case": base64.b64encode(EMAIL.encode()).lower(),
    "phone in other digits": f"id=77{DIGITS[1:]}99".encode(),
}


def compare(samples):
    """Return the names that grep finds, and the names that datadye is sure about."""
    with tempfile.TemporaryDirectory() as folder:
        patterns, data = Path(folder, "variants.txt"), Path(folder, "samples")
        patterns.write_text("\n".join(sorted(set(variants()))) + "\n")
        data.mkdir()
        for name, sample in samples.items():
            Path(data, name).write_bytes(sample)
        command = ["grep", "-a", "-i", "-r", "-l", "-F", "-f", patterns, data]
        lines = subprocess.run(command, capture_output=True, text=True).stdout.splitlines()
    finder = Finder(PERSON)
    return {Path(line).name for line in lines}, {
        name for name, sample in samples.items() if any(hit.sure for hit in finder.find(sample))
    }


def table(samples):
    grep, dye = compare(samples)
    for name in samples:
        print(f"{name:26}{'yes' if name in grep else '-':6}{'yes' if name in dye else '-'}")
    print(f"{'found':26}{len(grep):<6}{len(dye)} of {len(samples)}\n")


print(f"{'planted copy':26}{'grep':6}datadye")
table({name: data if isinstance(data, bytes) else data.encode() for name, (data, _, _) in COPIES.items()})
print("copies that a list finds and datadye does not")
table(FOR_GREP)
print(f"{'random encoders':26}{'grep':6}datadye   of 300 samples each")
for prefix in (b"", b"GET /api/", b"session-"):
    choose = random.Random(1)
    for count in (1, 2, 3):
        samples = {}
        for number in range(300):
            data = f"{'x' * choose.randrange(80)} {choose.choice([EMAIL, NAME, PHONE])} is the customer".encode()
            for _ in range(count):
                data = choose.choice(list(ENCODERS.values()))(data)
            samples[str(number)] = prefix + data
        grep, dye = compare(samples)
        print(f"{prefix.decode():11}{count} encoder{'s' if count > 1 else ' ':6}{len(grep):<6}{len(dye)}")
print(f"\nThe list for grep has {len(set(variants()))} lines.")
