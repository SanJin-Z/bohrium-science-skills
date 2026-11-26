# Illustrative Examples — Reading 14 Nanopublication (Not Formal Test Output)

```bash
python3 /skills/weekly-skill/scripts/build_nanopub.py --case-json /input/case.json --work-dir /app/work --output-dir /app/output
python3 /skills/weekly-skill/scripts/verify_nanopub.py --case-json /input/case.json --pages-json /app/work/source_pages.json --jsonld /app/output/nanopubs.jsonld --result /app/output/result.json
```

## Five Domain Examples (Empirical, Secondary, Conditional, Negative, Table-Anchored)
1. **Direct empirical:** `{"id": "NP_001", "assertion": {"subject": "Method X", "canonical_relation": "outperforms", "object": "Baseline Y by 6.2%", "conditions": "on Dataset Z", "polarity": "positive"}, "provenance": {"confidence_basis": "conditional_empirical_quote", "owner": "paper_authors", "reported_by": "paper_authors", "transmission": "direct"}}`
2. **Secondary citation:** `{"id": "NP_002", "assertion": {"subject": "Prior Model A", "canonical_relation": "decreases", "object": "latency", "polarity": "positive"}, "provenance": {"confidence_basis": "secondary_citation", "owner": "(Smith et al., 2021)", "reported_by": "paper_authors", "transmission": "secondary"}}`
3. **Conditional chemistry:** `{"id": "NP_003", "assertion": {"subject": "Compound A", "canonical_relation": "inhibits", "object": "Enzyme B by 64%", "conditions": "Under 300 K and pH 7.4", "polarity": "positive"}}`
4. **Negative finding:** `{"id": "NP_004", "assertion": {"subject": "Analog C", "canonical_relation": "inhibits", "object": "Enzyme B", "polarity": "negative"}}`
5. **Table-anchored materials:** `{"id": "NP_005", "assertion": {"subject": "Bi2Te3 film", "canonical_relation": "measures", "object": "conductivity 1.2e5 S/m", "conditions": "at 300 K (Table 1)", "polarity": "positive"}}`
