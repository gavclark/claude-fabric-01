# 02 – Architecture plan

**Status:** updated for your answers in [04](04-open-questions.md). D6, D12 and D13 in [03 decisions](03-decisions.md) are still proposals.

**Scale:** about 100 entities from 30 sources, growing 10% a year, on a shared F2 to F8 capacity.

## 1. Overview

```mermaid
flowchart LR
    subgraph GIT["Git repository"]
        CFG["Entity config (YAML)"]
        SQL["Gold SELECTs (.sql)"]
        LIB["Framework library (Python)"]
        ITEMS["Fabric items: pipelines, notebooks"]
    end

    subgraph CONTROL["Control plane: lh_control"]
        SNAP["Config snapshot + commit SHA"]
        STATE["Load state"]
        AUDIT["Run logs, metrics, DQ results, notifications"]
    end

    subgraph DATA["Data plane"]
        SRC["Sources: files, databases"]
        LAND["lh_landing: raw files"]
        BRZ["lh_bronze: source rows + batch columns"]
        SLV["lh_silver: clean, masked, deduplicated"]
        STG["lh_gold.stg: SCD2 history"]
        GLD["lh_gold.domain: dims, facts, products"]
        SRC --> LAND --> BRZ --> SLV --> STG --> GLD
        SLV --> GLD
    end

    GIT -->|"deploy a tagged commit"| CONTROL
    CONTROL -->|"what to run"| DATA
    DATA -->|"what happened"| AUDIT
```

The rule from the brief, adjusted slightly:

> Pipelines schedule and ingest. Config describes. One library does the work. Delta tables persist. Git controls change.

Logic lives in a **tested Python library**, and notebooks are thin wrappers that call it. That is what makes Docker testing possible, since code inside a Fabric notebook is hard to test.

## 2. Layers

| Layer | Contents | Written by | Write style | History |
|---|---|---|---|---|
| Landing | Raw files exactly as received | Pipeline Copy, or external drop | Add only | All batches, per retention policy |
| Bronze | Source rows with batch columns, minimal typing | Library | Append per batch; re-running a batch replaces it | All batches |
| Silver | One table per source entity: typed, deduplicated, masked, quality checked | Library | Merge on business key, or overwrite | Current state |
| Gold `stg` | SCD2 history of conformed dimensions | Library | SCD2 merge | Full history |
| Gold domain | Dimensions, facts, data products | Library, from `.sql` files | Overwrite or merge | As modelled |

Landing path: `Files/{source}/{entity}/extract_ts={utc}/batch_id={id}/`

The path itself carries the batch ID and extract time, so a rebuild works even if the control tables are lost.

Columns added by the framework:

| Column | Added in | Purpose |
|---|---|---|
| `_batch_id` | Bronze onwards | Traces a row to its load |
| `_extract_ts` | Bronze onwards | When the source was read; drives SCD2 dates |
| `_source_file` | Bronze | Traces a row to its file |
| `_row_hash` | Silver, Gold `stg` | Detects changes |
| `_is_deleted` | Silver onwards | Soft delete marker |

## 3. How a run works

```mermaid
sequenceDiagram
    autonumber
    participant S as Schedule or manual run
    participant P as pl_run (pipeline)
    participant N1 as nb_plan
    participant C as lh_control
    participant I as Ingest ForEach
    participant N2 as nb_execute
    participant N3 as nb_finalise

    S->>P: layers, entities, mode
    P->>N1: parameters + Variable Library values
    N1->>C: read config snapshot and load state
    N1->>C: write the full plan for this run
    N1-->>P: ingest work list
    P->>I: one Copy per item, by source type
    I->>I: land files
    P->>N2: run_id
    N2->>N2: runMultiple over the dependency graph
    N2->>C: one result row per node
    P->>N3: always runs, even after a failure
    N3->>C: close run, write notifications
    N3-->>P: fail the pipeline if any node failed
```

The plan is written **before** any work starts. A planned node with no result row must have crashed, so silent failures become visible.

There are three pipelines at most (`pl_run`, `pl_ingest`, `pl_maintenance`) and a handful of notebooks, whatever the number of entities.

### Run parameters

