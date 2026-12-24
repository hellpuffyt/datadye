# Limits

datadye should never sound clean when something was not searched. So there are two lists: what it reports, and
what it cannot notice.

## Reported as "not searched", with exit code 2

- PDF, Parquet, tar, bzip2, xz, zstd, lz4, 7-Zip, RAR and `pg_dump -Fc` files. Except for tar, also when they, or a
  zip file, are inside Base64 or hex, for example a mail attachment, or in the middle of another file. Unpack them first.
- Compressed data that is cut off or damaged. What can still be read is searched.
- More than eight encodings inside each other, more than five archives inside each other.
- More than 16 MiB from one piece of compressed data inside other data, or more than 512 MiB from one file.
- Files and folders that cannot be read, and links to folders.

## Missed without a word

| Not found | Why, and what to do |
|---|---|
| Salted or keyed hashes, bcrypt, encrypted data | They cannot be recognised without the key. |
| Masked values: `t***@example.com`, `***-0143` | Too little is left to be sure whose they are. |
| An address cut at the front, fewer than 8 characters of it, or fewer than 8 digits of a hash | The same. |
| Seven digits of the phone number, or the number inside a longer row of digits | Other numbers would match too. |
| Base64 whose letter case was changed | It cannot be decoded any more. A list for `grep -i` can find it. |
| Base64 or hex in lines of fewer than 32 characters, or with anything at the line breaks except up to 16 spaces, tabs or `>` at the start of a line | Only a value that fits in one line is found. |
| UTF-16 text that starts with a mark and has an odd number of other bytes in the middle, or stands behind other UTF-16 text in a gzip file | Everything behind that point is read one byte out of step. |
| Base32, Ascii85 and other encodings that the README does not name | Not undone. |
| Values split by markup, such as an address in two pieces of text in a `.docx` file or with a tag inside in HTML | Only the unbroken value is found. |
| Hashes stored as raw bytes, for example in a binary column of a SQLite file, and hashes written with colons or spaces | Only hex and Base64 are read. A SQL dump writes binary columns as hex. |
| Hex with spaces, as from `hexdump -C`; octal escapes; lists of byte numbers in JSON | Not undone. |
| Other hash algorithms, or a hash of a spelling that is not tried | datadye tries the value as given, in lower and in upper case, the part before the `@`, each name alone, and seven spellings of the phone number. |
| Data compressed without a gzip or zlib header, such as SAML redirects, or by zlib with a window smaller than the usual 32 KB | It cannot be told apart from noise, or only badly. |
| zlib data inside other data that is cut off within its first few words | The same. |
| Text in pictures; unusual binary formats; a tar archive in the middle of a file | Unknown formats are searched as raw bytes. |
| Bytes that a zip file counts as part of a member although no program unpacks them | Only a zip file made for this purpose has them. |
| The original file name stored inside a `.gz` file | Only the content and the present name are searched. |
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
  complete `INSERT INTO ... VALUES` line can shift it, in dumps that keep line breaks inside values.
- Tables whose names have spaces or letters outside ASCII are not named. The place is then the file alone.
- `--expect` is satisfied by any part of the person, for example the last name alone, and accepts every form in
  that place. If `users` may hold the address but not its hash, check that
  yourself.
- The line is where an encoded block starts, not where the copy is inside it. Lines of Base64 or hex that follow each
  other directly count as one block, also when each is a value of its own.
- A line in a compressed file or archive member counts in the unpacked text.

## Size and speed

A file is read up to 512 MiB, and everything unpacked from it shares one budget of the same size. One file of 5 MB with
log lines, JSON and Base64 took 5 seconds of processor time and 60 MB of memory on an Apple laptop that was very
busy with other work.

## Test accounts that need real mail

The address is always at `example.com`, which receives no mail. Catch outgoing mail in your test setup. Apps that
check the mail server of the domain will refuse this address.
