"""Deterministic JSON and Markdown rendering for protocol schemas and traces."""

from __future__ import annotations

import json
from collections.abc import Iterator

from ..errors import EvidenceViolation
from .redaction import has_sensitive, redact_value
from .request_models import (
    EntitlementCheckRequest,
    PlatformInitializeRequest,
    UserGetLoggedInUserRequest,
    VerifyEntitlementRequest,
)
from .response_models import PlatformMessage, VerifyEntitlementResponse
from .schemas import (
    PROTOCOL_LIMITATIONS,
    SCHEMA_CATALOG_VERSION,
    SCHEMAS,
    TRACE_FORMAT,
    ProtocolSchema,
)
from .trace import ProtocolTrace, TraceEvent


def _iter_strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item)


def _checked_payload(payload: object, context: str) -> object:
    """Second-pass redaction and structural assertion before serialization."""
    safe = redact_value(payload)
    for text in _iter_strings(safe):
        if has_sensitive(text):
            raise EvidenceViolation(
                f"{context}: credential-shaped text survived redaction; "
                "refusing to emit report"
            )
    return safe


def _checked_json(payload: object, context: str) -> str:
    safe = _checked_payload(payload, context)
    rendered = json.dumps(safe, indent=2, ensure_ascii=False) + "\n"
    if has_sensitive(rendered):
        raise EvidenceViolation(
            f"{context}: credential-shaped text survived JSON rendering; "
            "refusing to emit report"
        )
    return rendered


def _checked_markdown(lines: list[str], context: str) -> str:
    rendered = "\n".join(lines).rstrip() + "\n"
    if has_sensitive(rendered):
        raise EvidenceViolation(
            f"{context}: credential-shaped text survived Markdown rendering; "
            "refusing to emit report"
        )
    return rendered


def _cell(value: object) -> str:
    if value is None:
        return "-"
    text = str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    return lines


def _schema_payload(schema: ProtocolSchema) -> dict[str, object]:
    return {
        "name": schema.name,
        "kind": schema.kind,
        "layer": schema.layer.value,
        "wire": schema.wire,
        "source_ids": list(schema.source_ids),
        "confidence": schema.confidence.value,
        "fields": [
            {
                "name": field.name,
                "field_type": field.field_type,
                "required": field.required,
                "description": field.description,
            }
            for field in schema.fields
        ],
        "notes": schema.notes,
    }


def render_schema_catalog_json() -> str:
    payload = {
        "schema_catalog_version": SCHEMA_CATALOG_VERSION,
        "schemas": [_schema_payload(schema) for schema in SCHEMAS],
        "trace_format": TRACE_FORMAT,
        "limitations": list(PROTOCOL_LIMITATIONS),
    }
    return _checked_json(payload, "protocol schema catalog")


def render_schema_catalog_markdown() -> str:
    lines = [
        "# Protocol Schema Catalog",
        "",
        f"- Schema catalog version: `{SCHEMA_CATALOG_VERSION}`",
        f"- Documented schemas: {len(SCHEMAS)}",
        f"- Trace schema version: `{TRACE_FORMAT['schema_version']}`",
        "",
    ]
    for schema in SCHEMAS:
        lines.extend(
            [
                f"## {schema.name}",
                "",
                f"- Kind: {schema.kind}",
                f"- Layer: `{schema.layer.value}`",
                f"- Wire shape: `{schema.wire}`",
                f"- Sources: {', '.join(f'`{sid}`' for sid in schema.source_ids)}",
                f"- Confidence: `{schema.confidence.value}`",
                "",
            ]
        )
        if schema.fields:
            lines.extend(
                _table(
                    ["Field", "Type", "Required", "Description"],
                    [
                        [
                            f"`{field.name}`",
                            field.field_type,
                            "yes" if field.required else "no",
                            field.description,
                        ]
                        for field in schema.fields
                    ],
                )
            )
        else:
            lines.append("_(no request fields)_")
        lines.extend(["", schema.notes, ""])

    lines.extend(["## Trace format", ""])
    lines.append(
        "- Container fields: "
        + ", ".join(f"`{name}`" for name in TRACE_FORMAT["container_fields"])
    )
    lines.append(
        "- Event fields: "
        + ", ".join(f"`{name}`" for name in TRACE_FORMAT["event_fields"])
    )
    lines.append(f"- Max events: {TRACE_FORMAT['max_events']}")
    lines.append(f"- Max file bytes: {TRACE_FORMAT['max_file_bytes']}")
    lines.append(f"- Trace confidence values: {TRACE_FORMAT['confidence']}")
    lines.append(f"- Note: {TRACE_FORMAT['note']}")
    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {limitation}" for limitation in PROTOCOL_LIMITATIONS)
    return _checked_markdown(lines, "protocol schema catalog")


