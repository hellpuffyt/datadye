"""Search the planted samples of the tests with grep and a list of ready-made variants, then with datadye.

pip install -e '.[dev]'
python tools/compare_grep.py
"""

import base64
import hashlib
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

from datadye.scan import Finder

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from test_find import COPIES, DIGITS, EMAIL, NAME, PERSON, PHONE


def variants():
    for value in (EMAIL, NAME, PHONE, DIGITS, DIGITS[1:]):
        raw = value.encode()
        yield from (value, urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value), raw.hex())
        yield from (hashlib.new(name, raw).hexdigest() for name in ("md5", "sha1", "sha256", "sha512"))
        for before in range(3):  # Base64 looks different at each of three positions; drop the unsure edges
            encoded = base64.b64encode(b"\0" * before + raw).decode().rstrip("=")
            yield encoded[(0, 2, 3)[before] : len(encoded) - 1]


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
