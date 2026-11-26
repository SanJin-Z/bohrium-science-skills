# Schema Dictionary — Reading 14 Nanopublication

Each Nanopublication entry contains three layers:
1. `assertion`: `{subject, predicate, canonical_relation, object, conditions, scope, polarity}` — strictly atomic (single claim).
2. `provenance`: `{evidence_quote, page, section, evidence_type, confidence_basis, owner, reported_by, transmission}` — separates direct author findings (`transmission: "direct"`) from cited literature (`transmission: "secondary"`).
3. `pubinfo`: `{paper_title, authors, year, identifier}` — uses `"unknown"` if metadata is missing in source.
Exported in `/app/output/result.json` (`nanopubs`), `/app/output/nanopubs.jsonld` (`@context` + `@graph`), and `/app/output/nanopubs.trig` (`_head`, `_assertion`, `_prov`, `_pubinfo` named graphs).
