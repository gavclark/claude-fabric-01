# 05 – Delivery plan

The approach is to prove the risky Fabric behaviour first, then build one thin slice end to end, then widen it. Each phase ends with something you can run.

```mermaid
flowchart LR
    P0["0: Decide + spike"] --> P1["1: Thin slice in Docker"]
    P1 --> P2["2: Thin slice in Fabric"]
    P2 --> P3["3: Databases, DQ, dependencies"]
    P3 --> P4["4: SCD2 and Gold"]
    P4 --> P5["5: Release to all environments"]
    P5 --> P6["6: Operate and harden"]
```

| Phase | Build | Done when |
|---|---|---|
| **0. Decide and spike** | Answers to Q1–Q4; throwaway tests below | Each spike has a written result, and the decisions are updated |
| **1. Thin slice in Docker** | Repo set-up on Python 3.13, `dev` branch, CI, config schema, planner, audit tables, one CSV entity to Silver | Loads twice with no duplicates; a bad config fails CI |
| **2. Thin slice in Fabric** | `pl_run`, plan/execute/finalise notebooks, deployment to Dev | The same entity runs on a schedule in Dev and its audit rows are correct |
| **3. Widen ingestion** | Database source, watermarks, deletes, DQ rules, quarantine, `depends_on`, retry | One failed entity blocks only its dependents, and a retry runs only what is needed |
| **4. SCD2 and Gold** | Keys, SCD2 merge, `.sql` models, rebuild mode | A rebuild from Landing gives identical keys and history |
| **5. Release** | Tag-based deployment, approvals, per-environment values, service identity | One tagged commit reaches Prod, and audit tables show its SHA |
| **6. Operate** | Maintenance pipeline, run-health report, JSON/Parquet/other databases as needed | A new engineer adds an entity using only `/docs` |

Every phase also updates `/docs` with step-by-step instructions, `CHANGELOG.md` and tests, as `CLAUDE.md` requires.

## Phase 0 spikes

Short, throwaway tests in a real workspace. Each one could change a decision.

| # | Question | If the answer is bad |
|---|---|---|
| S1 | Does `runMultiple` skip dependents when a node fails, report every status, and cope with 100+ nodes? | Run the graph in waves instead (D3) |
| S2 | Can the pipeline, notebooks and Key Vault access all run under a workspace identity or service principal? | Changes the security design and D9 |
| S3 | Can one Copy activity per source type switch connection by ID at run time, including through a gateway? | One Copy activity per connection |
| S4 | Is a notebook's exit value big enough for the ingest work list? | Write the list to a file and read that |
| S5 | Does `fabric-cicd` deploy our notebooks, pipelines, environment and Variable Library cleanly to a second workspace? | Reconsider D9 |
| S6 | How long does it take to deploy our library in a Fabric Environment? The `fabric-cicd` docs warn of 20+ minutes with libraries. | Install the wheel from the lakehouse in Dev |

S1 to S4 matter most. S5 and S6 can wait until Phase 2.

## Main risks

| Risk | Response |
|---|---|
| The framework grows more complex than the pipelines it replaces | Add a pattern only when a real entity needs it |
| Docker tests pass but Fabric behaves differently | Exact version pins and a smoke test in Fabric from Phase 2 |
| Rebuild works in theory only | Automated rebuild test from Phase 4 |
| Personal data spreads into logs or quarantine | Restricted tables, no row values in errors, tests that check for both |
| Fabric features change quickly | Keep all Fabric-specific calls in one module |

## Not in v1

Streaming, Polars, materialized lake views, sending notifications, a config UI, and support for more than one tenant.

## What I need from you next

1. Answers to [Q1–Q4](04-open-questions.md#needed-before-any-code).
2. Accept or change the [decisions](03-decisions.md).
3. Access to a Fabric workspace for the spikes, or agreement to start with Phase 1 in Docker, which doesn't need one.
