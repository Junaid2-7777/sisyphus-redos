# README claims

Each C identifier appears in the [README](../README.md). Internal rows
track the [dialect exclusions](03-regex-dialect.md#4-rejected-as-unsupported)
and [work limits](../sisyphus/limits.py), including components outside the
CLI. Run `python -m unittest tests.test_claims_ledger` to check both
inventories and resolve every test name through unittest discovery.

| ID | Claim | Tests |
|---|---|---|
| C-01 | An `UNPROVEN` verdict exits 3 at either threshold | `tests.test_check.ArgumentTests.test_no_performance_result_cannot_be_reported_as_success` |
| C-02 | Syntax error caret, stderr and exit 2 | `tests.test_check.CheckCommandTests.test_syntax_error_goes_to_stderr_with_a_caret` |
| C-03 | No-argument prompt, raw lines, commands and exit | `tests.test_cli.PromptTests.test_no_arguments_open_the_prompt_and_eof_exits_cleanly`, `tests.test_cli.PromptTests.test_help_raw_lines_mode_changes_and_quit`, `tests.test_cli.PromptTests.test_ctrl_c_is_clean_even_in_the_middle_of_reading_a_line` |
| C-04 | One pattern source, preserved whitespace, one final newline removed and JSON rejections | `tests.test_check.CheckCommandTests.test_sources_preserve_the_same_pattern_including_spaces_and_backslashes`, `tests.test_pattern_input.PatternInputTests.test_only_one_line_ending_is_removed`, `tests.test_check.ArgumentTests.test_usage_errors_are_detected_before_any_input_is_read` |
| C-05 | Empty patterns through all three sources | `tests.test_hostile_input.EmptyInputTests.test_explicit_empty_argument_empty_stream_and_empty_file_are_equivalent` |
| C-06 | UTF-8 byte offsets and pattern character positions | `tests.test_check.CheckCommandTests.test_invalid_utf8_goes_to_stderr_even_in_json_mode`, `tests.test_determinism.DeterminismTests.test_both_streams_are_identical_across_interpreters_with_different_hash_seeds` |
| C-07 | Bounded file reads with explicit missing text on overflow | `tests.test_pattern_input.PatternInputTests.test_five_megabytes_are_rejected_after_one_bounded_read`, `tests.test_limits.InputLimitTests.test_five_megabyte_file_omits_an_unavailable_pattern_instead_of_claiming_empty`, `tests.test_limits.InputLimitTests.test_fully_read_oversize_pattern_is_preserved_for_json` |
| C-08 | Ambiguous syntax checked against the Python compiler | `tests.test_hostile_input.AmbiguousInputTests.test_braces_brackets_escapes_and_flags_follow_the_compiler` |
| C-09 | Character, group depth and exact program size boundaries | `tests.test_limits.InputLimitTests.test_length_is_counted_in_characters`, `tests.test_limits.InputLimitTests.test_first_excess_group_is_at_offset_200`, `tests.test_limits.InputLimitTests.test_exact_program_size_includes_the_final_match` |
| C-10 | Unsupported constructs named in the README | `tests.test_parser_rejects.UnsupportedFeatureTests.test_numbered_backreference`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_positive_lookahead`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_negative_lookahead`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_positive_lookbehind`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_negative_lookbehind`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_conditional_group_by_number`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_possessive_plus`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_atomic_group`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_scoped_flag_other_than_ignorecase`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_inline_ignorecase`, `tests.test_parser_rejects.UnsupportedFeatureTests.test_backslash_z` |
| C-11 | Fixed report records, syntax oracle, hand-counted sizes and deterministic bytes | `tests.test_json_schema.SchemaTests.test_measurements_are_ordered_numbers_not_display_strings`, `tests.test_hostile_input.MalformedInputTests.test_seeded_printable_metacharacter_and_unicode_input`, `tests.test_limits.InputLimitTests.test_exact_program_size_includes_the_final_match`, `tests.test_determinism.DeterminismTests.test_both_streams_are_identical_across_interpreters_with_different_hash_seeds` |
| C-12 | Character spans, capture slots, final MATCH and escaped text in the listing | `tests.test_explain.ExplainTests.test_group_positions_and_save_slots`, `tests.test_explain.ExplainTests.test_control_and_non_ascii_text_cannot_change_the_terminal`, `tests.test_explain.ExplainTests.test_errors_never_leak_a_partial_listing` |
| C-13 | Bounded spelling examples, overall matches and capture spans | `tests.test_formats.FormatTests.test_sixty_distinct_formats_with_contrasting_examples`, `tests.test_formats.FormatTests.test_matches_and_capture_spans_against_cpython` |
| C-14 | Unicode and ASCII character class comparisons | `tests.test_charset.UnicodeTablesAgainstReTests.test_digit_unicode`, `tests.test_charset.UnicodeTablesAgainstReTests.test_digit_ascii`, `tests.test_charset.UnicodeTablesAgainstReTests.test_space_unicode`, `tests.test_charset.UnicodeTablesAgainstReTests.test_space_ascii`, `tests.test_charset.UnicodeTablesAgainstReTests.test_word_unicode`, `tests.test_charset.UnicodeTablesAgainstReTests.test_word_ascii`, `tests.test_evidence.EvidenceTests.test_record_names_the_full_unicode_range_checked_by_the_table_tests` |
| C-15 | Recorded suite and syntax counts. See the [run record](evidence/validation.json) and linked CI logs for measured values | `tests.test_evidence.EvidenceTests.test_only_a_complete_green_run_can_supply_a_count`, `tests.test_evidence.EvidenceTests.test_deep_counts_are_completed_comparisons_per_family`, `tests.test_evidence.EvidenceTests.test_a_failed_comparison_cannot_produce_an_evidence_record`, `tests.test_hostile_input.MalformedInputTests.test_seeded_printable_metacharacter_and_unicode_input` |
| C-16 | README markers, collected names, exclusions and limits | `tests.test_claims_ledger.ClaimsLedgerTests.test_readme_and_public_rows_match_in_both_directions`, `tests.test_claims_ledger.ClaimsLedgerTests.test_every_named_test_is_collected`, `tests.test_claims_ledger.ClaimsLedgerTests.test_every_limit_has_its_own_row`, `tests.test_claims_ledger.ClaimsLedgerTests.test_every_unsupported_feature_has_its_own_row` |
| C-17 | Full and compact terminal banners, plain fallback, prompt behaviour and restoration | `tests.test_tui.BannerTests.test_width_and_height_choose_a_complete_design`, `tests.test_tui.BannerTests.test_lettering_uses_the_full_gold_gradient_with_per_line_resets`, `tests.test_tui.TuiTests.test_redirected_prompt_has_no_controls_and_preserves_the_mode_and_errors`, `tests.test_tui.TuiTests.test_no_color_or_dumb_terminal_never_switches_screens`, `tests.test_tui.TuiTests.test_console_mode_refusal_falls_back_to_plain_text`, `tests.test_tui.TuiTests.test_quit_and_interrupt_restore_the_original_screen_and_mode` |
| C-18 | Loopback playground with bounded UTF-8 input, source spans and the exact program | `tests.test_playground.ServerTests.test_command_announces_the_bound_address_and_closes_on_interrupt`, `tests.test_playground.ServerTests.test_only_the_three_embedded_assets_are_served`, `tests.test_playground.ServerTests.test_requests_preserve_bytes_and_escape_control_characters`, `tests.test_playground.ServerTests.test_rejects_oversize_invalid_and_foreign_requests_before_inspection`, `tests.test_playground.ServerTests.test_10001_characters_cannot_look_like_an_exact_limit_input`, `tests.test_playground.ServerTests.test_assets_use_text_nodes_and_keyboard_accessible_controls`, `tests.test_playground.InspectionTests.test_hand_compiled_group_uses_original_character_offsets`, `tests.test_playground.InspectionTests.test_editor_preserves_a_trailing_newline` |
| C-19 | Python compiler comparison keeps the dialect rejection intact | `tests.test_playground.InspectionTests.test_host_syntax_comparison_preserves_all_four_dialect_rejections` |
| C-20 | Fixed mutation sample, named failed assertions and the range boundary regression | `tests.test_mutate.MutationTests.test_single_substitution_cannot_drift_or_silently_do_nothing`, `tests.test_mutate.MutationTests.test_only_a_named_failure_counts_as_a_kill`, `tests.test_mutate.MutationTests.test_each_experiment_restores_the_source_even_on_failure`, `tests.test_mutate.MutationTests.test_sample_size_and_score_account_for_survivors`, `tests.test_explain.ExplainTests.test_exactly_four_intervals_still_print_in_full` |
| C-21 | `check` reports the measured verdict with its attack and exits 1 for a vulnerable pattern | `tests.test_cli_verdicts.CheckVerdictTests.test_text_report_shows_the_attack`, `tests.test_verdict_textbook.TextbookCorpusTests.test_each_row_gets_its_verdict` |
| C-22 | Polynomial, linear and `--fail-on`; JSON witness fields | `tests.test_cli_verdicts.CheckVerdictTests.test_trailing_whitespace_is_quadratic_and_fail_on_decides_the_exit`, `tests.test_cli_verdicts.CheckVerdictTests.test_unambiguous_pattern_is_linear`, `tests.test_cli_verdicts.CheckVerdictTests.test_nested_plus_is_exponential_with_its_witness` |
| C-23 | `--confirm` times the attack on the host `re` in a child process and never changes the verdict | `tests.test_confirm.LiveConfirmationTests.test_nested_plus_slows_cpython_on_this_machine`, `tests.test_confirm.ReproducedRuleTests.test_exponential_needs_three_intervals_of_at_least_one_point_five`, `tests.test_confirm.LiveConfirmationTests.test_check_json_carries_the_confirmation_only_when_asked` |
| C-24 | `scan` finds constant regexes in `re` calls without running the code, lists dynamic ones and skips bad files with a reason | `tests.test_scan.ScanTests.test_finds_constant_patterns_dynamic_ones_and_bad_files`, `tests.test_scan.ScanTests.test_flags_adjacent_literals_and_keywords`, `tests.test_scan.ScanTests.test_strict_turns_unproven_into_exit_three` |
| C-25 | No sourced incident is called `LINEAR`; rejections name their construct | `tests.test_verdict_incidents.IncidentCorpusTests.test_no_incident_is_called_linear`, `tests.test_verdict_incidents.IncidentCorpusTests.test_at_least_fifteen_sourced_entries` |
| C-26 | Every safe-corpus pattern is proved `LINEAR`, and every `LINEAR` corpus verdict passes the linear-bound check | `tests.test_verdict_safe.SafeCorpusTests.test_every_entry_is_proved_linear`, `tests.test_linear_bound.LinearBoundTests.test_steps_grow_at_most_linearly`, `tests.test_linear_bound.LinearBoundTests.test_the_bound_rejects_a_quadratic_pattern` |
| C-27 | `scan` follows `re` import aliases, but not a name the file rebinds | `tests.test_scan.ScanTests.test_import_aliases_are_followed`, `tests.test_scan.ScanTests.test_a_rebound_alias_is_not_guessed` |

## Dialect exclusions

| ID | Claim | Tests |
|---|---|---|
| D-01 | internal `backreference` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_numbered_backreference` |
| D-02 | internal `lookahead` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_positive_lookahead` |
| D-03 | internal `lookbehind` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_positive_lookbehind` |
| D-04 | internal `conditional group` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_conditional_group_by_number` |
| D-05 | internal `possessive quantifier` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_possessive_plus` |
| D-06 | internal `atomic group` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_atomic_group` |
| D-07 | internal `IGNORECASE flag` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_inline_ignorecase` |
| D-08 | internal `scoped flags` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_scoped_flag_other_than_ignorecase` |
| D-09 | internal `\z escape` | `tests.test_parser_rejects.UnsupportedFeatureTests.test_backslash_z` |
| D-10 | internal `bytes pattern` diagnostic only. No source scanning in this build | `tests.test_errors.UnsupportedHintTests.test_hint_phrases_for_each_rejected_feature` |

## Work limits

| ID | Claim | Tests |
|---|---|---|
| L-01 | internal `MAX_PATTERN_LENGTH` | `tests.test_limits.InputLimitTests.test_length_is_counted_in_characters` |
| L-02 | internal `MAX_NESTING_DEPTH` | `tests.test_limits.InputLimitTests.test_first_excess_group_is_at_offset_200` |
| L-03 | internal `MAX_PROGRAM_SIZE` | `tests.test_limits.InputLimitTests.test_exact_program_size_includes_the_final_match` |
| L-04 | internal `MAX_COUNTED_COPIES` | `tests.test_program_analysis.NullableOverBudgetTests.test_nullable_body_at_exactly_the_budget_is_written_out` |
| L-05 | internal `MAX_AUTOMATON_STATES` | `tests.test_automaton.LimitTests.test_states_over_the_limit_raise` |
| L-06 | internal `MAX_PAIR_NODES` | `tests.test_ambiguity.TestBudget.test_pair_product_one_node_over_budget_raises` |
| L-07 | internal `MAX_TRIPLE_NODES` | `tests.test_ambiguity.TestBudget.test_triple_product_over_budget_raises_instead_of_finite` |
| L-08 | internal `MAX_PRODUCT_STEPS` | `tests.test_ambiguity.TestBudget.test_product_steps_exactly_at_budget_complete` |
| L-09 | internal `MAX_TRANSITION_CHECKS` | `tests.test_automaton.LimitTests.test_wide_alternation_under_a_star_stops_on_transition_checks` |
| L-10 | internal `MAX_CHARSET_WORK` | `tests.test_budget.SetOperationsTests.test_work_past_the_budget_raises` |
| L-11 | internal `MAX_CACHED_INTERVALS` | `tests.test_budget.SetOperationsTests.test_nothing_more_is_remembered_past_the_cache_limit` |
| L-12 | internal `MAX_STEPS_PER_RUN` | `tests.test_measure.StepBudgetTests.test_run_at_limit_leaves_only_the_remainder` |
| L-13 | internal `MAX_TOTAL_STEPS` | `tests.test_measure.StepBudgetTests.test_one_over_total_is_refused_even_within_run_limit` |
| L-14 | internal `MAX_EPSILON_PATHS` | `tests.test_automaton.LimitTests.test_epsilon_paths_at_the_limit_build` |
| L-15 | internal `MAX_EPSILON_STEPS` | `tests.test_automaton.LimitTests.test_epsilon_steps_count_every_dispatched_instruction` |
| L-16 | internal `MAX_CANDIDATES` | `tests.test_witness.TestOrder.test_at_most_max_candidates_after_dropping_duplicates` |
| L-17 | internal `MAX_ALPHABET_ATOMS` | `tests.test_alphabet.TestBudget.test_one_atom_over_the_limit_raises` |
| L-18 | internal `MAX_SET_SEARCH_STEPS` | `tests.test_paths.TestSearchSteps.test_cost_counts_every_atom` |
| L-19 | internal `MAX_LINEAR_PATHS` | `tests.test_paths.TestCap.test_linear_paths_limit_on_both_sides` |
| L-20 | internal `MAX_ATTACK_LENGTH` | `tests.test_measure.MeasureTests.test_attack_length_limit_ends_the_polynomial_series` |
| L-21 | internal `MAX_SCAN_FILE_BYTES`: `scan` skips larger files with a note | `tests.test_scan.ScanLimitTests.test_file_at_the_byte_limit_is_read_and_one_byte_more_is_skipped` |
| L-22 | internal `MAX_SCAN_FILES`: `scan` stops walking and says so | `tests.test_scan.ScanLimitTests.test_walk_stops_one_file_past_the_file_limit` |
