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

with tempfile.TemporaryDirectory() as folder:
    patterns = Path(folder, "variants.txt")
    patterns.write_text("\n".join(sorted(set(variants()))) + "\n")
    finder, sample, found = Finder(PERSON), Path(folder, "sample"), [0, 0]
    print(f"{'planted copy':22}{'grep':6}datadye")
    for name, (data, _, _) in COPIES.items():
        sample.write_bytes(data if isinstance(data, bytes) else data.encode())
        grep = subprocess.run(["grep", "-a", "-i", "-q", "-F", "-f", patterns, sample]).returncode == 0
        dye = any(finder.find(sample.read_bytes()))
        found[0] += grep
        found[1] += dye
        print(f"{name:22}{'yes' if grep else '-':6}{'yes' if dye else '-'}")
    print(f"{'found':22}{found[0]:<6}{found[1]} of {len(COPIES)}")

    print(f"\n{'random encoders':22}{'grep':6}datadye   of 300 samples each")
    choose = random.Random(1)
    for count in (1, 2, 3):
        found = [0, 0]
        for _ in range(300):
            data = f"{'x' * choose.randrange(80)} {choose.choice([EMAIL, NAME, PHONE])} is the customer".encode()
            for _ in range(count):
                data = choose.choice(list(ENCODERS.values()))(data)
            sample.write_bytes(data)
            found[0] += subprocess.run(["grep", "-a", "-i", "-q", "-F", "-f", patterns, sample]).returncode == 0
            found[1] += any(finder.find(data))
        print(f"{f'{count} inside each other' if count > 1 else 'one':22}{found[0]:<6}{found[1]}")
    print(f"\nThe list for grep has {len(set(variants()))} lines.")
