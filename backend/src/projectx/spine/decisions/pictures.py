from __future__ import annotations

from typing import Any


def with_pictures(preview: Any, blobs: Any) -> Any:
    """The card shows the pictures it asks about: files of this business get a link that works for an hour."""

    def shown(media: Any) -> Any:
        if not isinstance(media, list):
            return media
        return [
            {**m, "url": blobs.signed_url(str(m["key"]), ttl_s=3600)}
            if isinstance(m, dict) and m.get("key") and not m.get("url")
            else m
            for m in media
        ]

    if not isinstance(preview, dict):
        return preview
    out = {k: shown(v) if k == "media" else v for k, v in preview.items()}
    if isinstance(out.get("variants"), list):
        out["variants"] = [
            {**v, "media": shown(v["media"])} if isinstance(v, dict) and "media" in v else v for v in out["variants"]
        ]
    return out
