# How the pictures were made

`tools/screenshots.py` runs the commands below in an empty directory and draws what they print. Nothing is
edited. The person is a new one each time.

```sh
pip install . pillow==12.0.0
python tools/screenshots.py
```

It needs macOS, because it uses the system font Menlo.

| Picture | Commands, after `datadye new > person.json` |
|---|---|
| `leaks-*.png`, `social-preview.png` (its first section) | `python examples/shop.py person.json out`, then `datadye find person.json out --expect out/dump.sql:users --expect 'out/mail/*'` |
| `repaired-*.png` | The same with `--fixed` after `out` in the first command |
| `missing-*.png` | `echo '-- the tests did not run' > out/dump.sql`, then `datadye find person.json out/dump.sql --expect out/dump.sql:users` |
