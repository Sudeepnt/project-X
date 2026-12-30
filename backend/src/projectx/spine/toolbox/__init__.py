"""The toolbox: the everyday tools a business otherwise looks for in a browser, built in.

Join and split PDFs, change a Word file into a PDF, shrink a picture, read any file as text, make a QR code, turn a
spreadsheet into CSV, cut a video. One list of functions (`registry.py`) serves three callers the same way:

- a person, on the Toolbox page;
- the AI, which is given each function's name, what it does and what it takes (`ai.py`), and calls the function
  instead of trying to do the work in its head;
- our own code, wherever a department needs a file read or changed (`service.run_now`).

Nothing here is written from scratch. Each function is a few lines over an open-source library or program that many
people already rely on (`engines.py` names each one, who makes it and its licence). Where a good library written in
Rust exists it is used, because it does the same work on less machine.

Files from outside are not trusted. A function that opens a file runs in a process of its own (`runner.py`,
`child.py`): no secrets, no database, limits on time, memory and size, and no way out to the network where the machine
allows that to be switched off. If it dies, the product does not.

What a function does is fixed by its key, its version and its inputs, not by what is behind it. So the engine behind
one can be replaced, by a faster library or by a small program in another language, without anything that calls it
changing (`Tool.engine`, and "A function in another language" in docs/TOOLBOX.md).
"""
