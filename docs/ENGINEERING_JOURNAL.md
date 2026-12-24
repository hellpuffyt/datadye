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

A second look at the repaired version found one new mistake and several misses that were not written down:

| Finding | Now |
|---|---|
| In a file that contains a zip, text between, after or behind it was thrown away without a word, a mistake made by the first repair | All bytes outside the members are searched, with the archive comment |
| The same kind of mistake elsewhere, found while repairing it: text after gzip or zlib data was only reported, plain text after UTF-16 was missed, and a second zip or a PDF in the middle of a file was silent | Searched, or reported for formats that are not opened |
| Base64 and hex were missed in some line widths, indented or quoted | Found in lines of 32 or more characters. 13 layouts are tested, each at 150 positions |
| Other silent misses were not in the list | Added to [limits.md](limits.md) |

Before these changes, 21 of the 28 new cases failed.

## Checked

The last line of pytest on each system. The macOS runs use the code after both repairs, in a fresh clone. The Linux run
is from before the second repair and was not repeated. The machine was very busy, so the times say little:

```text
macOS 27.0.1, Apple M5, Python 3.10.21       234 passed in 45.50s
macOS 27.0.1, Apple M5, Python 3.12.14       234 passed in 29.76s
macOS 27.0.1, Apple M5, Python 3.14.7        234 passed in 28.81s
macOS 27.0.1, Apple M5, Python 3.15.3        234 passed in 37.25s
Alpine container, Linux 6.8, Python 3.13.18  201 passed in 625.22s (0:10:25), before the second repair
```

234 is 192 tests plus 42 deliberate faults. Each fault has to be noticed by the test that is named for it.

The checks by hand below are also from before the second repair, except where noted.

- `pg_dump` 17.11, plain and with `--column-inserts`: all planted copies were found, with the right table names. One
  copy stood behind a line of text that begins like an `INSERT`; it was listed under the file alone. The `-Fc` dump was
  listed as not searched. This was done by hand; the tests use a dump written in the test.
- `sqlite3` 3.54.0 `.dump`: all found, also in a value with a line break. By hand.
- 10 MB of invented log lines, 20 MB of random bytes and 12 MB of random Base64: no finding and no false "not
  searched".
- 3,000 random chains of one to four encodings with text in front: one missed, the ambiguous case in
  [limits.md](limits.md), and that run was reported as incomplete.
- After the second repair: zip files written by `zip`, also stored and encrypted, and by `ditto` on macOS gave no copy
  twice and no false "not searched". 20 MB of random bytes and 6 MB of random data as indented Base64 gave no finding
  and no "not searched". Files made only of Base64 or hex lines took 1.4 to 2.4 times as long as before, mixed logs 1.2 times.
- Speed: 5 MB of log lines in 5.0 seconds of processor time with 60 MB of memory, on a very busy laptop.

Not checked: Windows, dumps written by a real `mysqldump`, logs of a real production system, and CI on GitHub.

## Licences

There are no runtime dependencies. Nothing below is part of the package.

| Used for | What | Licence, from the package's own metadata |
|---|---|---|
| Build | setuptools | MIT |
| Checks | pytest 9.0.3, mypy 1.19.1, ruff 0.14.10 | MIT |
| Pictures | Pillow 12.0.0 | MIT-CMU |

The pictures show text in Menlo, the font that comes with macOS. The font file is not in this repository.
