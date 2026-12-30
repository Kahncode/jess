"""
Readers (features §5b, tech §2.9, D149, D188): scripts of the library that Jess writes for files of a kind it can't read.

- `kinds`: which kind a file is, by its first bytes and its name, and the name of its reader, which says both.
- `reading`: a file of an unknown kind, read by the reader there is, or by one written for it.
- `running`: a reader on one file, in the sandbox without network. `writing`: the run that writes one, which gets how the
  file is built and never what it says.
"""
