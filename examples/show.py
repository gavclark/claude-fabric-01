"""Print the example Silver table and the audit results from the local lake."""

from fabric_framework.lake import Lake
from fabric_framework.local import local_session

lake = Lake.local("/app/.lake")
spark = local_session()

silver = spark.read.format("delta").load(lake.table("silver", "crm.customer"))
silver.orderBy("customer_id").drop("_batch_id", "_row_hash").show(truncate=False)

results = spark.read.format("delta").load(lake.audit_table("node_result"))
results.orderBy("started_at").select(
    "node_id", "status", "batches", "rows_read", "rows_written", "error_summary"
).show(100, truncate=False)
