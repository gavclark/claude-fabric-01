import pytest

from fabric_framework.config import Entity
from fabric_framework.errors import ConfigError
from fabric_framework.planner import build_plan, describe_plan


@pytest.fixture
def entities(customer) -> list[Entity]:
    def make(name, depends_on=()):
        changes = {"entity": name, "depends_on": list(depends_on)}
        return Entity.model_validate(customer | changes)

    return [
        make("erp.line", ["erp.header"]),
        make("erp.header"),
        make("crm.customer"),
    ]


def test_every_node_comes_after_its_upstream(entities):
    plan = build_plan(entities)
    position = {node.node_id: number for number, node in enumerate(plan)}
    assert len(plan) == 6
    for node in plan:
        assert all(position[up] < position[node.node_id] for up in node.upstream)
    assert position["erp.header:silver"] < position["erp.line:silver"]


def test_selection_by_pattern(entities):
    assert {n.entity for n in build_plan(entities, "erp.*")} == {
        "erp.line",
        "erp.header",
    }


def test_single_layer_ignores_nodes_outside_the_run(entities):
    (node,) = build_plan(entities, "erp.line", ["silver"])
    assert node.node_id == "erp.line:silver"
    assert node.upstream == ()


def test_nothing_selected_is_an_error(entities):
    with pytest.raises(ConfigError, match="nothing to run"):
        build_plan(entities, "typo.*")


def test_unknown_layer_is_an_error(entities):
    with pytest.raises(ConfigError, match="unknown layers"):
        build_plan(entities, layers=["platinum"])


def test_description_lists_steps_in_order(entities):
    text = describe_plan(build_plan(entities, "crm.*"), entities)
    words = ["crm.customer:bronze", "trim", "cast", "redact", "merge on id"]
    assert [text.index(w) for w in words] == sorted(text.index(w) for w in words)
