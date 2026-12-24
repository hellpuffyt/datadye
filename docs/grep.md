# Why not grep?

For plain copies, `grep` with a unique address is enough. This compares both on the kinds of copy that datadye's own
tests plant, on two kinds that favour a list, and on random mixtures, also with text attached to the front. We chose
the kinds and the encoders, so the totals show which forms differ, not how often they occur in real systems.

`grep` gets a careful list of ready-made variants: each value and its parts plain, URL-encoded once and twice, escaped,
in hex, in Base64 at all three positions, and hashed with four algorithms, also shortened. Case is ignored.

```console
$ python tools/compare_grep.py
planted copy              grep  datadye
plain                     yes   yes
upper case                yes   yes
name                      yes   yes
form                      yes   yes
surname                   yes   yes
phone                     yes   yes
phone in a form           yes   yes
phone 00                  yes   yes
name in a path            yes   yes
phone digits              yes   yes
phone national            yes   yes
cut                       yes   yes
local part                yes   yes
url                       yes   yes
url twice                 yes   yes
html                      yes   yes
html hex                  -     yes
json                      yes   yes
mail in JSON twice        yes   yes
mail base64               -     yes
mail quoted               yes   yes
hex                       yes   yes
hex odd                   yes   yes
gzip in Base64            -     yes
zlib in hex               -     yes
url in Base64             yes   yes
sha256                    yes   yes
sha256 upper              yes   yes
sha256 Base64             yes   yes
sha256 cut                yes   yes
md5 upper-case text       yes   yes
sha1 phone                yes   yes
sha512 surname            yes   yes
found                     29    33 of 33

copies that a list finds and datadye does not
Base64 in lower case      yes   -
phone in other digits     yes   -
found                     2     0 of 2

random encoders           grep  datadye   of 300 samples each
           1 encoder      250   300
           2 encoders     136   300
           3 encoders     88    300
GET /api/  1 encoder      250   300
GET /api/  2 encoders     136   300
GET /api/  3 encoders     88    300
session-   1 encoder      250   300
session-   2 encoders     136   300
session-   3 encoders     88    300

The list for grep has 223 lines.
```

A list finds some copies that datadye misses, as the second table shows. `zgrep` also opens `.gz` files. Neither
opens `.zip` or `.xlsx` files, names the table, says which form a copy has, tells expected places from others, reports
what it could not read, or fails when the person is missing.
