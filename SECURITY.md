# Security

## Reporting a problem

Use GitHub's private vulnerability reporting: the **Security** tab of this repository, then **Report a
vulnerability**. Please do not open a public issue for it. Only the latest version gets fixes.

What counts: any way in which a searched file can run code, change files, control your terminal, or get around the
unpacking limit below; and any way to make datadye search for a real person.

## What to know

- It only reads the files you name. It sends nothing over the network.
- It prints file names, table names and the invented person's name. It never prints the text around a copy,
  because that can belong to other people. A table name is printed only if it has the form of one and stands in
  a complete `COPY` or `INSERT` line.
- Data is unpacked in memory only. Each file you give it has one budget of 512 MiB for everything unpacked from it,
  however deep it is nested. A small hostile file can use that budget up, and searching 512 MiB takes minutes.
  Set a time limit if you search files from strangers.
