"""What a person approved for a post, as a fingerprint of its exact words and pictures.

A post goes out only as it was approved: the approval card and each scheduled post keep this fingerprint, and if the
words or pictures change after that, the post is held and a person is asked again (`pipeline.ask_again`).
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from projectx.modules.gtm.models import ContentVariant


def words(variant: ContentVariant) -> str:
    """The text, title, thread and pictures (with their alt text) that the platform would show."""
    shown = {
        "text": variant.text,
        "title": variant.title,
        "thread": [str(t) for t in variant.thread or []],
        "media": [{k: m.get(k) for k in ("key", "url", "kind", "alt_text")} for m in variant.media or []],
    }
    return hashlib.sha256(json.dumps(shown, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
