"""Where a business's files are kept, and removing all of them at once.

Every file the product stores for a business lives under one of `PREFIXES`, with the business's id in the path, so all
of a business's files can be found and removed together. A test fails if code stores a file anywhere else. The only
other files are the platform's own (`PLATFORM`): training sets for its own models, built from examples scrubbed of
names and numbers.

Removing a business's records is a separate step that is not built: books have to be kept for years and the ledger is
append-only, so how long each is kept is the owner's decision. `projectx purge-files` removes the files of a business
that is no longer active.
"""

from __future__ import annotations

import uuid

from projectx.services import Services

PREFIXES = (
    "{b}/",  # brand assets and the pictures and videos made for posts
    "audit/{b}/",  # audit bundles
    "backups/{b}/",  # the business's own backups
    "browser/{b}/",  # screenshots taken by the browser agent
    "documents/{b}/",  # filed documents
    "exports/{b}/",  # data exports for a person who asked for theirs
    "invoices/{b}/",  # each issued invoice as the PDF that was sent
    "toolbox/{b}/",  # what the built-in tools made; gone after a week
)
PLATFORM = ("own-models/",)


def prefixes(business_id: uuid.UUID) -> list[str]:
    return [p.format(b=business_id) for p in PREFIXES]


async def purge(services: Services, business_id: uuid.UUID) -> int:
    """Remove every file stored for this business. Returns how many files were removed."""
    removed = 0
    for prefix in prefixes(business_id):
        removed += await services.blobs.delete_prefix(prefix)
    return removed
