# Multi-Source Format Mapping & Deduplication Rulebook — Writing 04

## 1. Cross-Format Field Mapping Table

| Canonical Field | BibTeX (`@article`/`@inproceedings`/`@misc`/`@book`/`@phdthesis`) | RIS | EndNote (`.enw`) | CNKI (RefWorks / NoteExpress) | CSL-JSON |
|---|---|---|---|---|---|
| `key` | Citation key (`@type{key,`) | `ID` | `%F` | Auto-assigned `cnki_N` | `id` |
| `entry_type` | `@article`, `@inproceedings`, `@book`, `@phdthesis`, `@patent`, `@standard`, `@misc` | `TY` (`JOUR`/`CONF`/`BOOK`/`THES`/`RPRT`/`GEN`) | `%0` (`Journal Article`, `Conference Proceedings`, ...) | `RT` / `{Reference Type}:` | `type` (`article-journal`, `paper-conference`, `book`, `thesis`, ...) |
| `author` | `author` (`and`-separated; `{{Org}}` = corporate) | `AU` / `A1` / `A2` | `%A` | `A1` / `{Author}:` | `author[]` (`family`+`given` or `literal`) |
| `title` | `title` (LaTeX accents & braces normalized) | `TI` / `T1` | `%T` | `T1` / `{Title}:` | `title` |
| `venue` | `journal` / `booktitle` / `howpublished` / `publisher` / `school` / `eprint` | `JO` / `JF` / `T2` / `BT` / `PB` | `%J` / `%B` / `%I` | `JF` / `JO` / `T2` / `{Journal}:` | `container-title` / `publisher` |
| `year` | `year` | `PY` / `Y1` | `%D` | `YR` / `{Year}:` | `issued.date-parts[0][0]` |
| `volume` / `number` | `volume` / `number` | `VL` / `IS` | `%V` / `%N` | `VO` / `IS` / `{Volume}:` / `{Issue}:` | `volume` / `issue` |
| `pages` | `pages` (`--` normalized to `-`) | `SP`–`EP` | `%P` | `OP` / `PP` / `{Pages}:` | `page` |
| `doi` / `url` | `doi` / `url` (`https://doi.org/` stripped) | `DO` / `UR` | `%R` / `%U` | `DO` / `LK` / `{DOI}:` / `{URL}:` | `DOI` / `URL` |
| `isbn` / `pmid` | `isbn` / `pmid` | — | — | — | `ISBN` / `PMID` |

## 2. Target Output Style Conventions

- **`gbt7714` (GB/T 7714—2015)**: `[N] SURNAME I, ..., et al / 等. Title[J|C|M|D|R|P|S|EB/OL|Z]. Venue, Year, Vol(No): Pages. DOI:...` (`[C]//` for conference proceedings; `Place: Publisher` for `[M]`/`[D]` when address is known; `[urldate]` + URL for `[EB/OL]`).
- **`apa` (APA 7th)**: `Surname, F. M., & Surname2, F. (Year). Title. Venue, Vol(No), Pages. https://doi.org/...` (up to 20 authors before ellipsis).
- **`ieee` (IEEE)**: `[N] F. M. Surname, "Title," Venue, vol. V, no. N, pp. Pages, Year, doi: ...` (`et al.` beyond 6 authors).
- **`bibtex` / `ris` / `csljson`**: Lossless structured export preserving `author`, `title`, `venue`, `year`, `volume`, `number`, `pages`, `doi`, and `url`.

## 3. JabRef-Inspired 3-Tier Deduplication & Review Queue

1. **Tier 1 (Exact Persistent Identifiers)**: `exact_doi`, `exact_isbn`, `exact_pmid`, `exact_arxiv` (`eprint` or `10.48550/arXiv.*`).
2. **Tier 2 (Exact Normalized Title)**: `(norm_title, year)`, `normalized_title_preprint_vs_published` (`yr_diff <= 2`, preferring formal publication over preprint), or long `norm_title` (`>= 18` chars) + same `first_author_surname`.
3. **Tier 3 (Weighted Fuzzy Title)**: `0.5 * char_bigram_dice + 0.5 * token_jaccard >= 0.85` + same `first_author_surname` + `yr_diff <= 2` + compatible entry type (`types_compatible`).
4. **Conflict Logging & Review Queue**: Conflicting non-empty values on merge are logged in `field_conflicts` and `uncertainty` (`merge_metadata_conflict`). Uncertain pairs (`0.65 <= sim < 0.85` with same author, or bilingual EN/CJK candidates sharing `year` and `pages`) are never auto-merged; they are queued in `suspected_duplicates`.
