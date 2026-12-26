"""Preview manual text and validate it before any project write."""

import re
import unicodedata
from dataclasses import dataclass


class SensitiveInputError(ValueError):
    """The message contains only a field name and a safe description."""


_SENSITIVE = re.compile(
    r"\b(?:HTTP/\d(?:\.\d)?|(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|CONNECT|TRACE)[ \t]+(?:/|https?://))"
    r"|\b(?:cookie|set-cookie|authorization|proxy-authorization|x-api-key|x-auth-token)\s*:"
    r"|\b(?:bearer|basic)[ \t]+[\w./+\-=]{4,}"
    r"|\b(?:password|passwd|pwd|secret|token|session(?:id)?|api[-_ ]?key|access[-_ ]?key|"
    r"(?:access|refresh|id|session|bot|client)[-_ ]?(?:token|secret)|"
    r"private[-_ ]?key|credentials?|csrf[-_ ]?token|auth[-_ ]?token|email|phone|ssn|"
    r"address|full[-_ ]?name|date[-_ ]?of[-_ ]?birth|dob)\s*[\x22']?\s*[:=]\s*\S"
    r"|\b(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|xox[baprs]-|AIza|AKIA)[\w-]{8,}"
    r"|\beyJ[\w-]+\.[\w-]+\.[\w-]+"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b"
    r"|(?<!\w)(?:\+?\d[ .()-]*){10,19}(?!\w)|\b\d{3}-\d{2}-\d{4}\b"
    r"|https?://[^/\s]+@|https?://[^\s?#]+[?#]\S+"
    r"|(?:^|\n)[ \t]*(?:host|user-agent|content-length|content-type|referer|origin)\s*:",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TextPreview:
    text: str
    approved: bool


def preview_text(value: str) -> TextPreview:
    """Return a safe display value. Withhold the entire field on a match."""
    if not isinstance(value, str):
        return TextPreview("[withheld]", False)
    normalized = unicodedata.normalize("NFKC", value)
    if _SENSITIVE.search(normalized) or any(
        unicodedata.category(char) in {"Cc", "Cs"} and char not in "\t\n\r"
        for char in normalized
    ):
        return TextPreview("[withheld]", False)
    return TextPreview(value, True)


def approved_text(field: str, value: str) -> str:
    preview = preview_text(value)
    if not preview.approved:
        raise SensitiveInputError(f"{field} contains sensitive or invalid text. Remove it before saving.")
    return preview.text
