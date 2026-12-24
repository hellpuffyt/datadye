# Engineering journal

## The question first (24 December 2026)

Is there more to this than `grep` for a unique test address? We planted 23 copies of one invented person with
Python's own encoders and searched them in two ways, before writing the rest.

| | Found |
|---|---|
| A list of ready-made variants: plain, URL-encoded, HTML, Base64, hex, four hashes | 7 of 23 |
| Decoding and looking again | 23 of 23 |

In 20 MB of invented log lines with other people's addresses, tokens and hashes, the second way reported nothing.
The list missed Base64 inside JSON, wrapped mail, shortened values and nested encodings. So datadye decodes. A
stronger list, with Base64 at all three positions, is compared in [grep.md](grep.md).

## Decisions

- **The person follows from a seed.** This makes it possible to refuse everything else, so the tool cannot be
  used to look for a real person.
- **The name and the address share no word.** Otherwise each address would also count as a name.
- **`--expect` fails when the person is missing.** A search after tests that never ran would always be clean.
- **What cannot be read is an incomplete search**, not a clean one.
- **The text around a copy is never printed.** It can belong to others.

## Faults found while building

| Found by | Fault | Now |
|---|---|---|
| Reading the code, then a failing test | In `email=...&phone=...` the address pattern swallowed the phone number behind it, which was then missed | The pattern takes only the start of the address |
| 6,000 random chains of one to three encodings | 14 missed, nearly all mail with wrapped lines stored in JSON, because `\n` was not undone | One missed: the ambiguous case in [limits.md](limits.md) |
| Fault test | Nothing noticed when the person file itself was searched | A test for it |

## Checked

| System | Python | Result |
|---|---|---|
| macOS 27.0.1, Apple M5 | 3.10.21, 3.12.14, 3.14.7 | 99 passed |
| Debian-based container, Linux 6.8 | 3.12.16 | 99 passed |
| Alpine container, Linux 6.8 | 3.13.18 | 99 passed |

99 is 76 tests plus 23 deliberate faults, each noticed by the 76.

- `pg_dump` 17.11, plain and with `--inserts`: all planted copies were found, with the right table names. The
  `-Fc` dump was listed as not searched. This was done once by hand; the tests use a dump written in the test.
- 4,000 random inputs with the first bytes of known formats: no crash and no finding.
- 295 files of installed Python packages: no finding.
- Speed: 20 MB in 12.8 seconds with 200 MB of memory, on a laptop busy with other work.

Not checked: Windows, dumps written by a real `mysqldump`, logs of a real production system, and CI on GitHub.
