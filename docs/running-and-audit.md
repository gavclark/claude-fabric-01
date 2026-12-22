# Running and audit

## Run options

Put `docker compose run --rm app` in front of each command.

| I want to | Command |
|---|---|
| Load everything new | `fabric-framework run` |
| Load one entity | `fabric-framework run --entities crm.customer` |
| Load one source | `fabric-framework run --entities "crm.*"` |
| Run one layer | `fabric-framework run --layers silver` |
| Load batches again | `fabric-framework run --entities crm.customer --force` |
| Use another config folder | `fabric-framework --config my-config run` |

Loading a batch again is safe. Bronze replaces that batch, and Silver updates only rows that changed.

To record which commit the config came from, set `GIT_COMMIT` first:

```powershell
$env:GIT_COMMIT = git rev-parse HEAD
```

## Landing folders

```text
Files/{source}/{name}/extract_ts=20261201T180000Z/batch_id={id}/
```

A batch is ignored until it contains an empty file called `_SUCCESS`. If you write to Landing yourself, create that file **last**.

Batches load in extract order. If an older one arrives late, it adds missing rows but never overwrites newer data.

## Node results

| Status | Meaning |
|---|---|
| `succeeded` | Loaded |
| `succeeded_with_warnings` | Loaded, but check the notifications |
| `skipped` | Nothing new |
| `failed` | See `error_summary` |
| `blocked` | Not attempted, because something it needs failed |

A failure blocks only what depends on it. The command returns exit code 1 if anything failed or was blocked.

## Fix a failure

1. Find the error:

   ```powershell
   docker compose run --rm app python examples/show.py
   ```

2. If the **config** was wrong, fix it and run again. Anything that didn't load is picked up automatically.
3. If the **file** was wrong, replace it inside its existing batch folder, keeping the same file name. Then run that entity with `--force`, which also replaces any copy already in Bronze:

   ```powershell
   docker compose run --rm app fabric-framework run --entities crm.customer --force
   ```

A bad batch stops that entity until it's dealt with, so later data can't quietly load around it. Landing a corrected copy as a *new* batch isn't enough, because the bad one would still be waiting.

Errors never contain data values, since they could be personal. For unexpected Spark errors you'll see only the error type.

## Audit tables

They are in `lh_control/Tables/audit/`. Rows are only added, never changed.

| Table | One row for each |
|---|---|
| `config_snapshot` | Entity, in each config version and commit |
| `run` | Change of run status. The latest row is current. |
| `run_plan` | Node planned, written before work starts |
| `node_result` | Node finished, with row counts and any error |
| `load_state` | Batch loaded into a layer |
| `notification` | Warning or error. `sent_at` stays empty, as nothing is sent yet. |

A node in `run_plan` without a row in `node_result` means the run crashed.
