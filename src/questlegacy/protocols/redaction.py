"""Credential redaction enforced at ingest.

The toolkit must be structurally incapable of carrying real session material
into a report or the database: `oc_www_at` cookies, access/refresh/id tokens,
`DeviceKey` values, `MetaProfileGenericAuthMap` payloads, passwords, and JWTs.
Every extracted string passes through `redact_text` before it is stored in a
report, and URL query strings are stripped of sensitive parameters.

Patterns are deliberately narrow (keyed assignments, JWT shape, Bearer shape)
so ordinary strings, SHA-256 hashes, and API paths are not mangled.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

REDACTED = "[REDACTED]"

_SENSITIVE_KEYS = (
    "oc_www_at",
    "access_token",
    "refresh_token",
    "id_token",
    "session_key",
    "device_key",
    "devicekey",
    "metaprofilegenericauthmap",
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "auth_token",
    "authorization",
)

_SENSITIVE_KEY_NAMES = frozenset(_SENSITIVE_KEYS)


def _is_sensitive_key(key: str) -> bool:
    normalized = key.strip().lower().replace("-", "_").replace(" ", "_")
    return normalized in _SENSITIVE_KEY_NAMES


_KEY_ALT = "|".join(
    sorted((re.escape(k) for k in _SENSITIVE_KEYS), key=len, reverse=True)
)

# key = value / key: value, keeping the key and separator intact. Quoted strings
# and brace-delimited blobs are consumed whole so JSON-ish payloads do not leak.
_ASSIGNMENT_VALUE = r"(?:\"[^\"\n]*\"|'[^'\n]*'|\{[^}\n]*\}|[^\s&;,\"'<>]+)"
_KEYED_ASSIGNMENT = re.compile(
    rf"(?i)\b({_KEY_ALT})\b(\s*[=:]\s*)(?!{re.escape(REDACTED)})(?!Bearer\s)"
    rf"({_ASSIGNMENT_VALUE})"
)
_BEARER = re.compile(r"(?i)\bBearer\s+(?!\[REDACTED\])[A-Za-z0-9._~+/=-]{8,}")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\b")
# `OC|app_id|opaque` style OAuth access tokens seen in Meta responses.
_META_ACCESS_TOKEN = re.compile(r"\bOC\|[0-9]{1,20}\|[A-Za-z0-9._~+/=-]{10,}\b")
_URL_USERINFO = re.compile(
    r"(?P<scheme>https?://)(?P<user>[^/@\s:]+)(?::(?P<pw>[^/@\s]*))?@"
)

_PATTERNS: tuple[re.Pattern[str], ...] = (
    _KEYED_ASSIGNMENT,
    _BEARER,
    _JWT,
    _META_ACCESS_TOKEN,
    _URL_USERINFO,
)


def _redact_keyed(match: re.Match[str]) -> str:
    return f"{match.group(1)}{match.group(2)}{REDACTED}"


def redact_text(text: str) -> str:
    """Return `text` with credential-shaped substrings replaced."""
    if not isinstance(text, str):
        raise TypeError("redact_text expects a string")
    result = _BEARER.sub(f"Bearer {REDACTED}", text)
    result = _KEYED_ASSIGNMENT.sub(_redact_keyed, result)
    result = _JWT.sub(REDACTED, result)
    result = _META_ACCESS_TOKEN.sub(REDACTED, result)
    result = _URL_USERINFO.sub(
        lambda match: f"{match.group('scheme')}{REDACTED}@", result
    )
    return result


def has_sensitive(text: str) -> bool:
    """True when any credential pattern matches somewhere in `text`."""
    if not isinstance(text, str):
        raise TypeError("has_sensitive expects a string")
    return any(pattern.search(text) for pattern in _PATTERNS)


def _is_sensitive_url_value(value: str) -> bool:
    return (
        has_sensitive(value)
        or bool(_JWT.fullmatch(value))
        or bool(_META_ACCESS_TOKEN.fullmatch(value))
    )


def redact_url(url: str) -> str:
    """Strip userinfo and sensitive query parameters from a URL.

    Non-sensitive structure (scheme, host, path, fragment, other params) is
    preserved so endpoint findings remain useful.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return redact_text(url)
    netloc = parts.netloc
    if "@" in netloc:
        host_part = netloc.rsplit("@", 1)[1]
        netloc = host_part
    query = parts.query
    if query:
        kept: list[tuple[str, str]] = []
        for key, value in parse_qsl(query, keep_blank_values=True):
            if _is_sensitive_key(key) or _is_sensitive_url_value(value):
                kept.append((key, REDACTED))
            else:
                kept.append((key, value))
        query = urlencode(kept, doseq=True).replace("%5BREDACTED%5D", REDACTED)
    fragment = parts.fragment
    if fragment and has_sensitive(fragment):
        fragment = REDACTED
    result = urlunsplit((parts.scheme, netloc, parts.path, query, fragment))
    return redact_text(result)


def redact_value(value: object) -> object:
    """Recursively redact strings and sensitive-keyed values in JSON-like data.

    A mapping key such as ``access_token``, ``token``, ``password``, or
    ``MetaProfileGenericAuthMap`` forces its entire value to ``[REDACTED]``
    regardless of whether the value itself matches a credential shape; this
    is the ingest boundary that stops opaque secrets stored under a known key.
    """
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        result: dict[object, object] = {}
        for key, item in value.items():
            safe_key = redact_text(key) if key.__class__ is str else key
            if key.__class__ is str and _is_sensitive_key(key):
                result[safe_key] = REDACTED
            else:
                result[safe_key] = redact_value(item)
        return result
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_value(item) for item in value)
    return value
