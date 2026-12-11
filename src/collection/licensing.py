"""Conservative checks for licenses that permit reusing full text in the corpus."""
from __future__ import annotations

import re


_REUSABLE_LICENSES = (
    re.compile(r"creativecommons\.org/licenses/by/4\.0/?(?:$|[?#])", re.I),
    re.compile(r"creativecommons\.org/licenses/publicdomain/zero/1\.0/?(?:$|[?#])", re.I),
)


def verified_reuse_license(record: dict) -> str | None:
    """Return a recognized permissive license URL, otherwise None.

    Free-to-read pages, repository availability, and Crossref TDM links alone
    are not treated as permission to retain and process full text.
    """
    urls = list(record.get("license_urls", []))
    urls.extend(
        item.get("URL", "")
        for item in record.get("licenses", [])
        if isinstance(item, dict)
    )
    for url in urls:
        if any(pattern.search(url) for pattern in _REUSABLE_LICENSES):
            return url
    return None
