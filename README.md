# schema-guided-memory

A minimal, dependency-free implementation of **schema-guided agent memory**: a typed, temporal knowledge store where the ontology — not the LLM — decides what an agent is allowed to remember.

## Why

The default agent-memory pipeline hands an LLM raw text and lets it invent entity types, labels, and relationships on the fly. The result degrades into an expensive vector store: entity types collapse into generic labels, relationships flatten into one catch-all `RELATES_TO`, and no query can reach the data with precision. That is a *structure* problem, not a retrieval problem — and the fix is the same pattern used elsewhere in the AI stack: **constrain the output space before generation, not after**.

This repo demonstrates the three mechanisms that make that work, in ~350 lines of standard-library Python:

1. **Entities define what may be remembered.** Typed fields with descriptions replace the model's guesswork with domain vocabulary. Unknown types, unknown fields, wrong value types, and missing required fields are rejected at ingestion.
2. **Edges define how things may connect.** Every edge type carries explicit `(source_type, target_type)` constraints. If the schema has no `Project -> Competitor` edge, that relationship *cannot exist* in memory.
3. **Temporal resolution separates "was true" from "is true".** Facts carry `valid_from` / `invalid_at`. Asserting a new exclusive fact (e.g. a person's employer) invalidates the old one while preserving history, so the store never silently serves stale state — and it can answer "who did Alice work for in April?".

A useful sizing constraint carried through the demo: roughly 10 entity types, 10 edge types, 10 fields per type is the practical ceiling; start with 3-4 of each and grow only when retrieval fails.

This is a teaching-scale reimplementation of the ideas behind [Graphiti](https://github.com/getzep/graphiti), a production open-source temporal knowledge-graph library with Pydantic-based ontology definition, schema-guided extraction, entity/fact resolution, and temporal windowing. If you are building real agent memory, use that.

## Code map

| File | Responsibility |
|---|---|
| `ontology.py` | Schema layer: `FieldSpec`, `EntityType`, `EdgeType` (with source/target constraints and `exclusive` flag), and the `Ontology` validator. |
| `store.py` | `MemoryStore`: entity resolution (dedup + attribute merge), fact resolution (contradiction closes the old fact), temporal queries (`facts_at`, `neighbors`, `current_facts`). |
| `extraction.py` | Ingestion gate for (simulated) LLM extraction candidates — accepts valid ones, rejects schema violations with a reason. No API key needed. |
| `demo.py` | End-to-end scenario: a small sales-agent ontology, three ingestion batches over six months, rejected hallucinations, a merged duplicate entity, an employer change, and point-in-time queries. |
| `requirements.txt` | Empty on purpose — standard library only. |

## Architecture

```mermaid
flowchart LR
    T["Raw text /<br/>conversations"] --> X["Extractor<br/>(LLM in production,<br/>stub here)"]
    X -->|entity & fact candidates| G["Ingestion gate<br/>extraction.py"]
    O["Ontology<br/>entity + edge schemas"] -->|validation rules| G
    G -->|rejected + reason| R[Rejection report]
    G -->|valid candidates| S["MemoryStore"]
    subgraph S ["MemoryStore (store.py)"]
        ER["Entity resolution<br/>(dedup, merge)"] --> KG["Temporal graph<br/>facts with valid_from / invalid_at"]
        FR["Fact resolution<br/>(invalidate contradictions)"] --> KG
    end
    KG --> Q1["what is true now?"]
    KG --> Q2["what was true at T?"]
```

## Run

```bash
python demo.py
```

No dependencies, Python 3.9+. The output walks through:

- January: 4 entities and 3 facts accepted; a hallucinated `Buzzword` type, a `Company` missing its required `industry`, and a `budget_usd` given as a string all rejected with reasons.
- April: `"ACME  corp"` resolves to the existing `Acme Corp` node (attributes merged); a `COMPETES_WITH` edge from a Competitor to a *Project* is rejected because the schema does not allow that connection.
- June: Alice moves from Acme to Globex — the old `WORKS_AT` fact is closed, not deleted. Queries then show her current employer, her April employer, and the full employment history.