def _event_payload(event: TraceEvent) -> dict[str, object]:
    payload: dict[str, object] = {
        "seq": event.seq,
        "direction": event.direction.value,
        "operation": event.operation.value,
        "layer": event.layer.value if event.layer is not None else None,
        "payload": event.payload.to_dict(),
    }
    return payload


def render_trace_json(trace: ProtocolTrace) -> str:
    payload = {
        "schema_version": trace.schema_version,
        "trace_id": trace.trace_id,
        "source_id": trace.source_id,
        "confidence": trace.confidence.value,
        "synthetic": trace.synthetic,
        "notes": trace.notes,
        "events": [_event_payload(event) for event in trace.events],
    }
    return _checked_json(payload, f"protocol trace {trace.trace_id}")


def _event_summary(event: TraceEvent) -> str:
    payload = event.payload
    if isinstance(payload, PlatformInitializeRequest):
        return f"platform_initialize_android app_id={payload.app_id}"
    if isinstance(payload, EntitlementCheckRequest):
        return "entitlement check (no parameters)"
    if isinstance(payload, UserGetLoggedInUserRequest):
        return "user get logged-in user (no parameters)"
    if isinstance(payload, VerifyEntitlementRequest):
        return (
            f"POST {payload.endpoint} user_id={payload.user_id} "
            f"access_token={payload.access_token}"
        )
    if isinstance(payload, PlatformMessage):
        return (
            f"{payload.message_type.value} is_error={payload.is_error} "
            f"request_id={payload.request_id if payload.request_id is not None else '-'}"
        )
    if isinstance(payload, VerifyEntitlementResponse):
        grant = payload.grant_time if payload.grant_time is not None else "-"
        return f"success={payload.success} grant_time={grant}"
    return type(payload).__name__


def render_trace_markdown(trace: ProtocolTrace) -> str:
    lines = [
        f"# Protocol Trace: {trace.trace_id}",
        "",
        f"- Schema version: `{trace.schema_version}`",
        f"- Source: `{trace.source_id}`",
        f"- Confidence: `{trace.confidence.value}`",
        f"- Synthetic: {'yes' if trace.synthetic else 'no'}",
        f"- Events: {len(trace.events)}",
        "",
    ]
    if trace.notes:
        lines.extend([f"Note: {trace.notes}", ""])
    lines.extend(["## Events", ""])
    lines.extend(
        _table(
            ["Seq", "Direction", "Operation", "Layer", "Summary"],
            [
                [
                    event.seq,
                    event.direction.value,
                    event.operation.value,
                    event.layer.value if event.layer is not None else "-",
                    _event_summary(event),
                ]
                for event in trace.events
            ],
        )
    )
    lines.extend(["", "## Payloads", ""])
    for event in trace.events:
        lines.extend(
            [
                f"### Event {event.seq} — {event.direction.value} {event.operation.value}",
                "",
                "```json",
                json.dumps(event.payload.to_dict(), indent=2, ensure_ascii=False),
                "```",
                "",
            ]
        )
    lines.extend(["## Limitations", ""])
    lines.extend(f"- {limitation}" for limitation in PROTOCOL_LIMITATIONS)
    return _checked_markdown(lines, f"protocol trace {trace.trace_id}")
