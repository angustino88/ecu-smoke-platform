"""Where a reference is in codebeamer, DOORS or a document. Its text stays there."""

from collections.abc import Mapping
from urllib.parse import quote


def link(reference: str, links: Mapping[str, str]) -> str:
    """`CB-*: https://alm.example.com/cb/issue/*` makes a link of `CB-4711`. The star of the address
    is what the star of the pattern has matched. Empty: no pattern fits."""
    for pattern, address in links.items():
        start, star, end = pattern.partition("*")
        fits = reference.startswith(start) and reference.endswith(end) and star
        if fits and len(reference) > len(start) + len(end):
            return address.replace("*", quote(reference[len(start) : len(reference) - len(end)]))
        if reference == pattern:
            return address
    return ""
