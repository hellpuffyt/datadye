"""A small shop that keeps more about its customers than it means to. It uses only Python's standard library.

python examples/shop.py person.json out            # signs the person up and leaves files in out/
python examples/shop.py person.json out --fixed    # the same shop after the repairs
"""

import base64
import csv
import gzip
import hashlib
import json
import logging
import sqlite3
import sys
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlencode


def sign_up(person: dict[str, str], out: Path, fixed: bool) -> None:
    log = logging.getLogger("shop")
    log.setLevel(logging.INFO)
    handler = logging.FileHandler(out / "app.log", mode="w")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)

    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT, phone TEXT)")
    db.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, kind TEXT, payload BLOB)")
    user = db.execute(
        "INSERT INTO users (name, email, phone) VALUES (:name, :email, :phone)",
        {key: person[key] for key in ("name", "email", "phone")},
    ).lastrowid

    query = {"step": 2} if fixed else {"step": 2, "email": person["email"]}
    log.info("GET /welcome?%s 200", urlencode(query))

    session = {"user": user} if fixed else {"user": user, "email": person["email"]}
    log.info("session=%s", base64.urlsafe_b64encode(json.dumps(session).encode()).decode().rstrip("="))

    job = json.dumps({"user": user} if fixed else {"user": user, "to": person["email"]})
    db.execute("INSERT INTO jobs (kind, payload) VALUES ('welcome', ?)", (job.encode(),))
    (out / "dump.sql").write_text("\n".join(db.iterdump()) + "\n")

    mail = EmailMessage()
    mail["From"], mail["To"], mail["Subject"] = "shop@example.org", person["email"], "Welcome"
    mail.set_content(f"Hello {person['name']}, thank you for joining.\n", cte="base64")
    (out / "mail").mkdir(exist_ok=True)
    (out / "mail" / "welcome.eml").write_bytes(mail.as_bytes())

    with (out / "partners.csv").open("w", newline="") as file:
        customer = user if fixed else hashlib.sha256(person["email"].encode()).hexdigest()
        csv.writer(file).writerows([["customer", "city"], [customer, "Springfield"]])

    phone = "[hidden]" if fixed else person["phone"].replace("+1 ", "").replace(" ", "-")
    with gzip.open(out / "sms.log.1.gz", "wt") as old_log:
        old_log.write(f"sms sent to {phone}\n")


if __name__ == "__main__":
    folder = Path(sys.argv[2])
    folder.mkdir(exist_ok=True)
    sign_up(json.loads(Path(sys.argv[1]).read_text()), folder, "--fixed" in sys.argv[3:])
