# 03 – Decisions

D1 to D5 and D7 to D11 are accepted. **D6, D12 and D13 still need your decision.**

| # | Decision | Recommendation | Differs from brief? | Status |
|---|---|---|---|---|
| D1 | Runtime and Python | Runtime 2.0, Python 3.13 | Repo says 3.15 | Accepted |
| D2 | Processing engine | Spark only in v1 | **Yes**, drops Polars | Accepted |
| D3 | Orchestration | Pipeline outside, `runMultiple` inside | Clarifies | Accepted |
| D4 | Config storage | YAML in Git, snapshot in Delta | Clarifies | Accepted |
| D5 | Surrogate keys | Hash-derived `BIGINT`, in Gold | Resolves a contradiction | Accepted |
| D6 | SCD2 location | Gold `stg` | No | Proposed |
| D7 | Gold tables | Framework-written Delta from `.sql` | **Yes**, not materialized views by default | Accepted |
| D8 | Control store | Append-only Delta | No | Accepted |
| D9 | Deployment | `fabric-cicd` with release tags | **Yes**, replaces Deployment Pipelines | Accepted |
| D10 | Workspaces | One per environment, a lakehouse per layer | Not specified | Accepted |
| D11 | Failure handling | Block dependents, continue the rest | Not specified | Accepted |
| D12 | Running on a small capacity | One shared session per run, tuned per environment | Not specified | Proposed |
| D13 | Preparing for open source | Framework here, organisation config in a private repo | Not specified | Proposed |

---

## D1 Runtime and Python

**Recommend:** target Fabric Runtime 2.0 only. Pin Python to 3.13, PySpark to 4.1.1 and delta-spark to 4.2.0 for local tests.

**Why:** these match Runtime 2.0. Code using newer Python syntax would pass locally and fail in Fabric.

**Cost:** you give up Python 3.14 and 3.15 features.

## D2 Processing engine

**Recommend:** Spark only.

| Option | For | Against |
|---|---|---|
| **Spark only** | One code path; full Delta support | Start-up cost for tiny loads |
| Spark and Polars | Cheaper for small tables | Can't read Spark's default tables; double the transforms and tests |
| Polars inside the Spark session | Avoids the read problem | Doesn't save anything, as Spark is already running |

