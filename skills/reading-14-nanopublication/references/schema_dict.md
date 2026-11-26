# Schema Dictionary — Reading 14 Nanopublication

Each Nanopublication entry contains three layers:
1. `assertion`: `{subject, predicate, object, conditions, scope, polarity}` — strictly atomic (single claim).
2. `provenance`: `{evidence_quote, page, section, evidence_type, owner, reported_by, transmission}` — separates direct author findings (`transmission: "direct"`) from cited literature (`transmission: "secondary"`).
3. `pubinfo`: `{paper_title, authors, year, identifier}` — uses `"unknown"` if metadata is missing in source.
Exported in both `/app/output/result.json` (`nanopubs`) and `/app/output/nanopubs.jsonld` (`@context` + `@graph`).
