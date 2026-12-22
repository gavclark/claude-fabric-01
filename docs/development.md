# Development

## Set up

1. Install [uv](https://docs.astral.sh/uv/) and Docker Desktop.
2. Install the dependencies. uv uses Python 3.13, the same as Fabric.

   ```powershell
   uv sync
   ```

## Before you push

1. Format and lint:

   ```powershell
   uv run ruff format .
   ```

   ```powershell
   uv run ruff check .
   ```

2. Run the unit tests. They take seconds and don't need Java:

   ```powershell
   uv run pytest tests/unit
   ```

3. Run the Spark tests in Docker:

   ```powershell
   docker compose build
   ```

   ```powershell
   docker compose run --rm app pytest -n 3 tests/spark
   ```

   `-n 3` runs three at a time. Each needs about 1.5 GB of memory, so use a lower number on a small machine.

4. Update the docs and `CHANGELOG.md`, then push to `dev`.

## How the code fits together

| Module | Job | Needs Spark |
|---|---|---|
| `config` | YAML schema and checks | No |
| `planner` | What to run, and in what order | No |
| `lake` | Where tables and files live | No |
| `landing` | Finds landed batches and files | Yes |
| `transforms` | The transform functions | Yes |
| `layers` | Loads one batch into Bronze or Silver | Yes |
| `audit` | Reads and writes the audit tables | Yes |
| `runner` | Runs the plan and handles failures | Yes |
| `local` | Spark session for Docker only | Yes |
| `cli` | Command line | Only for `run` |

## Add a transform

1. Add a function to `transforms.py` and to `TRANSFORMS`.
2. Add a field with the same name to `TransformStep` in `config.py`. If it adds or removes columns, update `_check_columns` too.
3. Add tests, a line in [configuration.md](configuration.md) and a changelog entry.

## Versions

`pyspark` 4.1.1 and `delta-spark` 4.2.0 match Fabric Runtime 2.0. Change them only when moving to a new Fabric runtime.
