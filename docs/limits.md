# Limits

## Missed copies

| Not found | Why, and what to do |
|---|---|
| Salted or keyed hashes, bcrypt, encrypted data | They cannot be recognised without the key. |
| Masked values: `t***@example.com`, `***-0143` | Too little is left to be sure whose they are. |
| Fewer than 8 characters of the address, or fewer than 8 digits of a hash | The same. |
| Other hash algorithms, or a hash of a spelling that is not tried | datadye tries the value as given, in lower and in upper case, the part before the `@`, each name alone, and seven spellings of the phone number. |
| Data compressed without a gzip or zlib header, such as SAML redirects | It cannot be told apart from noise. |
| An `.xlsx` or other zip file inside a Base64 mail attachment | Only gzip and zlib are opened inside an encoding. Save attachments as files. |
| More than four encodings inside each other | A fixed limit. |
| More than the first 16 MiB of compressed data inside an encoding | A fixed limit. This one is not reported. |
| Text in pictures, unusual binary formats | Known closed formats are listed as "not searched"; an unknown one is searched as raw bytes. |
| UTF-16 text without a byte order mark | It is searched as raw bytes. |
| A copy where the encoding is ambiguous | In `a=48656c6c6f`, `=48` is also quoted-printable. If the same text also has a line wrapped in the middle of a copy, that copy can be missed. |

## SQLite files

A `.db` file is searched as raw bytes. The output names the file, not the table, and a long value that SQLite
splits over several pages can be missed. Rows that were deleted can still be in the file and are then reported.
Use `sqlite3 shop.db .dump > shop.sql` for table names and complete values.

## False alarms

- The name and address are random, so a match by chance is very unlikely. There are only 1,600 possible phone
  numbers, from the range for fiction. Other invented test data can contain the same one. If only the phone
  number is reported, make a new person and run again.
- If you use the same `person.json` again, old files still contain the person. Make a new one for each run.

## Places

- The table name comes from the last `COPY` or `INSERT` line before the copy. A text value that itself contains a
  line starting with `INSERT INTO` can shift it in dumps that keep line breaks inside values.
- `--expect` accepts every form in that place. If `users` may hold the address but not its hash, check that
  yourself.
- The line is where an encoded block starts, not where the copy is inside it.
- A line in a compressed file or archive member counts in the unpacked text.

## Size and speed

A file, or what it unpacks to, is read up to 512 MiB; more is reported as "not searched". One file of 20 MB with
log lines, JSON and Base64 took 12.8 seconds and 200 MB of memory on an Apple laptop that was also busy with
other work.

## Test accounts that need real mail

The address is always at `example.com`, which receives no mail. Catch outgoing mail in your test setup. Apps that
check the mail server of the domain will refuse this address.
