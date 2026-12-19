# Evidence Model

The database is the project's memory. Its job is to make overclaiming structurally difficult.

## Tables

| Table | Purpose |
|---|---|
| `schema_migrations` | Applied migration versions and timestamps |
| `sources` | Where a claim came from: URL, title, accessed date, reliability, optional archive URL and SHA-256 |
| `firmware` | Firmware profiles: codename, version, runtime version, Android version, build fingerprint, build date |
| `applications` | Application records: package, version, engine, SDK, min/target SDK, release date |
| `services` | Platform services and documented behavior, with verification status |
| `observations` | One claim per row: layer, feature, result, confidence, source, reproduction status, test date, environment |
| `sdk_versions` | SDK release-train rows: train, component, version label, optional internal version, release date, source, confidence (limited to `documented`, `observed`, `reported`) |
| `api_entries` | Documented API symbols with kind, area, status, optional release-train binding, source, confidence (limited to `documented`, `observed`, `reported`) |
| `research_changes` | Append-only changelog of research data changes |

## Controlled vocabularies

Defined in `src/questlegacy/research/confidence.py`, mirrored in SQLite `CHECK` constraints,
and cross-checked by `tests/unit/test_vocabulary.py`.

**Result** (`observations.result`, `services.verification_status`)

- `confirmed_working`
- `community_reported`
- `partially_working`
- `broken`
- `unknown`
- `not_tested`

**Confidence**

- `documented` — stated in official or primary documentation
- `observed` — directly observed in an artifact or primary source
- `reported` — community or secondary report
- `hypothesis` — proposed mechanism, not established
- `unverified` — recorded without support

**Reproduction status**

- `reproduced`, `not_reproduced`, `not_attempted`, `doc_only`, `none`

**Layer**

- `system` — firmware, OS, SDK support policy
- `device_session` — device-level account session and companion provisioning
- `platform_init` — Platform SDK initialization
- `entitlement` — entitlement check path
- `app_backend` — game-specific backend authentication
- `store_ui` — store, library, and launcher behavior

Layers are never merged. A private-server game working (`app_backend`) says nothing about
`entitlement`, and a provisioned account session (`device_session`) says nothing about either.

**Reliability** (sources): `high`, `medium_high`, `medium`, `low_medium`, `low`

## Enforced invariants

In both the dataclasses and SQLite:

1. `result = 'confirmed_working'` requires `confidence = 'observed'`, `repro_status = 'reproduced'`,
   and `test_date IS NOT NULL`.
2. `confidence = 'hypothesis'` can never be `confirmed_working`.
3. `repro_status = 'reproduced'` requires a `test_date`.
4. `observations.source_id` must reference an existing source; `firmware_id` and `app_id`,
   when present, must reference existing rows.
5. IDs match `^[A-Za-z0-9][A-Za-z0-9_.-]*$`.
6. Source URLs are `http(s)`; `sha256` is 64 lowercase hex characters when present.
7. Seed loaders reject unknown fields, missing required fields, duplicate IDs, non-list
   sections, and references to sources or firmware not present in the seed.

Tests in `tests/unit/test_schema_constraints.py` bypass the Python models and insert raw SQL
to prove the database refuses unsupported confirmations on its own.

## Seeding

`questlegacy seed` reads:

- `data/firmware_profiles/*.json` — one firmware object each;
- `data/observations/*.json` — register objects with `sources` and `observations` arrays and an
  optional `register_version`.

Seeding is idempotent: existing IDs are skipped and reported. A changelog entry is written
only when at least one record was added. `questlegacy validate-data` runs the same validation
without opening a database.

## Adding an observation

1. Add or confirm the source in `data/observations/phase0_register.json` (or a new register
   file in that directory).
2. Add the observation with an explicit `layer`, `result`, `confidence`, `repro_status`, and
   `source_id`.
3. Run `questlegacy validate-data` then `questlegacy seed`.
4. If the observation is hardware-dependent, leave `result` as `not_tested` or `unknown` and
   set `repro_status` accordingly. Do not promote it without a test date, environment note,
   and `repro_status: reproduced`.

## Failure behaviour

- Invalid seed data: `validate-data`/`seed` exit `2` with a message naming the file and field;
  the database is not modified by `validate-data`.
- Duplicate IDs on seed: skipped and counted, not silently overwritten.
- Querying a database that does not exist: exit `2`, and no empty database file is created.
- Foreign keys are enabled on every connection (`PRAGMA foreign_keys = ON`).
