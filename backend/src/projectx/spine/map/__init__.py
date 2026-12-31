"""The business's own map: what this company works with that nobody else does, written down without a developer.

Every business has the built-in things (`spine/twin/objects.py`): clients, deals, invoices, posts. A law firm also has
cases and hearings, an agency briefs and review rounds. This package lets a business, or one of our people sitting with
them, add those: own kinds of things with their details, links to anything on the map, own details on built-in things,
and own actions. The built-in things themselves are never changed or taken away.

- `shape.py`: what a map is (one document), the names in it, and what one person sees of it (`seen_by`).
- `values.py`: the types a detail can have: checking a value, changing one type into another, reading it in a query.
- `changes.py`: two maps compared, in plain words, with how many records each change touches.
- `versions.py`: the one draft, publishing it as the next version, and going back.
- `records.py`: the things themselves, their links, and own details on built-in things.
- `acts.py`: own actions, and the card one becomes when it needs a yes.
- `starters.py`: ready-made pieces to start from.
- `api.py`: for the business (`/b/<id>/map`) and for our people (`/bench/map/<business>`), who see and change the map
  but never a record.

Two rules hold everywhere. Nothing is lost by editing: what is taken out is hidden, with its records, and can come back.
And what a person may not see isn't in the map they are given, so it can't be read, searched, counted or guessed at.
"""
