# datadye

Your tests sign up a user, and nobody can say in which logs, tables, exports and mails that user's
data ends up.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/leaks-dark.png">
  <img src="docs/images/leaks-light.png" width="720" alt="datadye find lists five copies that are not expected: the email URL-encoded and in Base64 in app.log, in hex in the jobs table of dump.sql, as a SHA-256 hash in partners.csv, and the phone number in a compressed log. The copies in the users table and in the mail are listed as expected.">
</picture>

datadye invents a person for your tests. Afterwards it finds every copy of that person in the files you
give it, also when the copy is encoded, hashed, compressed or cut short. It knows what it looks for, so it
does not guess like a scanner that searches for anything shaped like an email address.

It only reads files. It sends nothing over the network, and it refuses to search for a real person.

## Install

You need Python 3.10 or later on macOS or Linux. There are no other dependencies. The package is not
on PyPI.

```sh
git clone https://github.com/hellpuffyt/datadye.git
cd datadye
python3 -m venv .venv
. .venv/bin/activate
pip install .
```

## 60-second example

`examples/shop.py` is a small shop that leaks. It signs the person up and leaves a log, a database dump,
an export and a mail in `out/`:

```sh
datadye new > person.json
python examples/shop.py person.json out
datadye find person.json out --expect out/dump.sql:users --expect 'out/mail/*'
```

That prints the picture above. `--expect` says where the person belongs. Run the repaired shop, and only
those places are left:

```sh
python examples/shop.py person.json out --fixed
datadye find person.json out --expect out/dump.sql:users --expect 'out/mail/*'
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/repaired-dark.png">
  <img src="docs/images/repaired-light.png" width="720" alt="After the repair, datadye lists only the expected copies in the users table and in the mail, and ends with: 5 files searched, no unexpected copy found.">
</picture>

`--expect` also works the other way round. If the person is not in that place, the run fails, because then
the tests probably never used the person and a clean result would mean nothing:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/missing-dark.png">
  <img src="docs/images/missing-light.png" width="618" alt="datadye prints: expected, but the person is not there: out/dump.sql:users. 1 file searched: not a clean result, because this person is nowhere.">
</picture>

## In your own tests

1. Run `datadye new > person.json` before the tests, and let them sign up with the `name`, `email` and
   `phone` from that file.
2. After the tests, collect the logs, a plain SQL dump, exports and caught mail in one directory.
3. Run `datadye find`, with one `--expect` for each place where the person belongs. Include at least one such
   place, for example the dump with the users table: a person found nowhere is never a clean result.

| Option | Meaning |
|---|---|
| `--expect PLACE` | The person belongs here. A place is written as in the output, without the line: `out/app.log`, `out/dump.sql:users`, `out/export.xlsx!xl/sharedStrings.xml`. `*` stands for anything. Any part of the person is enough, for example only the last name. |
| `--skip PATH` | Do not search these files. `*` stands for anything. The number of skipped files is printed. |
| `--json` | Print one JSON object, with the same sections and `exit_code`. |

| Exit code | Meaning |
|---|---|
| 0 | The person was found, and only where expected. |
| 1 | At least one unexpected copy. |
| 2 | No unexpected copy, but this is not a clean result: something could not be read, an expected copy is missing, or the person is nowhere. Also wrong arguments. |

## How it works

A list of encoded forms to search for stops working when encodings are wrapped in each other or compressed. So
datadye decodes instead. It undoes the encodings in the table below, looks at the result, and repeats that up to eight
levels deep. If there is more, it says so and ends with exit code 2. Base64 and hex can be broken into lines of 32 or
more characters. Other encodings and layouts are missed without a word; [docs/limits.md](docs/limits.md) lists those we know.

| Copy | What is found |
|---|---|
| Plain | Any letter case; phone numbers in the usual spellings; the first or last name alone |
| Encoded | URL encoding, Base64 and Base64url, hex, HTML and string escapes, quoted-printable, UTF-16 and UTF-32, gzip or zlib data inside other data. Text attached to the front, such as a URL path, does not matter. |
| Hashed | MD5, SHA-1, SHA-256 and SHA-512 of the usual spellings, in hex or Base64, without a salt |
| Cut short or changed | The first 8 or more characters of the address, also with other text behind them, as in a user name made from it; the first 12 or more digits of a hash. 8 to 11 digits, or 8 characters with other text behind them, are listed as "too short to be sure" and do not fail the run. |
| Files | Text, SQLite files, `.gz`, zlib files, and `.zip` with everything based on it, such as `.xlsx` and `.docx`. Names of files, folders and archive members are searched too. |

In plain SQL dumps it names the table. This was checked with dumps written by `pg_dump` 17 and the `sqlite3`
command. Dumps from `mysqldump` use the same `INSERT INTO` lines, but none was tried.

The invented names are nonsense words, the address is at `example.com`, and the phone number is from the
555-01xx range that is set aside for fiction. Everything follows from the `seed` in the file, so datadye notices when
somebody puts in other data.

## What it does not do

- **A clean result covers only the files you gave it and what your tests did.** It says nothing about
  systems you did not collect.
- **It does not find salted or keyed hashes, encrypted data, or masked values** such as `t***@example.com`
  or the last four digits.
- **It does not look into PDF, Parquet, tar, bzip2, xz, zstd or `pg_dump -Fc` files.** It lists them as "not
  searched" and ends with exit code 2, until you unpack or `--skip` them. It cannot recognise every closed
  format, and it does not read text in pictures.
- **It is not fast.** It read about 1 MB per second in one measurement on a busy laptop, and it holds each file in memory.
- **It does not watch browser traffic.** See the next section.

[docs/limits.md](docs/limits.md) has the details.

## Comparison with neighbours

Checked on 24 December 2026.

| Tool | What it does | Difference |
|---|---|---|
| `grep` | Finds a unique test address as written | Goes a long way, and `zgrep` opens `.gz` files too. With a careful list of 223 variants it found 29 of the 33 kinds of copy in our tests, but only 136 of 300 samples with two encodings inside each other. The list also finds some copies that datadye misses, such as Base64 in lower case. Neither names the table or notices that the person is missing. See [the measurement](docs/grep.md). |
| [privacy-flow-inspector](https://github.com/Sushant-Nemade/privacy-flow-inspector) | Finds a test person, also encoded and hashed, in recorded browser traffic (HAR files) | Use it for what the browser sends to others. It does not read server logs or database dumps. |
| [ErasureProof](https://github.com/Team-Chappal/erasureproof) | A prototype agent that runs an application's own account deletion, finds what is left and repairs the code | Shown on one application. datadye changes nothing and only searches the files you give it. |
| [weir](https://github.com/ralis-ai/weir) | Plants fake API keys in AI agents and follows them through traces and logs | About keys, and by its own description not about hashed or shortened values. |
| [dyetrace](https://github.com/beardthelion/dyetrace) | Plants marked strings in web inputs and looks for them in HTTP responses | A security test of responses, not of stored files. |
| [Hawk Eye](https://github.com/rohitcoder/hawk-eye) and other scanners | Find data of unknown people by its shape | Use one for real data. They cannot tell whose data it is, and a hash has no telling shape. |

Searching for hashed and layered copies of a known address is not a new idea: privacy researchers did it for
[email tracking](https://doi.org/10.1515/popets-2018-0006) in 2018.

## Tests

```sh
pip install -e '.[dev]'
pytest
```

The tests plant copies with the encoders of Python's standard library, never with datadye's own code. Then
`tests/test_faults.py` breaks the program in 42 places, one at a time, and checks that the other tests
notice. CI runs them on Linux and macOS.

## Licence

[MIT](LICENSE)
