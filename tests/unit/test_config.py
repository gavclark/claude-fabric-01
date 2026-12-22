from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from fabric_framework.config import (
    Entity,
    TransformStep,
    config_version,
    load_entities,
)
from fabric_framework.errors import ConfigError

EXAMPLES = Path(__file__).parents[2] / "examples"


def write(folder: Path, name: str, content) -> None:
    file = folder / "entities" / f"{name}.yml"
    file.parent.mkdir(exist_ok=True)
    text = content if isinstance(content, str) else yaml.safe_dump(content)
    file.write_text(text, encoding="utf-8")


def test_examples_are_valid():
    assert [e.entity for e in load_entities(EXAMPLES)] == ["crm.customer"]


def test_unknown_setting_is_rejected(customer):
    customer["bussiness_key"] = ["id"]
    with pytest.raises(ValidationError, match="Extra inputs"):
        Entity.model_validate(customer)


@pytest.mark.parametrize("name", ["customer", "CRM.customer", "crm.a.b", "crm.a'b"])
def test_bad_entity_names_are_rejected(customer, name):
    customer["entity"] = name
    with pytest.raises(ValidationError):
        Entity.model_validate(customer)


@pytest.mark.parametrize(
    ("steps", "message"),
    [
        ([{"trim": ["nope"]}], "step 1 .trim. uses unknown columns"),
        ([{"rename": {"id": "key"}}, {"trim": ["id"]}], "step 2 .trim."),
        ([{"rename": {"id": "STATUS"}}], "duplicate column names"),
        ([{"drop": ["id", "name"]}], "business_key is not in the Silver columns"),
        ([{"cast": {"id": "number"}}], "not a supported type"),
        ([{"trim": ["id"], "drop": ["name"]}], "exactly one transform"),
        ([{"rename": {"id": "_batch_id"}}], "reserved by the framework"),
        ([], "personal columns must be redacted or dropped"),
        ([{"rename": {"name": "full_name"}}], r"\['full_name'\]"),
    ],
)
def test_bad_transforms_are_rejected(customer, steps, message):
    customer["silver"]["transforms"] = steps
    with pytest.raises(ValidationError, match=message):
        Entity.model_validate(customer)


def test_dropping_a_personal_column_is_enough(customer):
    customer["silver"]["transforms"] = [{"drop": ["name"]}]
    assert Entity.model_validate(customer)


def test_non_english_column_names_are_allowed(customer):
    customer["source"]["columns"].append("氏名")
    assert Entity.model_validate(customer)


def test_all_problems_are_reported_together(customer, tmp_path):
    write(tmp_path, "a", customer | {"owner": ""})
    write(tmp_path, "b", "entity: [unclosed")
    with pytest.raises(ConfigError) as error:
        load_entities(tmp_path)
    assert "owner" in str(error.value)
    assert "not valid YAML" in str(error.value)


def test_duplicate_entities_are_rejected(customer, tmp_path):
    write(tmp_path, "a", customer)
    write(tmp_path, "b", customer)
    with pytest.raises(ConfigError, match="defined twice"):
        load_entities(tmp_path)


def test_unknown_dependency_is_rejected(customer, tmp_path):
    write(tmp_path, "a", customer | {"depends_on": ["crm.missing"]})
    with pytest.raises(ConfigError, match="unknown entity 'crm.missing'"):
        load_entities(tmp_path)


def test_circular_dependencies_are_rejected(customer, tmp_path):
    write(tmp_path, "a", customer | {"entity": "x.a", "depends_on": ["x.b"]})
    write(tmp_path, "b", customer | {"entity": "x.b", "depends_on": ["x.a"]})
    with pytest.raises(ConfigError, match="circular depends_on"):
        load_entities(tmp_path)


def test_empty_config_folder_is_an_error(tmp_path):
    with pytest.raises(ConfigError, match="no .yml files"):
        load_entities(tmp_path)


def test_version_changes_with_content(customer):
    before = config_version([Entity.model_validate(customer)])
    assert before == config_version([Entity.model_validate(customer)])
    customer["owner"] = "someone-else"
    assert before != config_version([Entity.model_validate(customer)])


def test_every_transform_in_the_schema_is_implemented():
    from fabric_framework.transforms import TRANSFORMS

    assert set(TransformStep.model_fields) == set(TRANSFORMS)