**Revisit if:** measured cost of small entities is a real problem. On an F2 this is a live question, so spike S7 in the [delivery plan](05-delivery-plan.md#phase-0-spikes) measures it before we build widely.

## D3 Orchestration

**Recommend:** a pipeline handles schedule, ingestion and final status. Inside it, one notebook runs the dependency graph with `notebookutils.notebook.runMultiple`.

| Option | For | Against |
|---|---|---|
| Pipeline `ForEach`, one notebook per entity | Everything visible in the pipeline | No dependency graph; at most 5 notebooks share a session |
| **`runMultiple` graph** | Built into Fabric; dependencies and retries; one session | Shared session, so one heavy entity can affect others |
| Python threads calling the library | Easiest to test | We would be writing an orchestrator, which the brief rules out |

**To prove in the spike:** how it behaves when an upstream node fails, and how many nodes one call can handle. Users on Microsoft's forum report trouble with large graphs, so the planner will split big runs into groups.

## D4 Config storage

**Recommend:** YAML in Git is the only source of truth. A validated snapshot with its commit SHA is loaded into Delta at deployment.

**Why:** changes get reviewed, compared and rolled back like code. The brief asks for both "metadata / config tables" and "configuration-as-code", and this gives both.

**Cost:** a config change needs a deployment. If operations staff must switch entities on and off without a release, that needs a small separate override table: [Q9](04-open-questions.md#q9-who-will-run-and-change-this).

## D5 Surrogate keys

**Recommend:** calculated in Gold, by the framework, as `BIGINT`:

| Column | Calculated from | Use |
|---|---|---|
| `{entity}_sk` | business key + `valid_from` | Identifies one version; facts join on it |
| `{entity}_dk` | business key | Same across all versions |
| `_row_hash` | tracked columns, SHA-256 | Change detection only |

| Option | Same after rebuild? | Power BI performance | Risk |
|---|---|---|---|
| Sequential integer | **No**, unless a key map is kept forever | Best | Allocation is awkward with parallel writes, and Fabric Spark can't write identity columns |
| SHA-256 string | Yes | Poor: long text keys | Practically none |
| **64-bit hash as `BIGINT`** | Yes | Good, though it compresses less well than a sequence | Small chance of collision |

**Why:** "rebuild from Landing" rules out sequential integers unless we also protect a key map, which is exactly the sort of bespoke state the brief wants to avoid.

**Collision risk** per table is roughly 0.0003% at 10 million rows, 0.03% at 100 million and 3% at 1 billion. A uniqueness check on every dimension load turns a collision into a clear failure instead of wrong data. Dimensions near a billion rows would need a different choice.

**Implementation note:** Spark's `xxhash64` skips nulls, so `('a', null)` and `(null, 'a')` hash the same. Values must first be turned into a standard text form with a null marker and a separator.

**Confirmed in [Q2](04-open-questions.md#q2-surrogate-keys):** hash keys in Gold, no integer keys in Silver.

## D6 Where SCD2 history lives

**Recommend:** keep it in Gold `stg`, as the brief says.

| Option | For | Against |
|---|---|---|
| **Gold `stg`** | History is of the finished dimension, so facts join simply | Rebuild must replay batch by batch |
| Silver, per source entity | Faster rebuild; full source history available | Building a dimension from several sources needs joins across date ranges |

**Why:** joins across date ranges are where this kind of work most often goes wrong. A slow but rare rebuild is the better trade.

**Limit to accept:** history is only as detailed as the load frequency. Two changes between nightly loads appear as one.

## D7 Gold tables

**Recommend:** each Gold table is a `SELECT` in a `.sql` file, written to Delta by the framework.

**Why:** individual re-runs, a single dependency graph, a service identity, and tests in Docker. The [review](01-brief-review.md#b4-materialized-lake-views-shouldnt-be-the-default-for-gold) lists the materialized lake view limits.

**Later:** add `materialization: mlv` for simple aggregates if someone needs it. The `.sql` file wouldn't have to change much.

## D8 Control store

**Recommend:** append-only Delta tables in `lh_control`.

| Option | For | Against |
|---|---|---|
| **Append-only Delta** | One technology; fits the brief; easy reporting | Many small files, so it needs maintenance |
| Fabric SQL database | Real locks and transactions; pipelines read it easily | Another item to run, secure and deploy; its schema needs separate deployment |

**Revisit if:** we need true locking, or a UI that edits operational state.

## D9 Deployment

**Recommend:** GitHub Actions runs `fabric-cicd`, deploying one tagged commit through Test, UAT and Prod.

| Option | For | Against |
|---|---|---|
| Deployment Pipelines | Point and click; built in | Copies workspace to workspace, so it isn't tied to a commit; doesn't carry our config or table changes |
| **`fabric-cicd` with tags** | Exact commit in every environment; one place for tests, config and table changes | YAML and a service principal to set up |

**Keep from the brief:** Git integration on the Dev workspace, so people can still work in the Fabric UI.

**Depends on:** your Git host and tenant settings: [Q7](04-open-questions.md#q7-fabric-tenant-and-git-host).

## D10 Workspaces

**Recommend:** one workspace per environment, containing `lh_control`, `lh_landing`, `lh_bronze`, `lh_silver` and `lh_gold`, all with schemas enabled.

**Why:** Variable Library access and shared sessions only work within a workspace. Separate lakehouses still let us restrict access and set retention by layer.

**Catch:** anyone with a Contributor role can read every layer. Consumers therefore get no workspace role. If analysts need to work freely in Fabric, add a separate consumption workspace with shortcuts to Gold.

## D11 Failure handling

**Recommend:** a failed node blocks only what depends on it. Everything else completes, and the pipeline then reports failure.

**Why:** one bad CRM file shouldn't stop finance reporting.

**Cost:** Gold can be partly fresh. Consumers need to see freshness per table, and the audit tables provide that.

## D12 Running on a small capacity

The capacity is F8 at most, usually F2, and paused when idle ([Q7](04-open-questions.md#q7-fabric-tenant-and-git-host)). Microsoft's [published Spark limits](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-job-concurrency-and-queueing):

| SKU | Spark cores | Maximum with bursting | Jobs that can queue |
|---|---|---|---|
| F2 | 4 | 20 | 4 |
| F8 | 16 | 48 | 8 |

**Recommend:**

1. **One shared Spark session per run.** Plan, execute and finalise use the same session tag, so a run doesn't compete with itself for cores.
2. **A small custom Spark pool**, starting from a single node.
3. **Parallelism set per environment.** `runMultiple` and the ingestion `ForEach` read their limits from config, starting low (about 4) on F2.
4. **Stagger the environments.** All four share these cores, so Test and UAT run on demand rather than on a schedule.
5. **Every run catches up.** The planner loads everything since the last successful batch, so runs missed while paused repair themselves.

**Cost:** runs take longer than on a bigger capacity, and heavy Dev work can still slow Prod. A separate Prod capacity is the only full fix.

**Pausing has two catches.** Nothing on the capacity is available while it's paused, including Gold. Pausing also bills any smoothed usage still outstanding, so it saves less than it appears to. See [Q13](04-open-questions.md#q13-when-is-the-capacity-running).

## D13 Preparing for open source

**Recommend:** this repo holds only the framework, with made-up examples and test data. Your organisation's real config, SQL and connection names go in a separate private repo that installs `fabric_framework` as a versioned package.

| Option | For | Against |
|---|---|---|
| One repo, clean it up later | Simplest now | Git history would expose source names, schemas and PII column names |
| **Two repos once real sources arrive** | Safe to publish; proves the framework is reusable | Two release cycles to manage |

**When:** one repo is fine through Phase 2, as it uses only sample data. Split before the first real source is added in Phase 3.
