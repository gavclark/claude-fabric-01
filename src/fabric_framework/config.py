"""Entity configuration: the YAML schema and its validation."""

import hashlib
import json
import re
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from fabric_framework.errors import ConfigError

FRAMEWORK_COLUMNS = (
    "_batch_id",
    "_extract_ts",
    "_source_file",
    "_row_hash",
    "_is_deleted",
)

_CAST_TYPE = re.compile(
    r"string|int|bigint|double|boolean|date|timestamp|decimal\(\d{1,2},\d{1,2}\)"
)


def _check_column(name: str) -> str:
    if name.lower() in FRAMEWORK_COLUMNS:
        raise ValueError(f"'{name}' is reserved by the framework")
    return name


def _check_cast_type(name: str) -> str:
    if not _CAST_TYPE.fullmatch(name):
        raise ValueError(f"'{name}' is not a supported type")
    return name


EntityName = Annotated[
    str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
]
Column = Annotated[
    str,
    StringConstraints(pattern=r"^[^\W\d]\w*$"),
    AfterValidator(_check_column),
]
Columns = Annotated[list[Column], Field(min_length=1)]
CastType = Annotated[str, AfterValidator(_check_cast_type)]


class _Model(BaseModel):
    """Base model that rejects unknown keys, so typing mistakes are caught."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class CsvSource(_Model):
    """Delimited text files: CSV, TSV, PSV and similar."""

    pattern: Literal["csv"]
    columns: Columns
    delimiter: Annotated[str, Field(min_length=1, max_length=1)] = ","
    encoding: str = "UTF-8"
    multiline: bool = False


class Deduplicate(_Model):
    """Keep one row per business key: the first one in this order."""

    order_by: Column
    direction: Literal["asc", "desc"] = "desc"


class TransformStep(_Model):
    """One transform. Exactly one of the fields must be set."""

    rename: dict[Column, Column] | None = None
    trim: Columns | None = None
    cast: dict[Column, CastType] | None = None
    redact: Columns | None = None
    drop: Columns | None = None
    deduplicate: Deduplicate | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> "TransformStep":
        if len(self.model_dump(exclude_none=True)) != 1:
            raise ValueError("each step must contain exactly one transform")
        return self

    @property
    def name(self) -> str:
        """Name of the transform, for example ``trim``."""
        return next(iter(self.model_dump(exclude_none=True)))

    @property
    def params(self):
        """Parameters of the transform."""
        return getattr(self, self.name)

    def used_columns(self) -> list[str]:
        """Columns that must exist before this step runs."""
        if self.deduplicate:
            return [self.deduplicate.order_by]
        return list(self.params)


class Silver(_Model):
    """How Bronze rows become Silver rows."""

    transforms: list[TransformStep] = []


class Entity(_Model):
    """One source entity and how to load it."""

    entity: EntityName
    owner: Annotated[str, Field(min_length=1)]
    source: CsvSource
    business_key: Columns
    personal_columns: list[Column] = []
    depends_on: list[EntityName] = []
    silver: Silver = Silver()

    @property
    def source_name(self) -> str:
        """Part of the name before the dot."""
        return self.entity.split(".")[0]

    @property
    def table_name(self) -> str:
        """Part of the name after the dot."""
        return self.entity.split(".")[1]

    @model_validator(mode="after")
    def _check_columns(self) -> "Entity":
        """Follow the columns through every step to find mistakes early."""
        columns = self.source.columns
        lowered = [c.lower() for c in columns]
        if len(set(lowered)) != len(lowered):
            raise ValueError("source.columns contains duplicates (case is ignored)")
        if unknown := set(self.personal_columns) - set(columns):
            raise ValueError(
                f"personal_columns not in source.columns: {sorted(unknown)}"
            )

        current = list(columns)
        exposed = set(self.personal_columns)
        for number, step in enumerate(self.silver.transforms, start=1):
            where = f"silver.transforms step {number} ({step.name})"
            if missing := [c for c in step.used_columns() if c not in current]:
                raise ValueError(f"{where} uses unknown columns: {missing}")
            if step.rename:
                current = [step.rename.get(c, c) for c in current]
                exposed = {step.rename.get(c, c) for c in exposed}
                if len({c.lower() for c in current}) != len(current):
                    raise ValueError(f"{where} creates duplicate column names")
            elif step.redact:
                exposed -= set(step.redact)
            elif step.drop:
                current = [c for c in current if c not in step.drop]
                exposed -= set(step.drop)

        if missing := [c for c in self.business_key if c not in current]:
            raise ValueError(f"business_key is not in the Silver columns: {missing}")
        if exposed:
            raise ValueError(
                "personal columns must be redacted or dropped before Silver: "
                f"{sorted(exposed)}"
            )
        return self


def load_entities(config_dir: Path) -> list[Entity]:
    """Load and validate every entity file under ``{config_dir}/entities``.

    Args:
        config_dir: Folder that contains the ``entities`` folder.

    Returns:
        The entities, sorted by name.

    Raises:
        ConfigError: If anything is invalid. The message lists every problem.
    """
    files = sorted((Path(config_dir) / "entities").rglob("*.yml"))
    if not files:
        raise ConfigError(f"no .yml files found under {config_dir}/entities")

    problems: list[str] = []
    entities: dict[str, Entity] = {}
    for file in files:
        try:
            content = yaml.safe_load(file.read_text(encoding="utf-8"))
            entity = Entity.model_validate(content)
        except yaml.YAMLError as error:
            problems.append(f"{file}: not valid YAML: {error}")
        except ValidationError as error:
            for item in error.errors():
                place = ".".join(str(part) for part in item["loc"]) or "entity"
                problems.append(f"{file}: {place}: {item['msg']}")
        else:
            if entity.entity in entities:
                problems.append(f"{file}: '{entity.entity}' is defined twice")
            entities[entity.entity] = entity

    for entity in entities.values():
        for name in entity.depends_on:
            # Only report unknown names when every file loaded, to avoid noise.
            if name not in entities and not problems:
                problems.append(f"{entity.entity}: depends_on unknown entity '{name}'")
    try:
        TopologicalSorter({e.entity: e.depends_on for e in entities.values()}).prepare()
    except CycleError as error:
        problems.append(f"circular depends_on: {' -> '.join(error.args[1])}")

    if problems:
        raise ConfigError("\n".join(problems))
    return sorted(entities.values(), key=lambda e: e.entity)


def config_version(entities: list[Entity]) -> str:
    """Return a short hash that changes whenever any configuration changes."""
    content = json.dumps([e.model_dump(mode="json") for e in entities], sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()[:16]
