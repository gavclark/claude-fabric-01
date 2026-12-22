# Microsoft Fabric Data Engineering Architecture & Metadata-Driven Processing Framework

**Status:** Reference architecture / implementation blueprint  
**Platform:** Microsoft Fabric  
**Date:** 1 October 2026  
**Revision:** Added Silver-layer integer surrogate-key standard and implementation pattern  
**Primary design goals:** simple, reusable, metadata-driven, observable, auditable, CI/CD friendly, Delta Lake compatible

---

## 1. Executive summary

This design implements a pragmatic four-layer data architecture in Microsoft Fabric:

1. **Landing** — immutable/raw source extracts and source files.
2. **Bronze** — source-aligned Delta tables with minimal technical standardisation.
3. **Silver** — conformed, cleansed, pii-masked, de-deuplicated, integrated, source-aligned Delta tables
4. **Gold** — staging tables with scd2 hash keys, transform into curated data products, dimensional models and consumption-ready tables

The framework uses standard Microsoft Fabric capabilities wherever practical:

- **Fabric Lakehouse** for all persistent data storage.
- **Framework-managed scd2 hash surrogate keys** created in gold, while retaining source business keys.
- **Fabric Data Factory pipelines** for orchestration and source ingestion.
- **Observability, Monitoring and Notifications** are first class citizens
- **Fabric notebooks** for reusable transformation execution.
- **Apache Spark** as the default production processing engine.
- **Polars** as an optional engine for small, simple tables where Delta feature requirements permit it.
- **Variable Libraries** for environment-specific configuration.
- **Fabric Environments** for runtime/library configuration.
- **Git integration** for version control.
- **Deployment Pipelines** for Dev → Test → UAT → Prod promotion.
- **Monitoring Hub / Workspace Monitoring** plus custom Delta audit tables for operational observability.
- **Fabric / Microsoft 365 audit logs** and Git history for change traceability.

The central idea is:

> **Pipelines orchestrate. Metadata describes. Generic notebooks execute. Delta tables persist. Git controls change.**

The framework avoids creating one pipeline or notebook per source entity. Instead, a small number of reusable pipelines and notebooks read metadata describing what an entity is, where it comes from, which transforms it requires, which entities it depends on, which processing engine it can use, how it should be loaded, and how it should be monitored.

A CRM customer entity can therefore have 10 Bronze → Silver steps while an ERP invoice entity has 15 steps without creating separate code paths.

---

# 2. Design principles

## 2.1 Keep the platform understandable

The framework should be understandable by an engineer who did not build it.

Prefer:

- control plane and data plane
- source pattern based (e.g. csv, tsv, psv delimited files, json, parquet, database (e.g., postgres, sql server, oracle)
- can rebuild everything from landing
- well documented
- good test coverage (assume docker is available for spark testing)
- simple but valuable data quality framework as part of the Configuration
- a small number of reusable pipeline patterns;
- config/parameter driven reusable notebooks
- observability and monitoring of everything that runs
- notification Framework of errors and warnings (recording the data only, mechanics of sending will come later)
- configurable dependencies of entities and layer transitions (e.g. sales order lines dependent on sales order header and product data, landing to bronze, bronze to silver etc.
- explicit metadata / config tables;
- deterministic naming;
- re-runs of individual entities or a transition layer should all be possible using the same Framework
- configuration-as-code;
- simple transform registries;
- standard Delta tables;
- standard Fabric monitoring;
- obvious parent/child pipeline relationships.

Avoid:

- a custom orchestration product inside Fabric;
- excessive class hierarchies;
- dozens of tiny notebooks;
- metadata so abstract that nobody can tell what will run;
- dynamic code generation;
- bespoke state stores where Delta tables will work;
- storing business logic as arbitrary Python/SQL text in configuration tables.

---

## 2.2 Separate the control plane from the data plane

The platform consists of two logical planes.

### Data plane

Contains:

- Landing raw data;
- Bronze source-aligned Delta tables;
- Silver source-aligned Delta tables;
- Gold staging (with scd2) , domain data-product-aligned Delta tables as materialized views.

### Control plane

Contains:

- source configuration;
- entity configuration;
- process-step configuration;
- dependency configuration;
- transform rules;
- data-quality rules;
- load state/watermarks;
- run logs;
- step logs;
- row/count metrics;
- configuration version information.

This separation is important because the framework should be able to answer:

- What should run?
- What did run?
- Which configuration did it use?
- Which Git commit defined that configuration?
- What rows were read/written/rejected?
- What failed?
- What should be retried?

---

