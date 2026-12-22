# Fabric Framework

A metadata-driven data engineering framework for Microsoft Fabric. You describe each source entity in a short YAML file, and the framework loads it through Landing, Bronze and Silver, recording everything it does.

**Status:** early development. Version 0.1.0 loads CSV files as far as Silver and runs in Docker only. It doesn't run in Fabric yet.

## Start here

- [Getting started](docs/getting-started.md): run the example in Docker
- [Configuration](docs/configuration.md): add an entity, and every setting
- [Running and audit](docs/running-and-audit.md): run options, failures and audit tables
- [Service principal](docs/service-principal.md): let GitHub deploy to Fabric
- [Development](docs/development.md): tests, checks and how the code fits together
- [Changelog](CHANGELOG.md)

The design and the reasons behind it are in [brief/](brief/02-architecture-plan.md).
