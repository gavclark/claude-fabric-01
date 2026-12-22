"""Loads one batch into Bronze or Silver. Safe to run again for any batch."""

import re
from dataclasses import dataclass
from functools import reduce

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from fabric_framework.config import FRAMEWORK_COLUMNS, Entity
from fabric_framework.errors import DataError
from fabric_framework.lake import Lake
from fabric_framework.landing import Batch, list_files
from fabric_framework.transforms import TRANSFORMS, row_hash


@dataclass(frozen=True)
class LoadResult:
    """What happened when one batch was loaded."""

    rows_read: int
    rows_written: int
    warnings: tuple[str, ...] = ()


def _safe_names(columns: list[str]) -> list[str]:
    """Make column names valid for Delta, for example ``Cust ID`` to ``Cust_ID``."""
    names = [re.sub(r"\W", "_", column.strip()) for column in columns]
    names = [f"_{name}" if name[:1].isdigit() else name for name in names]
    lowered = [name.lower() for name in names]
    if len(set(lowered)) != len(lowered) or set(lowered) & set(FRAMEWORK_COLUMNS):
        raise DataError("file header has duplicate or reserved column names")
    return names


def _read_csv(spark: SparkSession, entity: Entity, file: str) -> DataFrame:
    """Read one file as text columns. Rows with the wrong shape cause a failure."""
    source = entity.source
    df = spark.read.csv(
        file,
        header=True,
        inferSchema=False,
        mode="FAILFAST",
        sep=source.delimiter,
        encoding=source.encoding,
        multiLine=source.multiline,
        escape='"',
    )
    df = df.toDF(*_safe_names(df.columns))
    present = {column.lower() for column in df.columns}
    missing = [c for c in source.columns if c.lower() not in present]
    if missing:
        raise DataError(f"columns missing from the file: {missing}")
    return df.withColumn("_source_file", F.lit(file.rsplit("/", 1)[-1]))


def load_bronze(
    spark: SparkSession, lake: Lake, entity: Entity, batch: Batch
) -> LoadResult:
    """Copy a landed batch into Bronze, replacing it if it is already there."""
    files = list_files(spark, lake, entity.entity, batch)
    if not files:
        raise DataError(f"batch {batch.batch_id} contains no files")

    # Each file is read by itself: columns may be in a different order.
    frames = [_read_csv(spark, entity, file) for file in files]
    df = reduce(lambda a, b: a.unionByName(b, allowMissingColumns=True), frames)
    expected = {c.lower() for c in entity.source.columns} | set(FRAMEWORK_COLUMNS)
    extra = [c for c in df.columns if c.lower() not in expected]

    df = df.withColumns(
        {"_batch_id": F.lit(batch.batch_id), "_extract_ts": F.lit(batch.extract_ts)}
    )
    path = lake.table("bronze", entity.entity)
    this_batch = f"_batch_id = '{batch.batch_id}'"
    (
        df.write.format("delta")
        .mode("overwrite")
        .option("replaceWhere", this_batch)
        .option("mergeSchema", "true")
        .save(path)
    )
    rows = spark.read.format("delta").load(path).filter(this_batch).count()
    warnings = (f"new columns not in config: {extra}",) if extra else ()
    return LoadResult(rows, rows, warnings)


def load_silver(
    spark: SparkSession, lake: Lake, entity: Entity, batch: Batch
) -> LoadResult:
    """Transform one Bronze batch and merge it into Silver on the business key."""
    bronze = spark.read.format("delta").load(lake.table("bronze", entity.entity))
    bronze = bronze.filter(F.col("_batch_id") == batch.batch_id)
    df = bronze.select(*entity.source.columns, "_batch_id", "_extract_ts")
    for step in entity.silver.transforms:
        df = TRANSFORMS[step.name](df, step.params, entity)
    df = df.withColumns({"_row_hash": row_hash(df), "_is_deleted": F.lit(False)})

    df = df.persist()
    try:
        _check_business_key(df, entity.business_key)
        written = _merge(spark, df, lake.table("silver", entity.entity), entity)
    finally:
        df.unpersist()
    return LoadResult(bronze.count(), written)


def _check_business_key(df: DataFrame, keys: list[str]) -> None:
    has_null = reduce(lambda a, b: a | b, [F.col(key).isNull() for key in keys])
    if empty := df.filter(has_null).count():
        raise DataError(f"{empty} rows have an empty business key {keys}")
    if repeated := df.groupBy(*keys).count().filter("count > 1").count():
        raise DataError(
            f"{repeated} business keys {keys} appear more than once; "
            "add a deduplicate step"
        )


def _merge(spark: SparkSession, df: DataFrame, path: str, entity: Entity) -> int:
    """Merge rows into Silver and return how many were inserted or updated."""
    if not DeltaTable.isDeltaTable(spark, path):
        df.limit(0).write.format("delta").save(path)
    same_key = " AND ".join(f"t.`{key}` = s.`{key}`" for key in entity.business_key)
    # An older batch that arrives late must not overwrite newer data.
    newer = (
        "s._extract_ts > t._extract_ts OR "
        "(s._extract_ts = t._extract_ts AND s._row_hash <> t._row_hash)"
    )
    target = DeltaTable.forPath(spark, path)
    (
        target.alias("t")
        .merge(df.alias("s"), same_key)
        .withSchemaEvolution()
        .whenMatchedUpdateAll(condition=newer)
        .whenNotMatchedInsertAll()
        .execute()
    )
    metrics = target.history(1).select("operationMetrics").first()[0]
    return int(metrics["numTargetRowsInserted"]) + int(metrics["numTargetRowsUpdated"])