The same pipeline covers every case in the brief:

| Need | `entities` | `layers` | `mode` |
|---|---|---|---|
| Nightly run | `*` | all | `incremental` |
| Re-run one entity | `crm.customer` | all | `incremental` |
| Re-run one layer for one source | `crm.*` | `silver` | `incremental` |
| Retry what failed | from `retry_run_id` | from that run | `incremental` |
| Rebuild from Landing | `crm.customer` | `bronze`, `silver`, `gold` | `rebuild` |

`include_downstream` (default off) adds everything that depends on the selection.

### Small and paused capacity

All notebooks in a run share one Spark session, and parallelism is set per environment. If the capacity was paused, the next run picks up everything since the last successful batch. If it's paused mid-run, the unfinished nodes show up as planned with no result and can be retried. See [D12](03-decisions.md#d12-running-on-a-small-capacity).

## 4. Dependencies and failure

Each node is one entity in one layer. Edges come from two places: the layer order, which is automatic, and `depends_on` in config.

```mermaid
flowchart LR
    LH["land: erp.order_header"] --> BH["bronze: order_header"] --> SH["silver: order_header"]
    LL["land: erp.order_line"] --> BL["bronze: order_line"] --> SL["silver: order_line"]
    LP["land: erp.product"] --> BP["bronze: product"] --> SP["silver: product"]
    SH -->|depends_on| SL
    SP -->|depends_on| SL
    SP --> DP["gold stg: product SCD2"] --> DIM["gold: dim_product"]
    SL --> F["gold: fct_sales"]
    DIM --> F
```

If `product` fails in Silver, then `order_line`, `dim_product` and `fct_sales` are marked `blocked`. `order_header` still completes. Circular dependencies are rejected in CI, not at run time.

```mermaid
stateDiagram-v2
    [*] --> planned
    planned --> running
    planned --> blocked: an upstream node failed
    planned --> skipped: no new data
    running --> succeeded
    running --> succeeded_with_warnings: DQ warnings
    running --> failed: error or DQ failure
    failed --> [*]
    blocked --> [*]
    skipped --> [*]
    succeeded --> [*]
    succeeded_with_warnings --> [*]
```

**Overlapping runs:** the planner refuses an entity that is still open in another run, with a time limit so a crashed run can't block forever. This is a check rather than a true lock, so the main pipeline's concurrency should also be set to 1.

## 5. Configuration

