"""Ontology layer: the schema that decides what an agent may remember.

The core idea: constrain the memory's output space *before* extraction,
not after. Entity types declare the typed fields a node may carry, and
edge types declare which (source, target) type pairs may be connected.
Anything outside the schema simply cannot enter memory.

A practical sizing rule: about 10 entity types, 10 edge types, and 10
fields per type is plenty. Start with 3-4 of each and expand only when
retrieval actually fails.
"""

from dataclasses import dataclass
from typing import Tuple


def _type_ok(value, expected):
    """Strict type check: bool never satisfies int, int may satisfy float."""
    if expected is bool:
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if expected is float:
        return isinstance(value, (int, float))
    return isinstance(value, expected)


@dataclass(frozen=True)
class FieldSpec:
    """A single typed attribute on an entity type."""
    name: str
    type: type                 # str, int, float, bool
    required: bool = False
    description: str = ""      # domain vocabulary the extractor should follow


@dataclass(frozen=True)
class EntityType:
    """What the agent is allowed to remember as a node."""
    name: str
    description: str
    fields: Tuple[FieldSpec, ...] = ()

    def field_map(self):
        return {f.name: f for f in self.fields}


@dataclass(frozen=True)
class EdgeType:
    """How nodes are allowed to connect.

    ``allowed`` lists the permitted (source_type, target_type) pairs.
    If a pair is not listed, that relationship *cannot exist* in memory.

    ``exclusive`` marks facts where a source can have only one live value
    at a time (e.g. a person works at exactly one company). Asserting a
    new fact of an exclusive edge type invalidates the previous one
    instead of silently keeping both as "current".
    """
    name: str
    description: str
    allowed: Tuple[Tuple[str, str], ...]
    exclusive: bool = False


class Ontology:
    """Registry of entity and edge types plus the validation rules."""

    def __init__(self, entity_types, edge_types):
        self.entity_types = {e.name: e for e in entity_types}
        self.edge_types = {e.name: e for e in edge_types}

    # ------------------------------------------------------------ entities
    def validate_entity(self, type_name, attributes):
        """Returns a list of violation strings (empty list == valid)."""
        errors = []
        etype = self.entity_types.get(type_name)
        if etype is None:
            return [f"unknown entity type '{type_name}' "
                    f"(allowed: {sorted(self.entity_types)})"]
        fields = etype.field_map()
        for key, value in attributes.items():
            spec = fields.get(key)
            if spec is None:
                errors.append(f"{type_name}: unknown field '{key}'")
            elif not _type_ok(value, spec.type):
                errors.append(
                    f"{type_name}.{key}: expected {spec.type.__name__}, "
                    f"got {type(value).__name__} ({value!r})"
                )
        for spec in etype.fields:
            if spec.required and spec.name not in attributes:
                errors.append(f"{type_name}: missing required field '{spec.name}'")
        return errors

    # --------------------------------------------------------------- edges
    def validate_edge(self, edge_name, source_type, target_type):
        """Returns a list of violation strings (empty list == valid)."""
        etype = self.edge_types.get(edge_name)
        if etype is None:
            return [f"unknown edge type '{edge_name}' "
                    f"(allowed: {sorted(self.edge_types)})"]
        if (source_type, target_type) not in etype.allowed:
            return [
                f"{edge_name}: connection {source_type} -> {target_type} is not "
                f"in the schema (allowed: {list(etype.allowed)})"
            ]
        return []
