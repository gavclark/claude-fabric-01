# Configuration

Each source entity has one YAML file under `entities/{source}/`. The [example](../examples/entities/crm/customer.yml) is a good starting point.

## Add an entity

1. Copy `examples/entities/crm/customer.yml` to `examples/entities/{source}/{name}.yml`.
2. Change `entity`, `owner`, `columns` and `business_key` to match your file.
3. List every column that holds personal data in `personal_columns`.
4. Write the transforms, in the order they should run.
5. Check it:

   ```powershell
   docker compose run --rm app fabric-framework validate
   ```

6. Read the plan and confirm it does what you expect:

   ```powershell
   docker compose run --rm app fabric-framework plan --entities source.name
   ```

7. Land a sample file and run it, as in [Getting started](getting-started.md).
8. Open a pull request. CI repeats the check, and a mistake fails the build.

> Don't put real source names, columns or data in this repository, because it may become public. Use another folder and pass it with `--config`.

## Settings

| Setting | Required | Meaning |
|---|---|---|
| `entity` | Yes | `source.name`, in lower case. Also names the tables. |
| `owner` | Yes | Team responsible for the data |
| `source.pattern` | Yes | `csv` is the only one so far |
| `source.columns` | Yes | Columns to expect, and to pass on to Silver |
| `source.delimiter` | No | Default `,`. Use `"\t"` for TSV and `"\|"` for PSV. |
| `source.encoding` | No | Default `UTF-8` |
| `source.multiline` | No | `true` if quoted values contain line breaks |
| `business_key` | Yes | Columns that identify a row, using their **Silver** names |
| `personal_columns` | No | Columns with personal data, using their **source** names |
| `depends_on` | No | Entities whose Silver load must finish first |
| `silver.transforms` | No | Steps to run, in order |

An unknown setting is an error, so spelling mistakes are caught.

### Column names

Characters that Delta doesn't allow become `_`, so a `Cust ID` column in the file is `Cust_ID` in config.

## Transforms

| Transform | Example | What it does |
|---|---|---|
| `rename` | `rename: {CustID: customer_id}` | Renames columns |
| `trim` | `trim: [status]` | Removes spaces at both ends. Empty text becomes null. |
| `cast` | `cast: {id: int}` | Changes type. The load fails if any value doesn't fit. |
| `redact` | `redact: [email]` | Replaces values with `***`. Nulls stay null. |
| `drop` | `drop: [notes]` | Removes columns |
| `deduplicate` | `deduplicate: {order_by: modified_at}` | Keeps one row per business key: the latest, or the earliest with `direction: asc` |

Types for `cast`: `string`, `int`, `bigint`, `double`, `boolean`, `date`, `timestamp` and `decimal(p,s)`.

Cast a date **before** using it in `deduplicate`. Otherwise it's sorted as text.

## Rules the framework enforces

- Every personal column must be redacted or dropped. Bronze still holds the original values, so restrict access to it.
- The business key can't be empty or repeated in Silver. Add `deduplicate` if a file can contain several versions of a row.
- A column missing from the file fails the load.
- A new column in the file is kept in Bronze and raises a warning. It reaches Silver once you add it to `source.columns`.

## Limits in this version

- Files are treated as **new and changed rows**. A row missing from a later file is *not* marked as deleted.
- Adding a column to Silver doesn't fill in older rows. To do that, run Silver again with `--force`, though only the latest version of each row is updated.
