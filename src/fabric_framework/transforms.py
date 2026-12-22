"""The transform registry: plain functions, looked up by name.

To add a transform, add a function to ``TRANSFORMS``, a field with the same name
to ``TransformStep`` in ``config.py``, a test and a line in the docs.
"""

from collections.abc import Callable

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from fabric_framework.config import Deduplicate, Entity
from fabric_framework.errors import DataError

REDACTED = "***"


def rename(df: DataFrame, params: dict[str, str], entity: Entity) -> DataFrame:
    """Rename columns."""
    return df.withColumnsRenamed(params)


def trim(df: DataFrame, params: list[str], entity: Entity) -> DataFrame:
    """Remove spaces from both ends. Text that is then empty becomes null."""
    return df.withColumns({c: F.nullif(F.trim(c), F.lit("")) for c in params})


def cast(df: DataFrame, params: dict[str, str], entity: Entity) -> DataFrame:
    """Convert types. Fails if any value can't be converted."""
    checks = [
        F.count_if(F.col(c).isNotNull() & F.col(c).try_cast(t).isNull()).alias(c)
        for c, t in params.items()
    ]
    failures = {c: n for c, n in df.agg(*checks).first().asDict().items() if n}
    if failures:
        detail = ", ".join(f"{c} to {params[c]}: {n}" for c, n in failures.items())
        raise DataError(f"values that can't be converted ({detail})")
    return df.withColumns({c: F.col(c).try_cast(t) for c, t in params.items()})


def redact(df: DataFrame, params: list[str], entity: Entity) -> DataFrame:
    """Replace every value with a fixed marker. Nulls stay null."""
    return df.withColumns(
        {c: F.when(F.col(c).isNotNull(), F.lit(REDACTED)) for c in params}
    )


def drop(df: DataFrame, params: list[str], entity: Entity) -> DataFrame:
    """Remove columns."""
    return df.drop(*params)


def deduplicate(df: DataFrame, params: Deduplicate, entity: Entity) -> DataFrame:
    """Keep the first row per business key in the configured order."""
    column = F.col(params.order_by)
    if params.direction == "desc":
        order = column.desc_nulls_last()
    else:
        order = column.asc_nulls_last()
    # Ties are broken on the whole row, so a re-run always keeps the same one.
    window = Window.partitionBy(*entity.business_key).orderBy(order, row_hash(df))
    ranked = df.withColumn("_rank", F.row_number().over(window))
    return ranked.filter("_rank = 1").drop("_rank")


def row_hash(df: DataFrame):
    """Return a hash of every business column, used to detect changes."""
    columns = sorted(c for c in df.columns if not c.startswith("_"))
    as_json = F.to_json(F.struct(*columns), {"ignoreNullFields": "false"})
    return F.sha2(as_json, 256)


TRANSFORMS: dict[str, Callable[..., DataFrame]] = {
    "rename": rename,
    "trim": trim,
    "cast": cast,
    "redact": redact,
    "drop": drop,
    "deduplicate": deduplicate,
}
