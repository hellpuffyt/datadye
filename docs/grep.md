# Why not grep?

If your app only writes plain copies, `grep` for a unique address is enough. This compares both on the kinds of
copy that datadye's own tests plant. We chose the kinds, so the totals show which forms differ, not how
often they occur in real systems.

`grep` gets a list of ready-made variants: each value plain, URL-encoded, in hex, in Base64 at all three
positions, and hashed with four algorithms, ignoring case.

```console
$ python tools/compare_grep.py
planted copy          grep  datadye
plain                 yes   yes
upper case            yes   yes
name                  yes   yes
form                  yes   yes
surname               -     yes
phone                 yes   yes
phone in a form       yes   yes
phone 00              yes   yes
name in a path        yes   yes
phone digits          yes   yes
phone national        -     yes
cut                   -     yes
local part            -     yes
url                   yes   yes
url twice             -     yes
html                  -     yes
html hex              -     yes
json                  -     yes
mail in JSON          -     yes
mail base64           -     yes
mail quoted           -     yes
hex                   yes   yes
hex odd               yes   yes
gzip in Base64        -     yes
zlib in hex           -     yes
url in Base64         -     yes
sha256                yes   yes
sha256 upper          yes   yes
sha256 Base64         -     yes
sha256 cut            -     yes
md5 upper-case text   -     yes
sha1 phone            -     yes
sha512 surname        -     yes
found                 14    33 of 33
```
