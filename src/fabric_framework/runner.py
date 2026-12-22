"""Runs a plan, one node at a time, and records what happened."""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from pyspark.errors import PySparkException
from pyspark.sql import SparkSession

from fabric_framework.audit import Audit
from fabric_framework.config import Entity, config_version
from fabric_framework.errors import FrameworkError
from fabric_framework.lake import Lake
from fabric_framework.landing import Batch, list_batches
from fabric_framework.layers import load_bronze, load_silver
from fabric_framework.planner import LAYERS, Node, build_plan

logger = logging.getLogger(__name__)

SUCCEEDED = "succeeded"
WARNED = "succeeded_with_warnings"
SKIPPED = "skipped"
FAILED = "failed"
BLOCKED = "blocked"

_LOADERS = {"bronze": load_bronze, "silver": load_silver}


@dataclass(frozen=True)
class RunResult:
    """The outcome of a run.

    Attributes:
        run_id: ID used in every audit table.
        nodes: Status of each node, by node ID.
    """

    run_id: str
    nodes: dict[str, str]

    @property
    def succeeded(self) -> bool:
        """Whether nothing failed or was blocked."""
        return not {FAILED, BLOCKED} & set(self.nodes.values())


def run(
    spark: SparkSession,
    lake: Lake,
    entities: Sequence[Entity],
    selection: str = "*",
    layers: Sequence[str] = LAYERS,
    force: bool = False,
    git_commit: str = "unknown",
) -> RunResult:
    """Load every new batch of the selected entities.

    A failure blocks the nodes that depend on it. Everything else still runs.

    Args:
        spark: Spark session with Delta support.
        lake: Where the lakehouses are.
        entities: All configured entities.
        selection: Entity name or pattern, for example ``crm.*``.
        layers: Layers to run.
        force: Load batches again even if they were already loaded.
        git_commit: Commit that the configuration came from.

    Returns:
        The status of each node.
    """
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    entities = list(entities)
    by_name = {entity.entity: entity for entity in entities}
    plan = build_plan(entities, selection, layers)
    version = config_version(entities)

    audit = Audit(spark, lake, str(uuid.uuid4()))
    details = {
        "config_version": version,
        "git_commit": git_commit,
        "selection": selection,
        "force": force,
    }
    audit.record_config(version, git_commit, entities)
    audit.record_run("running", **details)
    audit.record_plan(plan)

    statuses: dict[str, str] = {}
    for node in plan:
        started_at = datetime.now(UTC)
        if any(statuses[up] in (FAILED, BLOCKED) for up in node.upstream):
            status, result = BLOCKED, {}
        else:
            status, result = _run_node(
                spark, lake, audit, by_name[node.entity], node, force
            )
        statuses[node.node_id] = status
        finished_at = datetime.now(UTC)
        audit.record_node(
            node,
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            **result,
        )
        logger.info("%s: %s", node.node_id, status)

    outcome = RunResult(audit.run_id, statuses)
    audit.record_run(SUCCEEDED if outcome.succeeded else FAILED, **details)
    return outcome


def _run_node(
    spark: SparkSession,
    lake: Lake,
    audit: Audit,
    entity: Entity,
    node: Node,
    force: bool,
) -> tuple[str, dict]:
    """Load a node's batches, oldest first, stopping at the first failure."""
    result = {"batches": 0, "rows_read": 0, "rows_written": 0}
    warnings: dict[str, None] = {}  # keeps order and removes repeats
    error = None
    try:
        for batch in _pending_batches(spark, lake, audit, node, force):
            loaded = _LOADERS[node.layer](spark, lake, entity, batch)
            audit.record_loaded(node, batch)
            result["batches"] += 1
            result["rows_read"] += loaded.rows_read
            result["rows_written"] += loaded.rows_written
            warnings.update(dict.fromkeys(loaded.warnings))
    except Exception as caught:  # noqa: BLE001 - one failure must not stop the run
        error = _safe_message(caught)
        logger.debug("%s failed", node.node_id, exc_info=True)

    audit.record_notifications(node, "warning", list(warnings))
    if error:
        audit.record_notifications(node, "error", [error])
        return FAILED, result | {"error_summary": error}
    if not result["batches"]:
        return SKIPPED, result
    return (WARNED if warnings else SUCCEEDED), result


def _pending_batches(
    spark: SparkSession, lake: Lake, audit: Audit, node: Node, force: bool
) -> list[Batch]:
    if node.layer == "bronze":
        batches = list_batches(spark, lake, node.entity)
    else:
        # Not from Landing, where old files may have been deleted.
        batches = sorted(audit.loaded_batches(node.entity, "bronze"))
    if force:
        return batches
    done = audit.loaded_batches(node.entity, node.layer)
    return [batch for batch in batches if batch not in done]


def _safe_message(error: Exception) -> str:
    """Describe an error without row values, which Spark's own messages can hold."""
    if isinstance(error, FrameworkError):
        return str(error)
    name = type(error).__name__
    condition = error.getCondition() if isinstance(error, PySparkException) else None
    return f"{name}: {condition}" if condition else name
