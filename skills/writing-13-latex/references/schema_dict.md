# Schema Dictionary — Writing 13 LaTeX Writing & Compilation

- `static_audit`: `{main_tex, documentclass, tex_files, bib_files, bbl_files, local_style_files, packages_used, bib_backend, needs_unicode_engine, declared_fonts, labels_count, known_labels, known_bib_keys, duplicate_labels, missing_inputs, missing_bib_files, missing_class_files, missing_graphics, refs_count, cites_count, bib_keys_count, unresolved_refs, unresolved_cites, env_issues, syntax_issues, math_issues, math_warnings, table_float_issues, table_float_warnings, bib_issues, option_clashes, pkg_issues, template_checks}`.
- `build_result`: `{compiled, engine, engine_version, passes_executed, converged, pdf_path, page_count, preview_pngs, root_cause_errors, missing_files, missing_fonts, undefined_refs_or_cites, overfull_hboxes, max_overfull_pt, rerun_needed, bib_errors, diagnostics, copy_stats, warnings}`.
- `build_instructions`: `{recommended_engine, engine_version, bib_backend, documentclass, packages_used, local_style_files, passes_executed, commands}` — exact reproducible build recipe.
- `verify_latex.py` output: `{ok, compiled, status, checks, unresolved_refs, unresolved_cites, suggestions, errors, warnings}`.
