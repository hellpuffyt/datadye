"""Run datadye on the files of the example shop and draw its real output as PNG files.

pip install . pillow==12.0.0
python tools/screenshots.py            # macOS: uses the Menlo font that comes with the system

Every line in a picture is what the program printed in that run. The person is a new one each time.
"""

import os
import pty
import re
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"
FONT = "/System/Library/Fonts/Menlo.ttc"
THEMES = {
    "dark": {"": "#e6edf3", "back": "#0d1117", "31;1": "#ff7b72", "33;1": "#e3b341", "32": "#7ee787", "dim": "#9198a1"},
    "light": {
        "": "#1f2328",
        "back": "#ffffff",
        "31;1": "#cf222e",
        "33;1": "#7d4e00",
        "32": "#116329",
        "dim": "#59636e",
    },
}
FIND = "datadye find person.json out --expect out/dump.sql:users --expect 'out/mail/*'"


def run(command):
    """Run one command in a pseudo-terminal, so it prints in color. Return the prompt and the output."""
    chunks = []

    def read(fd):
        chunks.append(os.read(fd, 65536))
        return chunks[-1]

    pty.spawn(["sh", "-c", command], read)
    return [f"$ {command}", *b"".join(chunks).decode().replace("\r\n", "\n").rstrip("\n").split("\n")]


def draw(lines, target, theme, scale=2.0, social=False):
    colors = THEMES[theme]
    regular, bold = (ImageFont.truetype(FONT, 14 * scale, index=index) for index in (0, 1))
    advance, line_height, margin = regular.getlength("M"), 21 * scale, 20 * scale
    longest = max(len(re.sub(r"\x1b\[[\d;]*m", "", line)) for line in lines)
    size = (int(longest * advance + 2 * margin), int(len(lines) * line_height + 2 * margin))
    image = Image.new("RGB", (1280, 640) if social else size, colors["back"])
    pen = ImageDraw.Draw(image)
    left, y = margin, margin
    if social:
        pen.text((60, 50), "datadye", font=ImageFont.truetype(FONT, 84, index=1), fill=colors[""])
        subtitle = "Where does your test user's data end up?"
        pen.text((62, 162), subtitle, font=ImageFont.truetype(FONT, 34), fill=colors["dim"])
        left, y = 62, 250
    for line in lines:
        x, color = left, colors[""]
        for part in re.split(r"(\x1b\[[\d;]*m)", line):
            if part.startswith("\x1b"):
                color = colors[part[2:-1].removeprefix("0")]
            elif part:
                pen.text((x, y), part, font=bold if line.startswith("$ ") else regular, fill=color)
                x += len(part) * advance
        assert x <= image.width and y + line_height <= image.height, line
        y += line_height
    image.save(target, optimize=True)


with tempfile.TemporaryDirectory() as directory:
    os.chdir(directory)
    Path("examples").mkdir()
    shutil.copy(ROOT / "examples" / "shop.py", "examples")
    run("datadye new > person.json")
    leaks = [*run("python examples/shop.py person.json out")[:1], *run(FIND)]
    repaired = [*run("python examples/shop.py person.json out --fixed")[:1], *run(FIND)]
    Path("out/dump.sql").write_text("-- the tests did not run\n")
    missing = run("datadye find person.json out/dump.sql --expect out/dump.sql:users")
    os.chdir(ROOT)

IMAGES.mkdir(parents=True, exist_ok=True)
for name, lines in {"leaks": leaks, "repaired": repaired, "missing": missing}.items():
    for theme in THEMES:
        draw(lines, IMAGES / f"{name}-{theme}.png", theme)
    print("\n".join(re.sub(r"\x1b\[[\d;]*m", "", line) for line in lines), end="\n\n")
draw(leaks[2:9], IMAGES / "social-preview.png", "dark", scale=2.0, social=True)
