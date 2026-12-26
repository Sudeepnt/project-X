"""One key per use, made from the platform's secret, so the secret can be changed without breaking what is out there.

* ``signing(settings, use)`` signs something new: a link, a form, a sign-in's CSRF token.
* ``checking(settings, use)`` is every key a signature may have been made with: today's first, then the ones made from
  the secrets in ``PX_SECRET_KEYS_OLD``.
* ``lasting(settings, use)`` never changes: it is for keyed hashes we store and compare later (an address, a phone
  number), which can't be made again. It comes from the first secret this install ever had, the last in
  ``PX_SECRET_KEYS_OLD``, so that one must stay in the list.

To change the secret: put the old value at the front of ``PX_SECRET_KEYS_OLD`` and the new one in ``PX_SECRET_KEY``.
A key made for one use is no good for another, so a leak in one place stays in that place.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from projectx.settings import Settings

Use = Literal[
    "address",  # rate limits and day-long visitor counts by network address
    "benchmarks",  # who gave a benchmark figure, without saying who
    "confirm",  # "yes, that's my email" links
    "file",  # links to files on this server's disk
    "form",  # forms on public pages
    "founder-phone",  # matching an incoming message to a founder's phone
    "link",  # pay, subscribe, quote, contract and data room links (each also carries its own kind)
    "mail-address",  # matching a delivery report to the address it is about
    "pack-signal",  # a partner's system signing what it sends
    "product-user",  # a client's own product analytics, without storing their users' ids
    "session",  # CSRF tokens
    "site",  # the small call a living website makes
    "unsubscribe",  # unsubscribe links
]
Keys = str | Iterable[str]


def derive(secret: str, use: Use) -> str:
    return hmac.new(secret.encode(), f"projectx:key:{use}".encode(), hashlib.sha256).hexdigest()


def signing(settings: Settings, use: Use) -> str:
    return derive(settings.secret_key.get_secret_value(), use)


def checking(settings: Settings, use: Use) -> tuple[str, ...]:
    return tuple(derive(s.get_secret_value(), use) for s in (settings.secret_key, *settings.secret_keys_old))


def lasting(settings: Settings, use: Use) -> str:
    first = settings.secret_keys_old[-1] if settings.secret_keys_old else settings.secret_key
    return derive(first.get_secret_value(), use)


def each(keys: Keys) -> tuple[str, ...]:
    return (keys,) if isinstance(keys, str) else tuple(keys)
