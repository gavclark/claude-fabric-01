# 01 – Review of the v3 brief

**Reviewed:** `microsoft_fabric_metadata_driven_architecture_v3.md`
**Date:** 22 December 2026
**Status:** for discussion, no code written

Read next: [02 architecture plan](02-architecture-plan.md), [03 decisions](03-decisions.md), [04 open questions](04-open-questions.md), [05 delivery plan](05-delivery-plan.md).

## Verdict

The core idea is sound: config in Git, a few generic pipelines and notebooks, Delta for everything, and a clear control/data plane split. I would build it.

Three kinds of problem need settling first:

1. The brief contradicts itself on surrogate keys and on what Silver is.
2. Some choices don't work, or work badly, on current Fabric: Polars, materialized views for all of Gold, and the repo's Python version.
3. It leaves out topics that change the design: deletes, PII erasure, schema drift, volumes and overlapping runs.

Fabric facts marked **[docs]** were checked against Microsoft's documentation on 22 December 2026; links are at the end. Facts marked **[spike]** need proving in a real workspace. Everything else is my judgement.

## A. Contradictions and gaps in the text

| # | What the brief says | Problem | Proposal |
|---|---|---|---|
| A1 | The revision line says "Silver-layer **integer** surrogate-key standard". The body says "scd2 **hash** surrogate keys created in **gold**". | These are different designs. | Hash-derived keys in Gold, stored as `BIGINT`. See [D5](03-decisions.md#d5-surrogate-keys). |
| A2 | The header promises an "implementation pattern", but the document ends at section 2.2. | Either sections are missing or v3 is unfinished. | Please confirm: [Q1](04-open-questions.md#q1-is-the-brief-complete). |
| A3 | Silver is "conformed… integrated" and also "source-aligned". | Integration across sources and source alignment are mutually exclusive. | Silver holds one table per source entity, cleaned. Cross-source work happens in Gold. |
| A4 | "Can rebuild everything from landing", with SCD2 in Gold. | Only true if Landing is kept forever, batches replay in order, and `valid_from` comes from the extract time rather than the clock. | Make all three explicit rules. See [section 7 of the plan](02-architecture-plan.md#7-history-and-rebuild). |
| A5 | "Pipelines orchestrate", with configurable entity dependencies. | A pipeline `ForEach` is a flat list. It can't run a dependency graph that comes from config. | Pipelines own scheduling and ingestion. A notebook runs the graph using Fabric's own `runMultiple`. |
| A6 | Four layers, but Gold contains both "staging (scd2)" and "domain" tables. | It is really five steps, and Gold staging needs its own rules on access. | Separate `stg` and domain schemas in Gold. Consumers never see `stg`. |

## B. Where current Fabric changes the answer

### B1. Python 3.15 in this repo will not run on Fabric

`pyproject.toml` has `requires-python = ">=3.15"`. Fabric Runtime 2.0 (GA and the default) uses **Python 3.13**, Spark 4.1, Delta 4.2 and Java 21 **[docs]**. A wheel built from this repo would refuse to install.

**Proposal:** pin the project to Python 3.13 and target Runtime 2.0 only. Runtime 1.3 leaves support in March 2027 **[docs]**, so it isn't worth supporting.

### B2. Polars can't reliably read the tables Spark writes

- Runtime 2.0 enables deletion vectors by default **[docs]**.
- Python notebooks use delta-rs, and the version Fabric pins doesn't support deletion vectors, column mapping or liquid clustering writes. Polars has the same limits **[docs]**.

Making Polars work means turning those features off on every table it might touch. It also means a second implementation of every transform, plus tests proving both give identical results.

**Proposal:** Spark only in v1. The cost of small tables is mostly session start-up, and running many entities in one shared Spark session addresses that directly.

### B3. Pipelines have the same deletion-vector problem

Pipelines don't support deletion vectors either **[docs]**. A pipeline `Lookup` that reads a Delta control table directly is therefore fragile.

**Proposal:** pipelines never read control tables. A planning notebook reads config and hands the pipeline a small work list as its exit value.

### B4. Materialized lake views shouldn't be the default for Gold

They are GA for Spark SQL and good for simple aggregates. As the only Gold mechanism they work against this brief:

| Limit **[docs]** | Effect here |
|---|---|
| The pipeline refresh activity refreshes **every** view in the lakehouse. The [REST API](https://learn.microsoft.com/en-us/fabric/data-engineering/materialized-lake-views/materialized-lake-views-public-api) can refresh a subset, using a saved execution definition. | "Re-run an individual entity" is possible, but only by calling the API ourselves and keeping those definitions in step with our config. |
| That activity doesn't support service principals or workspace identity. | Production runs would depend on a person's account. |
| `DISTINCT` and window functions force a full refresh. | Common in dimensional models. |
| Updates and deletes refresh incrementally only with a declared unique-key hint. | Silver is merged, so this applies to most tables. |
| No UDFs, no DML; PySpark authoring is in preview and always does a full refresh. | SCD2 can't be a materialized view. |

Fabric would also run its own dependency graph alongside ours, and the syntax is Fabric-only, so it can't be tested in Docker.

**Proposal:** each Gold table is a `SELECT` in a versioned `.sql` file that the framework writes to Delta. The same file can later back a materialized view where that helps.

### B5. Deployment Pipelines weaken the audit trail you asked for

Deployment Pipelines copy *the previous workspace's content*, not a commit **[docs]**. The brief wants to answer "which Git commit defined that configuration?". Microsoft documents an alternative where the same tagged commit is deployed to each stage with `fabric-cicd` **[docs]**.

**Proposal:** use `fabric-cicd` from GitHub Actions. See [D9](03-decisions.md#d9-deployment).

### B6. Variable Libraries have an identity catch

`notebookutils.variableLibrary` doesn't support service principals, or access from another workspace **[docs]**.

**Proposal:** the pipeline reads the Variable Library and passes values to notebooks as parameters. Secrets stay in Fabric connections or Key Vault, never in a Variable Library.

### B7. Workspace Monitoring doesn't list notebooks

Its list of supported telemetry covers pipeline activity runs and job events, but not Spark notebooks as an item **[docs]**.

**Proposal:** our own audit tables are the primary record. Monitoring Hub is for drilling into Spark. Workspace Monitoring is an optional extra with its own running cost.

### B8. Other limits that shape the design

- `runMultiple` has a default timeout of **90 seconds per cell** **[docs]**. We must always set it, or longer loads will fail.
- High-concurrency pipeline sessions hold at most **5 notebooks** each **[docs]**, which is why I prefer `runMultiple` to one notebook activity per entity.
- Lakehouse identity columns can't be written from Fabric Spark **[docs]**, so integer keys would need custom allocation.
- Git and deployment tools don't track Delta tables **[docs]**. The framework must own table creation and schema changes.
- The SQL endpoint can lag behind Delta, normally by under a minute **[docs]**. Runs should end with an endpoint refresh if Power BI or SQL users follow immediately.

## C. What the brief leaves out

| # | Topic | Why it matters |
|---|---|---|
| C1 | **Deletes in the source** | A watermark load never sees a deleted row. Without a policy, Silver keeps deleted customers forever. |
| C2 | **Right to erasure** | "Immutable Landing" and "PII masked in Silver" leave raw personal data in Landing and Bronze indefinitely. |
| C3 | **PII leaking sideways** | Quarantined rows, error messages and notebook output can all contain unmasked values. |
| C4 | **Schema drift** | What happens when a source adds, drops or retypes a column? |
| C5 | **Late and out-of-order data** | Affects SCD2 history and facts that arrive before their dimension. |
| C6 | **Overlapping runs** | A manual re-run during the scheduled run could process one entity twice. |
| C7 | **Partial failure** | Does one failed entity stop everything, or only what depends on it? |
| C8 | **Volumes, frequency and SLA** | None are given, and they drive capacity, load patterns and cost. |
| C9 | **Table maintenance** | OPTIMIZE and VACUUM need scheduling, including on the audit tables. |
| C10 | **Access model** | Who can see each layer? Masking is pointless if analysts can read Bronze. |
| C11 | **Native ingestion options** | Mirroring may replace custom loads for some databases. It bypasses Landing, so it's a trade-off. |

Defaults for these are in the [plan](02-architecture-plan.md), and the ones only you can answer are in [open questions](04-open-questions.md).

## D. Where I agree and would hold the line

- Config in Git, with no Python or SQL text stored in config tables.
- No custom orchestration product, class hierarchies or code generation.
- Recording notifications now and sending them later.
- Re-running any entity or layer through the same path as the scheduled run.

One tension to accept: "simple" and "handles every source pattern, re-run mode and layer" pull against each other. I would resolve it by building one thin end-to-end slice, then adding a pattern only when a real entity needs it.

## Sources

- [Fabric runtime lifecycle](https://learn.microsoft.com/en-us/fabric/data-engineering/lifecycle) and [Runtime 2.0](https://learn.microsoft.com/en-us/fabric/data-engineering/runtime-2-0)
- [Delta Lake interoperability](https://learn.microsoft.com/en-us/fabric/fundamentals/delta-lake-interoperability) and [deletion vectors](https://learn.microsoft.com/en-us/fabric/data-engineering/delta-lake-deletion-vectors)
- [Materialized lake views overview](https://learn.microsoft.com/en-us/fabric/data-engineering/materialized-lake-views/overview-materialized-lake-view), [optimal refresh](https://learn.microsoft.com/en-us/fabric/data-engineering/materialized-lake-views/refresh-materialized-lake-view), [SQL limits](https://learn.microsoft.com/en-us/fabric/data-engineering/materialized-lake-views/create-materialized-lake-view), [PySpark authoring](https://learn.microsoft.com/en-us/fabric/data-engineering/materialized-lake-views/create-materialized-lake-view-pyspark) and [pipeline activity](https://learn.microsoft.com/en-us/fabric/data-factory/refresh-materialized-lake-view-activity)
- [CI/CD options](https://learn.microsoft.com/en-us/fabric/cicd/manage-deployment), [Lakehouse in Git](https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-git-deployment-pipelines) and [fabric-cicd item types](https://microsoft.github.io/fabric-cicd/latest/reference/item_types/)
- [Variable Library in notebooks](https://learn.microsoft.com/en-us/fabric/data-engineering/notebookutils/notebookutils-variable-library)
- [runMultiple](https://learn.microsoft.com/en-us/fabric/data-engineering/notebookutils/notebookutils-notebook-run) and [high concurrency in pipelines](https://learn.microsoft.com/en-us/fabric/data-engineering/configure-high-concurrency-session-notebooks-in-pipelines)
- [Data Factory limits](https://learn.microsoft.com/en-us/fabric/data-factory/data-factory-limitations), [pipeline parameters](https://learn.microsoft.com/en-us/fabric/data-factory/parameters) and [notebook activity](https://learn.microsoft.com/en-us/fabric/data-factory/notebook-activity)
- [Workspace monitoring](https://learn.microsoft.com/en-us/fabric/fundamentals/workspace-monitoring-overview) and [SQL endpoint performance](https://learn.microsoft.com/en-us/fabric/data-warehouse/sql-analytics-endpoint-performance)
