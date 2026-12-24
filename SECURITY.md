# Security

## Reporting a problem

Use GitHub's private vulnerability reporting: the **Security** tab of this repository, then **Report a
vulnerability**. Please do not open a public issue for it. Only the latest version gets fixes.

What counts: any way in which a searched file can run code, change files, control your terminal, or use far more
memory or time than its size explains; and any way to make datadye search for a real person.

## What to know

- It only reads the files you name. It sends nothing over the network.
- It prints file names, table names and the invented person's name. It never prints the text around a copy,
  because that can belong to other people.
- Archives are unpacked in memory only, up to 512 MiB for each file.
