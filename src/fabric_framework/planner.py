"""Works out what to run and in which order. Does not need Spark."""

from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from graphlib import TopologicalSorter

from fabric_framework.config import Entity
from fabric_framework.errors import ConfigError

LAYERS = ("bronze", "silver")


@dataclass(frozen=True)
class Node:
    """One entity in one layer.

    Attributes:
        entity: Entity name, for example ``crm.customer``.
        layer: ``bronze`` or ``silver``.
        upstream: IDs of nodes in the same run that must finish first.
    """

    entity: str
    layer: str
    upstream: tuple[str, ...] = ()

    @property
    def node_id(self) -> str:
        """Unique ID within a run."""
        return f"{self.entity}:{self.layer}"


def build_plan(
    entities: Sequence[Entity],
    selection: str = "*",
    layers: Sequence[str] = LAYERS,
) -> list[Node]:
    """Build the ordered list of nodes to run.

    Args:
        entities: All configured entities.
        selection: Entity name or pattern, for example ``crm.*``.
        layers: Layers to run.

    Returns:
        Nodes ordered so that every node comes after the ones it needs.

    Raises:
        ConfigError: If the selection matches nothing or a layer is unknown.
    """
    if unknown := set(layers) - set(LAYERS):
        raise ConfigError(f"unknown layers: {sorted(unknown)}")
    chosen = [e for e in entities if fnmatchcase(e.entity, selection)]
    if not chosen or not layers:
        raise ConfigError(f"nothing to run for entities '{selection}'")

    ids = {f"{e.entity}:{layer}" for e in chosen for layer in layers}
    nodes: dict[str, Node] = {}
    for entity in chosen:
        for layer in LAYERS:
            if layer not in layers:
                continue
            needs = []
            if layer == "silver":
                needs = [f"{entity.entity}:bronze"]
                needs += [f"{name}:silver" for name in entity.depends_on]
            # Anything outside this run is taken as it stands.
            upstream = tuple(need for need in needs if need in ids)
            node = Node(entity.entity, layer, upstream)
            nodes[node.node_id] = node

    order = TopologicalSorter({key: node.upstream for key, node in nodes.items()})
    return [nodes[key] for key in order.static_order()]


def describe_plan(plan: Sequence[Node], entities: Sequence[Entity]) -> str:
    """Describe a plan in plain text, including every transform in order."""
    by_name = {e.entity: e for e in entities}
    lines = []
    for number, node in enumerate(plan, start=1):
        after = f"  (after {', '.join(node.upstream)})" if node.upstream else ""
        lines.append(f"{number}. {node.node_id}{after}")
        if node.layer == "silver":
            entity = by_name[node.entity]
            for step in entity.silver.transforms:
                detail = step.model_dump(exclude_none=True)[step.name]
                lines.append(f"     - {step.name}: {detail}")
            lines.append(f"     - merge on {', '.join(entity.business_key)}")
    return "\n".join(lines)
