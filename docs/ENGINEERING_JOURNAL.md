# Engineering journal

## The question first (24 December 2026)

Is there more to this than `grep` for a unique test address? We planted 23 copies of one invented person with
Python's own encoders and searched them in two ways, before writing the rest.

| | Found |
|---|---|
| A list of ready-made variants: plain, URL-encoded, HTML, Base64, hex, four hashes | 7 of 23 |
| Decoding and looking again | 23 of 23 |

In 20 MB of invented log lines with other people's addresses, tokens and hashes, the second way reported nothing.
That list was too weak to be a fair opponent. A careful one with 223 lines, compared in [grep.md](grep.md), finds 29
of the 33 kinds in the finished tests. It misses gzip and zlib data, Base64 broken across lines, and text where every
character is escaped. With encodings inside each other it falls behind: 250 of 300 samples with one encoding, 136 with
two, 88 with three. datadye found all of them. So the case for this tool is nested data, archives, table names, and
the check that the person was there at all. It is not plain copies.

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

## Independent review

A reviewer who had not built it tried to break it and advised to fix these before publishing. Each reproduction is
now a test in `tests/test_review.py`; before the changes, 52 of its 73 cases failed.

| Finding | Now |
|---|---|
| Base64, compressed data and hashes were missed when a URL path or a word was attached to the front. The published random samples never had one | Found at any position. The samples now include prefixes |
| User names made from the address were dropped on purpose | Found |
| Limits inside encodings were silent, against our own rule | Eight levels instead of four, UTF-16 without a mark, zlib files and zip files behind a program are searched; the rest is reported |
| Names of files, folders and archive members were not searched | Searched |
| A person found nowhere gave exit code 0 | Exit code 2, and `person_found` in the JSON |
| A damaged LZMA member stopped the run with the exit code for "copy found" | Reported, and the search goes on |
| A text line could be printed as a table name | Only names in a complete statement, in the form of a name |
| Small files could cost much time or memory | One unpacking budget for each file, and escapes are undone in parts |

Two faults of the repair were found by running it on noise: `&xq;`, which is no HTML name, was "undone" again
and again until the depth limit, and gzip data made by macOS was taken for noise because of its system code.

## Checked

The last line of pytest on each system:

```text
macOS 27.0.1, Apple M5, Python 3.10.21     99 passed in 7.86s
macOS 27.0.1, Apple M5, Python 3.12.14     99 passed in 7.18s
macOS 27.0.1, Apple M5, Python 3.14.7      99 passed in 8.07s
macOS 27.0.1, Apple M5, Python 3.15.3      99 passed in 9.91s
Alpine container, Linux 6.8, Python 3.13.18            99 passed in 32.46s
Debian-based container, Linux 6.8, Python 3.12.16      99 passed in 16.44s
```

The Debian run was made before the last change to a comment in `scan.py` and a label in the tests, and was not repeated.

99 is 76 tests plus 23 deliberate faults, each noticed by the 76.

- `pg_dump` 17.11, plain and with `--inserts`: all planted copies were found, with the right table names. The
  `-Fc` dump was listed as not searched. This was done once by hand; the tests use a dump written in the test.
- `sqlite3` 3.54.0 `.dump`: the same, also for a value with a line break. Once by hand.
- 4,000 random inputs with the first bytes of known formats: no crash and no finding.
- 295 files of installed Python packages: no finding.
- Speed: 20 MB in 12.8 seconds with 200 MB of memory, on a laptop busy with other work.

Not checked: Windows, dumps written by a real `mysqldump`, logs of a real production system, and CI on GitHub.

## Licences

There are no runtime dependencies. Nothing below is part of the package.

| Used for | What | Licence, from the package's own metadata |
|---|---|---|
| Build | setuptools | MIT |
| Checks | pytest 9.0.3, mypy 1.19.1, ruff 0.14.10 | MIT |
| Pictures | Pillow 12.0.0 | MIT-CMU |

The pictures show text in Menlo, the font that comes with macOS. The font file is not in this repository.
