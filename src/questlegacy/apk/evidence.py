"""Evidence primitive for analyzer findings.

Every detector returns findings as `(value, method, confidence)` triples so a
literal string, a type reference, a method reference, and a native library
entry are never collapsed into one undifferentiated "found" boolean.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..research.confidence import Confidence


class Method(StrEnum):
    ZIP_ENTRY = "zip_entry"
    AXML = "axml"
    DEX_STRING = "dex_string"
    DEX_TYPE_REFERENCE = "dex_type_reference"
    DEX_METHOD_REFERENCE = "dex_method_reference"
    ELF_HEADER = "elf_header"
    ELF_DYNAMIC = "elf_dynamic"
    ELF_SYMBOL = "elf_symbol"
    ELF_STRING = "elf_string"
    ASSET_PATH = "asset_path"
    ASSET_STRING = "asset_string"
    NATIVE_LIBRARY = "native_library"


# Methods whose value came straight out of a parsed structure of the artifact.
# They are observations of the artifact, not validation of runtime behavior.
DIRECT_METHODS = frozenset(
    {
        Method.ZIP_ENTRY,
        Method.AXML,
        Method.DEX_TYPE_REFERENCE,
        Method.DEX_METHOD_REFERENCE,
        Method.ELF_HEADER,
        Method.ELF_DYNAMIC,
        Method.ELF_SYMBOL,
        Method.ASSET_PATH,
        Method.NATIVE_LIBRARY,
    }
)


@dataclass(frozen=True, slots=True)
class Finding:
    value: str
    method: Method
    confidence: Confidence
    detail: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "value": self.value,
            "method": self.method.value,
            "confidence": self.confidence.value,
            "detail": self.detail,
        }


def observed(value: str, method: Method, detail: str | None = None) -> Finding:
    """A parsed structural fact or an exact literal present in the artifact."""
    return Finding(
        value=value,
        method=method,
        confidence=Confidence.OBSERVED,
        detail=detail,
    )
