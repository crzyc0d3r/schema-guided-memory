"""Schema-guided ingestion of (simulated) LLM extraction output.

In a real pipeline an LLM reads conversation transcripts and proposes
entities and facts. Here a stub plays that role so the demo needs no API
key: it returns exactly the kind of mixed-quality candidates a model
produces — good ones, hallucinated types, wrong field types, and edges
the schema does not allow.

The point of the exercise: the schema is enforced *at ingestion time*,
so bad candidates never reach memory. Filtering happens before storage,
not at query time.
"""

from dataclasses import dataclass, field

from store import SchemaViolation


@dataclass
class IngestReport:
    accepted_entities: list = field(default_factory=list)
    accepted_facts: list = field(default_factory=list)
    rejected: list = field(default_factory=list)  # (candidate, reason)


def ingest(store, candidates):
    """Apply a batch of extraction candidates to the store.

    Each candidate is a dict shaped like LLM tool output:
        {"kind": "entity", "type": ..., "name": ..., "attributes": {...}}
        {"kind": "fact", "edge": ..., "source": (type, name),
         "target": (type, name), "at": datetime}
    """
    report = IngestReport()
    for cand in candidates:
        try:
            if cand["kind"] == "entity":
                entity = store.upsert_entity(
                    cand["type"], cand["name"], cand.get("attributes"))
                report.accepted_entities.append(entity)
            elif cand["kind"] == "fact":
                src = store.get_entity(*cand["source"])
                tgt = store.get_entity(*cand["target"])
                if src is None or tgt is None:
                    raise SchemaViolation(
                        f"fact references unknown entity "
                        f"{cand['source'] if src is None else cand['target']}")
                fact = store.assert_fact(cand["edge"], src, tgt, at=cand.get("at"))
                report.accepted_facts.append(fact)
            else:
                raise SchemaViolation(f"unknown candidate kind {cand['kind']!r}")
        except SchemaViolation as exc:
            report.rejected.append((cand, str(exc)))
    return report
