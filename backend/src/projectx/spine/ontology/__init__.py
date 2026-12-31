"""The business as objects, links, actions and functions, for programs outside this server.

Our own screens already read the business this way (`spine/twin`). This package is the same map with a door in it: the
address that the open-source Ontology SDK for TypeScript talks to. A program written with that SDK can ask for a
client, follow it to its deals and invoices, count and add up, run one of our built-in functions, or ask for an
invoice to be sent, and it is answered from the same tables and by the same rules as the screens.

- `names.py`: how our names are spelled for a program.
- `schema.py`: the types, their properties and links, made from the registry in `spine/twin/objects.py`, and cut down
  to what one person may see. Everything below works only on that cut-down map, so a property somebody may not see
  cannot be read, filtered on, sorted by or counted.
- `wire.py`: that map, written the way the SDK reads it.
- `sets.py`: a set of objects ("this client's unpaid invoices") as a condition for the database.
- `reads.py`: pages of objects, one object, counts and sums.
- `asks.py`: actions. Each one goes through the same function as the button on our own screen, so it meets the same
  checks, and what needs a person's yes becomes a card that waits for it.
- `functions.py`: the toolbox as functions.
- `keys.py`: a key for a program that runs somewhere else.
- `api.py`: the addresses.

What isn't supported is refused with a sentence saying so. It is never answered with a guess. docs/ONTOLOGY.md says how
to use it.
"""
