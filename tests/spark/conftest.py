from datetime import UTC, datetime
from pathlib import Path

import pytest

from fabric_framework.config import Entity
from fabric_framework.lake import Lake
from fabric_framework.landing import land_local_file
from fabric_framework.local import local_session
from fabric_framework.runner import run

HEADER = "id,name,status,modified_at"


@pytest.fixture(scope="session")
def spark():
    session = local_session()
    yield session
    session.stop()


class Demo:
    """A temporary lake with short helpers for landing, running and reading."""

    def __init__(self, spark, folder: Path, config: dict):
        self.spark = spark
        self.folder = folder
        self.lake = Lake.local(str(folder / "lake"))
        self.config = config

    @property
    def entity(self) -> Entity:
        return Entity.model_validate(self.config)

    def land(self, day: int, *rows: str, header: str = HEADER, encoding="utf-8"):
        file = self.folder / f"day{day}.csv"
        file.write_text("\n".join([header, *rows]) + "\n", encoding=encoding)
        when = datetime(2026, 12, day, tzinfo=UTC)
        return land_local_file(self.lake, self.entity.entity, file, when)

    def run(self, **options):
        return run(self.spark, self.lake, [self.entity], **options)

    def table(self, layer: str):
        path = self.lake.table(layer, self.entity.entity)
        return self.spark.read.format("delta").load(path)

    def audit(self, name: str):
        return self.spark.read.format("delta").load(self.lake.audit_table(name))

    def silver(self) -> dict:
        """Silver as {id: status}."""
        return {row.id: row.status for row in self.table("silver").collect()}

    def error(self, run_id: str) -> str:
        results = self.audit("node_result").filter(f"run_id = '{run_id}'")
        return results.filter("status = 'failed'").first().error_summary


@pytest.fixture
def demo(spark, tmp_path, customer) -> Demo:
    return Demo(spark, tmp_path, customer)
