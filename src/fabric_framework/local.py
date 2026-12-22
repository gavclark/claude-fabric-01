"""A local Spark session with Delta, for tests and the Docker demo."""

from delta import configure_spark_with_delta_pip
from pyspark.sql import SparkSession


def local_session() -> SparkSession:
    """Create a small Spark session. Fabric notebooks already have one."""
    builder = (
        SparkSession.builder.master("local[2]")
        .appName("fabric-framework")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .config("spark.driver.memory", "1g")
        # Start faster: these jobs are too short to benefit from full optimisation.
        .config(
            "spark.driver.extraJavaOptions",
            "-XX:TieredStopAtLevel=1 -XX:+UseSerialGC",
        )
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.databricks.delta.snapshotPartitions", "2")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
    )
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    spark.sparkContext.setLogLevel("OFF")
    return spark
