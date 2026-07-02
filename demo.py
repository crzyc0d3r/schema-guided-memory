"""End-to-end demo: schema-guided memory for a small sales-agent domain.

Run with:  python demo.py
"""

from datetime import datetime

from extraction import ingest
from ontology import EdgeType, EntityType, FieldSpec, Ontology
from store import MemoryStore


def build_ontology():
    """A deliberately small ontology: 4 entity types, 4 edge types.

    Note what is *absent*: there is no edge connecting Project to
    Competitor, so that relationship cannot exist in memory, no matter
    what the extractor proposes.
    """
    entity_types = [
        EntityType(
            "Person", "A human the agent interacts with.",
            (
                FieldSpec("role", str, description="Job title, e.g. 'CTO'"),
                FieldSpec("email", str),
            ),
        ),
        EntityType(
            "Company", "An organization we sell to or track.",
            (
                FieldSpec("industry", str, required=True),
                FieldSpec("employee_count", int),
            ),
        ),
        EntityType(
            "Project", "An internal initiative at a customer.",
            (
                FieldSpec("budget_usd", float),
                FieldSpec("active", bool),
            ),
        ),
        EntityType(
            "Competitor", "A rival vendor in a deal.",
            (FieldSpec("product", str),),
        ),
    ]
    edge_types = [
        EdgeType("WORKS_AT", "Employment; a person has one current employer.",
                 (("Person", "Company"),), exclusive=True),
        EdgeType("LEADS", "A person owns a project.",
                 (("Person", "Project"),)),
        EdgeType("RUNS", "A company runs a project.",
                 (("Company", "Project"),)),
        EdgeType("COMPETES_WITH", "A competitor contests a company account.",
                 (("Competitor", "Company"),)),
    ]
    return Ontology(entity_types, edge_types)


def main():
    ontology = build_ontology()
    store = MemoryStore(ontology)

    t_jan = datetime(2026, 1, 10)
    t_apr = datetime(2026, 4, 2)
    t_jun = datetime(2026, 6, 20)

    # --- Batch 1: extraction output from January conversations -----------
    january = [
        {"kind": "entity", "type": "Company", "name": "Acme Corp",
         "attributes": {"industry": "manufacturing", "employee_count": 1200}},
        {"kind": "entity", "type": "Company", "name": "Globex",
         "attributes": {"industry": "logistics"}},
        {"kind": "entity", "type": "Person", "name": "Alice Nguyen",
         "attributes": {"role": "VP Engineering"}},
        {"kind": "entity", "type": "Project", "name": "Atlas Migration",
         "attributes": {"budget_usd": 250000.0, "active": True}},
        # -- things a schema-free extractor happily invents: --------------
        {"kind": "entity", "type": "Buzzword", "name": "Synergy"},          # unknown type
        {"kind": "entity", "type": "Company", "name": "MysteryCo"},         # missing required field
        {"kind": "entity", "type": "Project", "name": "Bad Budget",
         "attributes": {"budget_usd": "a quarter million"}},                # wrong field type
        # -- facts ---------------------------------------------------------
        {"kind": "fact", "edge": "WORKS_AT",
         "source": ("Person", "Alice Nguyen"), "target": ("Company", "Acme Corp"),
         "at": t_jan},
        {"kind": "fact", "edge": "LEADS",
         "source": ("Person", "Alice Nguyen"), "target": ("Project", "Atlas Migration"),
         "at": t_jan},
        {"kind": "fact", "edge": "RUNS",
         "source": ("Company", "Acme Corp"), "target": ("Project", "Atlas Migration"),
         "at": t_jan},
    ]
    report = ingest(store, january)
    print("== January ingestion ==")
    print(f"accepted: {len(report.accepted_entities)} entities, "
          f"{len(report.accepted_facts)} facts")
    for cand, reason in report.rejected:
        label = cand.get("name") or cand.get("edge")
        print(f"rejected  {cand['kind']} {label!r}: {reason}")

    # --- Batch 2: April — a duplicate mention and a disallowed edge ------
    april = [
        # Entity resolution: same company, different casing/spacing.
        {"kind": "entity", "type": "Company", "name": "ACME  corp",
         "attributes": {"industry": "manufacturing", "employee_count": 1350}},
        {"kind": "entity", "type": "Competitor", "name": "RivalSoft",
         "attributes": {"product": "RivalSuite"}},
        # Schema has no Project -> Competitor edge, so this cannot exist:
        {"kind": "fact", "edge": "COMPETES_WITH",
         "source": ("Competitor", "RivalSoft"), "target": ("Project", "Atlas Migration"),
         "at": t_apr},
        {"kind": "fact", "edge": "COMPETES_WITH",
         "source": ("Competitor", "RivalSoft"), "target": ("Company", "Acme Corp"),
         "at": t_apr},
    ]
    report = ingest(store, april)
    print("\n== April ingestion ==")
    print(f"accepted: {len(report.accepted_entities)} entities, "
          f"{len(report.accepted_facts)} facts")
    for cand, reason in report.rejected:
        label = cand.get("name") or cand.get("edge")
        print(f"rejected  {cand['kind']} {label!r}: {reason}")

    acme = store.get_entity("Company", "Acme Corp")
    print(f"\nEntity resolution check: 'ACME  corp' merged into node "
          f"#{acme.id}, employee_count now {acme.attributes['employee_count']}")

    # --- Batch 3: June — Alice changes employers (fact resolution) -------
    alice = store.get_entity("Person", "Alice Nguyen")
    globex = store.get_entity("Company", "Globex")
    store.assert_fact("WORKS_AT", alice, globex, at=t_jun)

    print("\n== Temporal queries ==")
    now_employer = store.neighbors(alice, "WORKS_AT")[0]
    then_employer = store.neighbors(alice, "WORKS_AT", at=t_apr)[0]
    print(f"Where does Alice work now?        {now_employer}")
    print(f"Where did Alice work in April?    {then_employer}")

    print("\nFull WORKS_AT history for Alice (nothing deleted, nothing stale):")
    history = sorted(
        (f for f in store.facts
         if f.source_id == alice.id and f.edge_type == "WORKS_AT"),
        key=lambda f: f.valid_from,
    )
    for fact in history:
        print("  " + store.describe_fact(fact))

    print("\nEverything currently true in memory:")
    for fact in store.current_facts():
        print("  " + store.describe_fact(fact))


if __name__ == "__main__":
    main()
