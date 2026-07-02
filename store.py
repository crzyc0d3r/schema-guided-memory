"""Typed, temporal memory store.

Three responsibilities live here, all downstream of the ontology:

* entity resolution  — the same real-world thing mentioned twice becomes
  one node (dedup by type + normalized name, attribute merge);
* fact resolution    — asserting a new exclusive fact invalidates the old
  one instead of leaving two contradictory "current" facts;
* temporal windowing — every fact carries valid_from / invalid_at, so the
  store can answer both "what is true now?" and "what was true at T?"
  without ever silently serving stale state.
"""

import itertools
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Entity:
    id: int
    type: str
    name: str
    attributes: dict = field(default_factory=dict)

    def __str__(self):
        return f"{self.type}:{self.name}"


@dataclass
class Fact:
    id: int
    edge_type: str
    source_id: int
    target_id: int
    valid_from: datetime
    invalid_at: Optional[datetime] = None

    def is_live(self, at=None):
        """True if the fact holds at time ``at`` (default: now/current)."""
        if at is None:
            return self.invalid_at is None
        if self.valid_from > at:
            return False
        return self.invalid_at is None or self.invalid_at > at


class SchemaViolation(ValueError):
    """Raised when an entity or fact does not fit the ontology."""


class MemoryStore:
    def __init__(self, ontology):
        self.ontology = ontology
        self.entities = {}          # id -> Entity
        self.facts = []             # append-only list of Fact
        self._entity_index = {}     # (type, normalized name) -> id
        self._ids = itertools.count(1)

    # ------------------------------------------------------------ entities
    @staticmethod
    def _norm(name):
        return " ".join(name.lower().split())

    def upsert_entity(self, type_name, name, attributes=None):
        """Validate against the schema, then create or merge the entity.

        Entity resolution: a second mention of ("Company", "acme corp")
        resolves to the existing node instead of creating a duplicate.
        New attributes are merged in; existing values are kept unless the
        new mention overrides them.
        """
        attributes = dict(attributes or {})
        errors = self.ontology.validate_entity(type_name, attributes)
        if errors:
            raise SchemaViolation("; ".join(errors))

        key = (type_name, self._norm(name))
        if key in self._entity_index:
            entity = self.entities[self._entity_index[key]]
            entity.attributes.update(attributes)
            return entity

        entity = Entity(next(self._ids), type_name, name, attributes)
        self.entities[entity.id] = entity
        self._entity_index[key] = entity.id
        return entity

    def get_entity(self, type_name, name):
        eid = self._entity_index.get((type_name, self._norm(name)))
        return self.entities.get(eid)

    # --------------------------------------------------------------- facts
    def assert_fact(self, edge_type, source, target, at=None):
        """Validate the edge against the schema, then apply fact resolution.

        For an ``exclusive`` edge type, any live fact with the same source
        and edge type is invalidated (its ``invalid_at`` is set) rather
        than deleted — history is preserved, but only one fact is current.
        Re-asserting an identical live fact is a no-op.
        """
        at = at or datetime.now()
        errors = self.ontology.validate_edge(edge_type, source.type, target.type)
        if errors:
            raise SchemaViolation("; ".join(errors))

        spec = self.ontology.edge_types[edge_type]
        for fact in self.facts:
            if (fact.edge_type == edge_type and fact.source_id == source.id
                    and fact.is_live()):
                if fact.target_id == target.id:
                    return fact  # duplicate assertion, nothing to do
                if spec.exclusive:
                    fact.invalid_at = at  # contradiction: close the old fact

        fact = Fact(next(self._ids), edge_type, source.id, target.id, valid_from=at)
        self.facts.append(fact)
        return fact

    # -------------------------------------------------------------- queries
    def current_facts(self, source=None, edge_type=None):
        return self.facts_at(None, source=source, edge_type=edge_type)

    def facts_at(self, at, source=None, edge_type=None):
        """Facts that held at time ``at`` (None = now)."""
        out = []
        for fact in self.facts:
            if source is not None and fact.source_id != source.id:
                continue
            if edge_type is not None and fact.edge_type != edge_type:
                continue
            if fact.is_live(at):
                out.append(fact)
        return out

    def neighbors(self, source, edge_type=None, at=None):
        return [self.entities[f.target_id]
                for f in self.facts_at(at, source=source, edge_type=edge_type)]

    def describe_fact(self, fact):
        src = self.entities[fact.source_id]
        tgt = self.entities[fact.target_id]
        window = f"from {fact.valid_from:%Y-%m-%d}"
        if fact.invalid_at is not None:
            window += f" until {fact.invalid_at:%Y-%m-%d}"
        else:
            window += " (current)"
        return f"({src}) -[{fact.edge_type}]-> ({tgt})  {window}"
