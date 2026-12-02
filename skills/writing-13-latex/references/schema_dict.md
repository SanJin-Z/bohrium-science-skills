# Schema Dictionary — Writing 13 LaTeX Writing & Compilation

- `static_audit`: `{main_tex, tex_files, bib_files, labels_count, duplicate_labels, missing_inputs, missing_class_files, refs_count, cites_count, bib_keys_count, unresolved_refs, unresolved_cites, env_issues, math_issues, pkg_issues}`.
- `build_result`: `{compiled, engine, pdf_path, preview_pngs, root_cause_errors, missing_files, missing_fonts, undefined_refs_or_cites, overfull_hboxes, warnings}`.
- `build_instructions`: Exact reproducible commands (`{recommended_engine, commands}`, e.g., `pdflatex`/`xelatex` + `bibtex` or `tectonic`).
