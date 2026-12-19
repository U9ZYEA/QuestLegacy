from __future__ import annotations

import pytest

from questlegacy.apk.dex import parse_dex
from questlegacy.apk.endpoint_detector import (
    classify_host,
    extract_endpoints,
    is_text_asset,
)
from questlegacy.apk.evidence import Method
from questlegacy.protocols.redaction import REDACTED
from questlegacy.testing.synthetic import (
    SYNTHETIC_JWT,
    SYNTHETIC_TOKEN,
    build_dex,
    build_elf,
)


def _dex(strings: list[str]):
    return parse_dex(build_dex(strings), "classes.dex")


def test_endpoints_from_dex_native_and_asset_sources() -> None:
    dex = _dex(
        [
            "https://graph.oculus.com/graphql",
            f"https://api.example.com/v1/items?access_token={SYNTHETIC_TOKEN}&page=2",
            "bare graph.oculus.com host",
            "eviloculus.com not a match",
            "https://example.org/path.",
        ]
    )
    elf = build_elf(
        soname="libovrplatformloader.so",
        rodata_strings=("https://graph.oculus.com/graphql", "synthetic-rodata"),
    )
    native = (("lib/arm64-v8a/libovrplatformloader.so", elf),)
    assets = (
        (
            "assets/config.json",
            '{"endpoint": "https://api.example.net/v1/status"}',
        ),
    )
    endpoints = extract_endpoints((dex,), native, assets)
    by_value = {endpoint.value: endpoint for endpoint in endpoints}

    graph = by_value["https://graph.oculus.com/graphql"]
    assert graph.host == "graph.oculus.com"
    assert graph.family == "graph.oculus.com"
    assert graph.sources == (
        "dex:classes.dex",
        "native:lib/arm64-v8a/libovrplatformloader.so",
    )
    assert graph.methods == (Method.DEX_STRING, Method.ELF_STRING)

    bare = by_value["graph.oculus.com"]
    assert bare.host == "graph.oculus.com"
    assert bare.sources == ("dex:classes.dex",)
    assert bare.methods == (Method.DEX_STRING,)

    redacted = by_value[
        f"https://api.example.com/v1/items?access_token={REDACTED}&page=2"
    ]
    assert redacted.family == "third_party"
    assert SYNTHETIC_TOKEN not in redacted.value

    asset = by_value["https://api.example.net/v1/status"]
    assert asset.sources == ("asset:assets/config.json",)
    assert asset.methods == (Method.ASSET_STRING,)
    assert all("eviloculus" not in endpoint.value for endpoint in endpoints)
    assert "https://example.org/path" in by_value


def test_endpoint_url_userinfo_and_jwt_query_are_redacted() -> None:
    dex = _dex(
        [
            f"https://alice:hunter2@api.example.com/v1/other?q={SYNTHETIC_JWT}&page=3",
        ]
    )
    endpoints = extract_endpoints((dex,), (), ())
    assert len(endpoints) == 1
    endpoint = endpoints[0]
    assert "alice" not in endpoint.value
    assert "hunter2" not in endpoint.value
    assert SYNTHETIC_JWT not in endpoint.value
    assert SYNTHETIC_JWT.split(".")[0] not in endpoint.value
    assert REDACTED in endpoint.value
    assert "page=3" in endpoint.value


def test_endpoint_dedupes_sources_and_limits_sources() -> None:
    url = "https://graph.oculus.com/graphql"
    dexes = tuple(parse_dex(build_dex([url]), f"classes{i}.dex") for i in (1, 2))
    endpoints = extract_endpoints(dexes, (), ())
    assert len(endpoints) == 1
    assert endpoints[0].sources == ("dex:classes1.dex", "dex:classes2.dex")
    assert endpoints[0].methods == (Method.DEX_STRING,)


@pytest.mark.parametrize(
    ("host", "family"),
    [
        ("graph.oculus.com", "graph.oculus.com"),
        ("api.oculus.com", "oculus.com"),
        ("oculus.com", "oculus.com"),
        ("oculuscdn.com", "oculus.com"),
        ("secure.oculuscdn.com", "oculus.com"),
        ("meta.com", "meta.com"),
        ("auth.meta.com", "meta.com"),
        ("graph.facebook.com", "facebook"),
        ("facebook.com", "facebook"),
        ("fbcdn.net", "facebook"),
        ("example.com", "third_party"),
        ("GRAPH.OCULUS.COM.", "graph.oculus.com"),
    ],
)
def test_classify_host(host: str, family: str) -> None:
    assert classify_host(host) == family


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("assets/config.json", True),
        ("assets/APP.XML", True),
        ("assets/app.js", True),
        ("assets/icon.png", False),
        ("assets/no_suffix", False),
    ],
)
def test_is_text_asset(path: str, expected: bool) -> None:
    assert is_text_asset(path) is expected


def test_invalid_url_like_strings_are_skipped() -> None:
    dex = _dex(
        [
            "http://",
            "http://localhost/path",
            "https://",
        ]
    )
    endpoints = extract_endpoints((dex,), (), ())
    assert endpoints == ()


def test_ip_literal_url_is_kept_as_third_party() -> None:
    dex = _dex(["http://127.0.0.1:8080/x"])
    endpoints = extract_endpoints((dex,), (), ())
    assert [endpoint.value for endpoint in endpoints] == ["http://127.0.0.1:8080/x"]
    assert endpoints[0].family == "third_party"
