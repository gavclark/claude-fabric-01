"""Landing layer: raw files in a folder structure that describes itself.

``Files/{source}/{entity}/extract_ts=20261222T060000Z/batch_id={id}/``

A batch is only picked up once it contains an empty ``_SUCCESS`` file, so a
half-copied batch is never loaded.
"""

import hashlib
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pyspark.sql import SparkSession

from fabric_framework.errors import DataError
from fabric_framework.lake import Lake

READY_MARKER = "_SUCCESS"
_TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"
_BATCH_FOLDER = re.compile(r"extract_ts=(\d{8}T\d{6}Z)/batch_id=([A-Za-z0-9_-]+)$")


@dataclass(frozen=True, order=True)
class Batch:
    """One delivery of data for an entity. Sorts by extract time."""

    extract_ts: datetime
    batch_id: str


def _batch_folder(lake: Lake, entity: str, batch: Batch) -> str:
    stamp = batch.extract_ts.strftime(_TIMESTAMP_FORMAT)
    folder = lake.landing_folder(entity)
    return f"{folder}/extract_ts={stamp}/batch_id={batch.batch_id}"


def _hadoop(spark: SparkSession, path: str):
    """Return the Hadoop file system and path, which also work with OneLake."""
    hadoop_path = spark._jvm.org.apache.hadoop.fs.Path(path)
    file_system = hadoop_path.getFileSystem(spark._jsc.hadoopConfiguration())
    return file_system, hadoop_path


def list_batches(spark: SparkSession, lake: Lake, entity: str) -> list[Batch]:
    """List the complete batches of an entity, oldest first."""
    pattern = f"{lake.landing_folder(entity)}/*/*/{READY_MARKER}"
    file_system, path = _hadoop(spark, pattern)
    batches = []
    for status in file_system.globStatus(path) or []:
        folder = status.getPath().getParent().toString()
        match = _BATCH_FOLDER.search(folder)
        if not match:
            raise DataError(f"unexpected landing folder name: {folder}")
        extract_ts = datetime.strptime(match[1], _TIMESTAMP_FORMAT)
        batches.append(Batch(extract_ts.replace(tzinfo=UTC), match[2]))
    return sorted(batches)


def list_files(spark: SparkSession, lake: Lake, entity: str, batch: Batch) -> list[str]:
    """List the data files in a batch."""
    file_system, path = _hadoop(spark, _batch_folder(lake, entity, batch))
    files = [s.getPath() for s in file_system.listStatus(path) if s.isFile()]
    return sorted(
        file.toString() for file in files if not file.getName().startswith(("_", "."))
    )


def land_local_file(lake: Lake, entity: str, file: Path, extract_ts: datetime) -> Batch:
    """Copy a local file into Landing. For local use; Fabric uses a pipeline.

    Landing the same content with the same extract time again changes nothing.

    Args:
        lake: A lake on the local disk.
        entity: Entity name.
        file: File to copy.
        extract_ts: When the source was read. Must include a time zone.

    Returns:
        The landed batch.
    """
    extract_ts = extract_ts.astimezone(UTC).replace(microsecond=0)
    digest = hashlib.sha256(Path(file).read_bytes()).hexdigest()[:12]
    batch = Batch(extract_ts, digest)
    folder = Path(_batch_folder(lake, entity, batch))
    if not (folder / READY_MARKER).exists():
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, folder / Path(file).name)
        (folder / READY_MARKER).touch()
    return batch