One YAML file per entity, validated in CI against a typed schema. An illustrative example (the syntax isn't final):

```yaml
entity: crm.customer
owner: sales-data
source:
  pattern: database
  connection: crm_db          # logical name, resolved per environment
  object: dbo.Customer
load:
  type: incremental
  watermark_column: ModifiedDate
  overlap: 1h                 # re-read a little to catch late commits
  deletes: weekly_key_compare
business_key: [customer_id]
privacy:
  subject_key: customer_id    # finds one person's rows for erasure
  personal_columns: [first_name, last_name, email, phone]
  retention: 13 months        # Landing and Bronze

silver:
  write: merge
  on_new_column: warn         # also: fail, ignore
  transforms:                 # run in this order
    - rename: {CustID: customer_id, EMail: email}
    - trim: [first_name, last_name]
    - cast: {created_at: timestamp}
    - mask: {email: hmac, phone: redact}
    - deduplicate: {order_by: ModifiedDate desc}
  quality:
    - not_null: {columns: [customer_id], on_fail: fail}
    - unique: {columns: [customer_id], on_fail: fail}
    - accepted_values: {column: status, values: [A, I], on_fail: quarantine}
```

- **Transforms are named functions** in a simple dictionary. A new one needs a function, a test and a docs entry. A CRM entity with 10 steps and an ERP entity with 15 use the same code path.
- **Odd business logic** goes in a named Python function in the repo and is referenced by name, never pasted into YAML.
- **Gold logic** is a `SELECT` in a `.sql` file beside a small YAML file that gives its keys, dependencies and write style.
- **`plan --entity crm.customer`** prints exactly what will run, in order. This answers the brief's worry about metadata "so abstract that nobody can tell what will run".

On deployment the validated config is loaded into `lh_control` as a snapshot stamped with the commit SHA. Nobody edits the tables by hand.

## 6. Control tables

```mermaid
erDiagram
    CONFIG_SNAPSHOT ||--o{ RUN : "used by"
    RUN ||--o{ RUN_PLAN : contains
    RUN_PLAN ||--o{ NODE_RESULT : "produces, one per attempt"
    NODE_RESULT ||--o{ STEP_METRIC : has
    NODE_RESULT ||--o{ DQ_RESULT : has
    NODE_RESULT ||--o{ NOTIFICATION : raises
    NODE_RESULT ||--o| LOAD_STATE : advances

    CONFIG_SNAPSHOT {
        string config_version PK
        string git_commit
        timestamp deployed_at
        string entity
        string config_json
    }
    RUN {
        string run_id PK
        string config_version FK
        string pipeline_run_id
        string mode
        timestamp started_at
    }
    RUN_PLAN {
        string run_id FK
        string node_id PK
        string entity
        string layer
        string batch_id
    }
    NODE_RESULT {
        string node_id FK
        int attempt
        string status
        long rows_read
        long rows_written
        long rows_rejected
        string error_summary
    }
    LOAD_STATE {
        string entity
        string batch_id
        string watermark_to
        timestamp recorded_at
    }
```

**Append only.** Many nodes finish at once, and concurrent updates to one Delta table conflict where plain appends don't. "Current state" is a view over the latest row. Each node writes its results once, at the end, to keep the number of commits down.

How this answers the brief's questions:

| Question | Answer from |
|---|---|
| What should run? | `RUN_PLAN` |
| What did run, and what failed? | `NODE_RESULT` |
| Which configuration, from which commit? | `RUN` joined to `CONFIG_SNAPSHOT` |
| Rows read, written, rejected? | `NODE_RESULT`, with detail in `STEP_METRIC` |
| What should be retried? | Latest `failed` or `blocked` nodes for a run |

**Notifications** are recorded with a severity, a message and a `sent_at` column left empty. A sender can be added later without changing the framework.

## 7. History and rebuild

"Rebuild everything from Landing" holds only if these rules do:

1. Landing retention covers all the history we want to rebuild. SCD2 history older than that can't be recreated, so those tables need a backup.
2. Batches replay in extract order.
3. `valid_from` comes from the source change date or `_extract_ts`, never the current time.
4. Keys are calculated from the data, so they come out the same each time.
5. The masking key is unchanged. Rotating it changes masked values and means a rebuild.

```mermaid
flowchart TD
    A["Rebuild requested"] --> B["Read batches from Landing in extract order"]
    B --> C["Rebuild Bronze in bulk"]
    C --> D{"Feeds an SCD2 table?"}
    D -->|No| E["Rebuild Silver once, from all of Bronze"]
    D -->|Yes| F["Replay Silver and Gold stg batch by batch"]
    E --> G["Rebuild Gold domain tables"]
    F --> G
    G --> H["Compare row counts and keys with the old tables"]
    H --> I["Swap in"]
```

Batch-by-batch replay is slow for entities with years of daily loads. That is the price of keeping SCD2 in Gold, as the brief asks. The alternative is covered in [D6](03-decisions.md#d6-where-scd2-history-lives).

### Safe re-runs

- **Bronze:** re-running a batch replaces that batch's rows, so there are no duplicates.
- **Silver:** a merge on the business key gives the same result twice.
- **SCD2:** a batch that has already been applied changes nothing.
- **Watermarks** advance only after Bronze succeeds, and the upper limit is fixed when the run is planned.

## 8. Data quality

Three outcomes, set per rule:

| `on_fail` | Effect |
|---|---|
| `warn` | Row is kept and a notification is recorded |
| `quarantine` | Row goes to a quarantine table; the rest load |
| `fail` | Node fails before writing, and dependents are blocked |

Starting rules: `not_null`, `unique`, `accepted_values`, `range`, `pattern`, `foreign_key`, `row_count_change` and `freshness`. Anything else is a named Python function.

Quarantine tables can hold unmasked personal data, so they get the same access restrictions as Bronze. Error summaries never include row values.

## 9. Security and PII

- Landing, Bronze and quarantine are restricted to the engineering team and the run identity.
- Masking happens on the way into Silver. Options per column are `redact`, `hmac` (keyed hash that can still be joined on) and `drop`. A plain unsalted hash is **not** offered, because emails and phone numbers are easy to guess and reverse.
- The masking key lives in Key Vault, one per environment.
- Consumers get access to Gold domain schemas only, never a workspace role.
- Production runs under a workspace identity or service principal, not a person's account **[spike]**.

### Erasure requests

You chose targeted deletion, which must also cover Silver and Gold. A keyed hash of an email can still identify a person, so masked data isn't automatically out of scope.

```mermaid
flowchart LR
    R["Erasure request"] --> F["Find rows by subject_key"]
    F --> L["Rewrite affected Landing files"]
    F --> D["Delete from Bronze, Silver, Gold, quarantine"]
    D --> P["REORG PURGE, then VACUUM"]
    L --> LOG["Record in erasure log"]
    P --> LOG
    LOG --> X["Later loads and rebuilds skip this person"]
```

- **A Delta `DELETE` isn't enough.** The old values stay in the data files until they are purged and vacuumed. The person's data isn't gone until VACUUM's retention period has passed.
- **The erasure log** holds a keyed hash of the person's key, never the key itself. Without it, the next full extract could bring them back.
- **Landing is "immutable except for erasure".** Every rewrite is logged.
- **Backups** of the SCD2 tables need the same treatment.

These controls are designed with UK and EU GDPR, India's DPDP Act and Japan's APPI in mind. Your privacy team needs to confirm they're sufficient: [Q15](04-open-questions.md#q15-privacy-details).

## 10. Environments and deployment

```mermaid
flowchart LR
    DEVB["feature branch"] -->|"PR + CI"| DEV["dev branch"]
    DEV --> WD["Dev workspace"]
    DEV -->|"release PR"| MAIN["main branch"]
    MAIN -->|"tag v1.2.0"| T["Test workspace"]
    T -->|"tests pass, approve"| U["UAT workspace"]
    U -->|approve| PR["Prod workspace"]
```

- The **same tagged commit** goes to Test, UAT and Prod. Only per-environment values differ.
- One workspace per environment, with a lakehouse per layer plus `lh_control`.
- CI runs ruff, unit tests, Spark tests in Docker, and config validation.
- After each deployment the pipeline uploads the config snapshot and applies table changes.
- This fits the "only push to `dev`" rule in `CLAUDE.md`: a person makes the release PR to `main`.
- All four workspaces exist from the start. They share one capacity, so only Prod runs on a schedule.

**Table changes:** the framework creates missing tables and adds columns. Anything destructive (dropping or retyping a column) stops with a clear message and needs a deliberate rebuild.

## 11. Testing

| Level | Covers | Runs in |
|---|---|---|
| Unit | Config validation, planner, dependency graph | Plain Python, no Spark |
| Spark | Transforms, DQ, merges, SCD2, re-run safety | Docker: Python 3.13, Java 21, PySpark 4.1.1, delta-spark 4.2.0 |
| End to end | A small CSV and a Postgres table, Landing to Gold | Docker with Postgres |
| Fabric smoke test | Pipelines, identity, `runMultiple`, deployment | Dev or Test workspace |

Docker uses open-source Spark, not Fabric's build. It can't test `notebookutils`, pipelines, the native execution engine or materialized lake views, which is why the smoke test is needed. All `notebookutils` calls sit in one small module so that everything else stays testable.

Versions must be pinned exactly. The latest `delta-spark` is 4.5.0, which allows newer PySpark versions than Fabric runs.

## 12. Proposed repository layout

```text
examples/entities/{source}/{entity}.yml          made-up sources only (D13)
examples/gold/{domain}/{table}.yml + {table}.sql
examples/environments/{dev,test,uat,prod}.yml
fabric/            pipelines, notebooks, environment, variable library
src/fabric_framework/  config, planner, layers, transforms, quality, audit, platform
tests/{unit,spark,e2e}/
docker/
docs/              step-by-step guides for users
CHANGELOG.md
```
