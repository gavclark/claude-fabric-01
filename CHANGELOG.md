# Changelog

## 0.1.0 – unreleased

First working slice: one CSV entity from Landing to Silver, in Docker.

### Added

- Entity configuration in YAML, fully checked before anything runs.
- Personal columns must be redacted or dropped before Silver, or the config is rejected.
- Planner that orders work by layer and `depends_on`, and blocks only what depends on a failure.
- Bronze and Silver loads that are safe to run again, in any order.
- Transforms: `rename`, `trim`, `cast`, `redact`, `drop`, `deduplicate`.
- Audit tables for config, runs, plans, results, load history and notifications.
- Commands: `validate`, `plan`, `land` and `run`.
- Docker image matching Fabric Runtime 2.0, and a GitHub Actions workflow.
- Service principal guide, and a workflow that tests access to Fabric.

### Changed

- Package renamed from `claude_fabric_01` to `fabric_framework`.
- Python pinned to 3.13 to match Fabric Runtime 2.0 (was 3.15).

### Not included yet

- Running in Fabric, database sources, full-snapshot files, source deletes, configurable data quality rules, keyed-hash masking, Gold, rebuild mode and erasure.
