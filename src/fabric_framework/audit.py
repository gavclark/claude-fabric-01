"""Audit tables. Rows are only ever added, so parallel writers never conflict."""

from datetime import UTC, datetime

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession

from fabric_framework.config import Entity
from fabric_framework.lake import Lake
from fabric_framework.landing import Batch
from fabric_framework.planner import Node

TABLES = {
    "config_snapshot": (
        "config_version string, git_commit string, recorded_at timestamp, "
        "entity string, config_json string"
    ),
    "run": (
        "run_id string, status string, config_version string, git_commit string, "
        "selection string, force boolean, recorded_at timestamp"
    ),
    "run_plan": (
        "run_id string, node_id string, position int, entity string, layer string, "
        "recorded_at timestamp"
    ),
    "node_result": (
        "run_id string, node_id string, entity string, layer string, status string, "
        "batches int, rows_read bigint, rows_written bigint, error_summary string, "
        "started_at timestamp, finished_at timestamp"
    ),
    "load_state": (
        "entity string, layer string, batch_id string, extract_ts timestamp, "
        "run_id string, recorded_at timestamp"
    ),
    "notification": (
        "run_id string, node_id string, severity string, message string, "
        "recorded_at timestamp, sent_at timestamp"
    ),
}


class Audit:
    """Reads and writes the audit tables for one run."""

    def __init__(self, spark: SparkSession, lake: Lake, run_id: str):
        """Create a writer whose rows all carry the same run ID."""
        self.spark = spark
        self.lake = lake
        self.run_id = run_id

    def read(self, table: str) -> DataFrame:
        """Return an audit table, or an empty one if nothing was written yet."""
        path = self.lake.audit_table(table)
        if DeltaTable.isDeltaTable(self.spark, path):
            return self.spark.read.format("delta").load(path)
        return self.spark.createDataFrame([], TABLES[table])

    def _append(self, table: str, rows: list[dict]) -> None:
        if not rows:
            return
        now = datetime.now(UTC)
        rows = [{"run_id": self.run_id, "recorded_at": now} | row for row in rows]
        names = [column.split()[0] for column in TABLES[table].split(", ")]
        values = [tuple(row.get(name) for name in names) for row in rows]
        df = self.spark.createDataFrame(values, TABLES[table]).coalesce(1)
        df.write.format("delta").mode("append").save(self.lake.audit_table(table))

    def record_config(
        self, version: str, git_commit: str, entities: list[Entity]
    ) -> None:
        """Store the configuration, once per version and commit."""
        known = self.read("config_snapshot").filter(f"config_version = '{version}'")
        if known.where(known.git_commit == git_commit).isEmpty():
            self._append(
                "config_snapshot",
                [
                    {
                        "config_version": version,
                        "git_commit": git_commit,
                        "entity": entity.entity,
                        "config_json": entity.model_dump_json(),
                    }
                    for entity in entities
                ],
            )

    def record_run(self, status: str, **details) -> None:
        """Record a change of run status."""
        self._append("run", [{"status": status, **details}])

    def record_plan(self, plan: list[Node]) -> None:
        """Record what is about to run, before any work starts."""
        self._append(
            "run_plan",
            [
                {
                    "node_id": node.node_id,
                    "position": position,
                    "entity": node.entity,
                    "layer": node.layer,
                }
                for position, node in enumerate(plan, start=1)
            ],
        )

    def record_node(self, node: Node, **details) -> None:
        """Record the final result of a node."""
        ids = {"node_id": node.node_id, "entity": node.entity, "layer": node.layer}
        self._append("node_result", [ids | details])

    def record_notifications(
        self, node: Node, severity: str, messages: list[str]
    ) -> None:
        """Record messages that someone should see. Sending them comes later."""
        self._append(
            "notification",
            [
                {"node_id": node.node_id, "severity": severity, "message": message}
                for message in messages
            ],
        )

    def record_loaded(self, node: Node, batch: Batch) -> None:
        """Record that a batch was loaded into a layer."""
        self._append(
            "load_state",
            [
                {
                    "entity": node.entity,
                    "layer": node.layer,
                    "batch_id": batch.batch_id,
                    "extract_ts": batch.extract_ts,
                }
            ],
        )

    def loaded_batches(self, entity: str, layer: str) -> set[Batch]:
        """Return the batches already loaded into a layer."""
        state = self.read("load_state")
        state = state.filter((state.entity == entity) & (state.layer == layer))
        rows = state.select("extract_ts", "batch_id").distinct().collect()
        # Spark returns local times without a time zone.
        return {Batch(row.extract_ts.astimezone(UTC), row.batch_id) for row in rows}
