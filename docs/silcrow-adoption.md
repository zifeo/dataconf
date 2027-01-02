# Silcrow adoption ledger

This ledger records how the decisions of dataconf became laws. The laws are in [decisions](decisions/promises.md). Three lists follow: what was decided, what was removed, and what stays open. Coverage and carriers come from `silcrow list` and `silcrow stats`.

The rules named below are those of `silcrow agent adopt`:

- **promise**: a documented promise wins over code that breaks it.
- **align**: copies that disagree align on the reference, else on the majority.
- **explicit**: a silent drop becomes an explicit failure.
- **reference**: a wrong sentence of the public documentation is fixed.
- **test**: a missing test gets written.
- **owner**: the owner of the project decided.

## Decided

The code lives in one module per subject: `annotations`, `trees`, `values`, `parsing`, `dumping`, `hocon`, `writers` and `names`, each importing only the ones before it. `__parse` only chooses a function by type: what the tables below place in one of its branches is in `_parse_dataclass`, `_parse_union`, `_parse_interface` and the other `_parse_` functions, and what they place in `__names_parse` is also in `_name_path`, which reads a name, and in `_combined`, which puts the names together. Dates, durations, UUIDs and bytes share `_parse_written`, with a reader for each type in `_READERS`. `__parse` is marked `silcrow:technical`, so that a law about one type does not read the rules of the others.

### Sources

| Gap | Rule | Change |
| --- | --- | --- |
| JSON text lost escapes and empty list items in a file, a URL, an array or a nested config, and kept them in a string | promise, align | `_parse_hocon` tries JSON first and serves every source. `NaN` is a number. Keys are read as before, see the last revision. Tests: `test_json_text_is_decoded_as_json`, `test_nested_config_reads_json` |
| An unknown `loader` was read as HOCON | owner, explicit | `_normalize_loader` refuses it and names the accepted loaders. `json` and `properties` are accepted names. Test: `test_unknown_loader` |
| YAML files were decoded with the locale of the machine | align | `Multi.file` reads bytes and `_decode` reads UTF-8 for every format |
| `allow_missing` hid a file in a directory the program may not enter | explicit | `Multi.file` raises the `PermissionError`, and any failure of a file that exists. Tests: `test_allow_missing_forbidden_directory`, `test_allow_missing_under_a_file`, `test_allow_missing_name_that_no_file_has` |
| Keys that are not text kept their type inside a tuple | align | Tuple branch in `_tree`. Test: `test_non_text_keys_in_tuple` |
| Two keys with the same text form lost a value | explicit | `_tree` refuses them and names their place. Test: `test_keys_with_same_text_form` |
| The type of `loader` excluded the constants | promise | `Multi.string`, `Multi.url` and `Multi.file` declare `str` or `int` |
| `urlopen` had no statement of its own | none, placement only | `Multi.url` binds its response first. Behaviour unchanged |
| The README gave a tab in YAML, a dead URL, and a false default loader for `load` | reference | README, section "API" |
| The README did not say how properties text is read and written | reference | README, paragraph on HOCON |
| Silent server, query string, empty text, malformed file with `allow_missing`, loader against the suffix, names in any letter case | test | `test_url_silent_server`, `test_url_query_string`, `test_empty_source`, `test_allow_missing_covers_absence_alone`, `test_loader_overrides_file_suffix`, `test_loader_by_name` |
| A text that is no URL raises `ValueError`, not `URLError` | promise | The clause speaks of a well-formed URL, and the prose names the other case |

### Layering

| Gap | Rule | Change |
| --- | --- | --- |
| Extending or reading a chain changed the chain it came from | promise | `Multi.on` copies every source. An object that Python cannot copy is shared, see the corrections below. Tests: `test_extending_a_chain_leaves_it_unchanged`, `test_changing_a_result_leaves_the_chain_unchanged` |
| A misspelled option was ignored | explicit | `Multi._next` raises `TypeError` with the name. Test: `test_unknown_option` |
| Replacement by a list, a scalar or a null, and the reach of an option set late | test | `test_later_source_replaces`, `test_last_option_holds_for_the_whole_chain` |
| The README did not say which source wins, nor how far strict mode reaches, and its example missed a field | reference | README, sections "API" and "Parse env vars", and the chain example |

### Environment and arguments

| Gap | Rule | Change |
| --- | --- | --- |
| Arguments did not convert text to numbers | owner, promise | `Multi.cli` turns strict mode off, as `Multi.env` does, for the whole chain. README updated. Test: `test_text_converts` |
| Two shapes for one key lost a value | explicit | `_combined` refuses them. Test: `test_two_shapes_for_one_key` |
| A list given a key reported an order error | promise | `_name_path` checks the format, before `_combined` checks the order. Test: `test_ls_with_a_key` |
| Capitals changed the order in which indexes were read | promise | The variables are sorted by their lower-case name. Test: `test_order_ignores_capitals` |
| `${NAME}` from the environment and a stray argument had no test | test | `test_nested_config_reads_the_environment`, `test_invalid` |

### Dataclasses

| Gap | Rule | Change |
| --- | --- | --- |
| A default dataclass instance was turned into data and read again, and failed where the data says less than the instance | promise | `_parse_default` reads the data of the instance first, as before, and keeps a copy of the instance where that reading is refused. Tests: `test_default_instance_is_read_as_data`, `test_default_instance_is_kept`, `test_default_instance_of_another_type_is_read_as_data`, `test_default_instance_with_an_init_var`, `test_instance_given_through_dict` |
| An `InitVar` followed other rules than a field for its name and its absence | align | `_constructor_args` lists both. A default of an `InitVar` stays with the constructor, as before. Tests: `test_initvar_follows_the_rules_of_a_field`, `test_absent_initvar_takes_its_default_as_written` |
| One unknown annotation hid the others | promise | `_type_hints` resolves each field alone. Tests: `test_unknown_annotation_blames_its_own_field`, `test_unknown_annotation_in_a_list`, `test_unknown_annotation_on_a_field_never_read` |
| Null is not absence, and only prose said so | test | Clause of the law on absent fields. Test: `test_null_is_present` |

### Values

| Gap | Rule | Change |
| --- | --- | --- |
| A HOCON duration in milliseconds did not load into `relativedelta` | align | The `relativedelta` branch converts a `timedelta`. Test: `test_milliseconds` |
| Half a year or half a month was rounded | explicit | The `relativedelta` branch refuses them. Test: `test_fractional_calendar_units` |
| Bare `typing.Tuple`, `Mapping` and `MutableMapping` were not refused as untyped | promise, align | `__parse` raises `MissingTypeException` where it would fill them. Tests: `test_bare_collection`, `test_bare_sequence` |
| A wrapped type behaved otherwise in a union and when absent | promise | `_kinds` and `_constructor_args` unwrap it. Tests: `test_absent_field_with_wrapped_type`, `test_absent_field_with_alias`, `test_wrapped_bool_and_str_keep_text`, `test_aliased_bool_and_str_keep_text` |
| An offset kept as written had no law and no test that tells it from a conversion | test | Clause of the law on dates. Test: `test_offset_is_kept` |
| Accepted and refused forms without a test | test | `test_text_that_is_no_number`, `test_text_that_spells_no_value`, `test_duration_without_unit`, `test_bytes_are_utf8`, `test_numbered_object`, `test_mapping_refuses_other_values`, `test_any_tuple_and_null`, `test_unsupported_annotation` |

### Alternatives

| Gap | Rule | Change |
| --- | --- | --- |
| The refusal of a union hid the inner mistake | align, on the interface | `__parse` lists the reason of each member that refused more than the type of the value. The message is longer. Where every member refused the type of the value itself, or where the value is null, it stays as it was. Tests: `test_union_gives_the_reasons`, `test_union_names_an_unexpected_key`, `test_union_of_wrong_types_has_no_reason` |
| `_type` matched a part of a name | promise | `_is_named` compares whole parts. Tests: `test_type_is_compared_whole`, `test_type_names_a_subclass` |
| An unknown `_type` gave no reason, and a numeric one crashed | explicit | `__parse` refuses it and quotes it. A null or an empty one still counts as absent. Tests: `test_type_names_no_subclass`, `test_empty_type_selects_nothing` |
| A text that is no date in one subclass ended the load | align, on the union | The interface tries the next subclass. Test: `test_parse_failure_rules_out_one_subclass` |
| `ignore_unexpected` dropped the key that tells two subclasses apart | align, on the union | The interface first tries without dropping. Test: `test_ignore_unexpected_keeps_the_deciding_key` |
| A `slots=True` subclass was ambiguous with itself | promise | `_dataclass_children` keeps one class per declaration. Test: `test_slots_subclass_is_one_subclass` |
| Ambiguity in a union, null without `None`, the order of two members, and an untyped collection among alternatives | test | `test_ambiguity_ends_a_union`, `test_null_without_none`, `test_first_member_that_accepts`, `test_untyped_collection_ends_a_choice` |

### Errors

| Gap | Rule | Change |
| --- | --- | --- |
| Messages without a path, or with another form of it | promise, align | `__parse` and `_sequence_from` name the path. Test: `test_message_has_the_path` |
| Exceptions of the readers escaped | promise | `_yaml_load`, `_toml_loads`, `_hocon_parse` and `_decode` wrap them. Tests: `test_yaml_scalar_errors`, `test_hocon_values_that_do_not_combine`, `test_bytes_that_are_not_utf8` |
| Failures of a flat name did not name it | align | `__env_vars_parse` and `__cli_parse` open each message with the variable or the argument as typed. Tests: `test_ls_order`, `test_failures_name_the_argument_as_typed` |
| A date or a duration out of range raised `OverflowError` | align | The branches of `__parse` raise `ParseException`. Tests: `test_text_that_spells_no_value`, `test_hocon_duration_out_of_range` |
| The same exception names stood in two notes | align | The names are in [errors](decisions/errors.md) alone |

### Dumping

| Gap | Rule | Change |
| --- | --- | --- |
| A null over another default was lost | owner, promise | `__generate` writes it, and TOML and properties refuse it |
| HOCON output changed or lost values | promise | `__to_hocon` reads its text back and falls back on JSON text |
| Output files followed the locale | align | `dump` writes UTF-8 with plain line feeds |
| Properties left out empty objects, and wrote keys and numbers that do not read back | explicit | `__to_properties` writes `{}` and refuses the rest |
| An enum value could name another member | promise | `__generate` writes the name when the value does not load as the same member |
| A duration with no ISO 8601 form, a value of an unknown type, and two keys of one text form changed without a word | explicit | `_relativedelta_iso` and `__generate` refuse them. YAML still writes a set, and HOCON, TOML and properties a `Decimal`, listed in `_OWN_TYPES`. HOCON and properties no longer write the Python text of any other type: `{1}` in HOCON did not load back as a set, nor `1j` as a number. Test: `test_types_that_some_formats_hold` |
| `__to_toml` repeated conversions of `__generate` | none, clean-up | The copies are gone |
| The letter case of `out` had no law and no test | align, on the loader names | Part of the law on formats. Test: `test_dump_format_in_any_case` |

### Command

| Gap | Rule | Change |
| --- | --- | --- |
| `-o JSON` was refused where `dumps` accepts it | align | The `-o` argument is lower-cased before it is checked. Test: `test_format_in_any_case` |
| Each format, the default, both kinds of failure, an unknown format and the installed script | test | `TestCommand` |
| The help of `-d` and the README sample named things that do not exist | reference | Help text, and README, section "CLI usage" |

### Promises and releases

| Gap | Rule | Change |
| --- | --- | --- |
| A list or a mapping at the root had no law | test | Clause of the law on one class. Test: `test_list_root` |
| No test loaded one class from every source, and none gave a section to `parse` | test | `test_every_source`, `test_parse_section` |
| The README promised the same api as the json package, which takes an open file | reference | README speaks of the same names, with a path |
| The package description left out the command line | align | `pyproject.toml` |
| Pyright refused the fields of a loaded config | promise | `parse`, `Multi.on` and the one-shot functions state their return type. Test: `test_types_are_shipped` |
| A release had no model, though 4.0.0 stood tagged and not published | model law | Law on the states of a release in [releases](decisions/releases.md) |
| Python versions and `__version__` had no test | test | `test_supported_python_versions`, `test_version_attribute` |
| The hook on commit messages was never installed | promise | `default_install_hook_types` in `.pre-commit-config.yaml` |
| The `tag` input of `release.yml` defaulted to the tag of 4.0.0 | none, clean-up | The default is gone, the input is required |
| `CHANGELOG.md` opened on 3.7.1, and the README named the old branch | reference | Section moved, and README, section "Getting started" |

### Verification

Each law was then judged again on inputs meant to break it. Two more rules settle what was refuted:

- **released**: what the released version accepts stays accepted, unless a source or a fix above decides otherwise.
- **narrow**: a law stops where the product stops, and no code is added for an input nobody relies on.

| Refuted | Rule | Change |
| --- | --- | --- |
| A default written as text inside a default instance stayed text | released | `_parse_default` |
| An absent section whose own default does not fit its type was refused | released | `__parse` builds the class from its defaults. Test: `test_absent_dataclass_is_built_from_its_defaults` |
| `InitVar[R] = None` left out was refused | released | `__parse` leaves the default to the constructor |
| `_type` null or empty was refused | released | `__parse` reads it as absent |
| A set in YAML and a `Decimal` were refused by a dump | released | `_OWN_TYPES` |
| `allow_missing` failed for a path under a regular file, and for a missing file given as a `Path` | released | `Multi.file`. Test: `test_allow_missing_path_object` |
| A YAML syntax error in a string lost its excerpt | released | `_yaml_load` gives PyYAML the text itself. Test: `test_yaml_error_quotes_the_text` |
| An item added to a list of a nested config was lost | explicit | `__env_vars_parse` completes plain data. Test: `test_nested_config_completed` |
| A `time` field read the day `20000101` as 20:00:01.01 | promise | `__parse`. Tests: `test_digits_of_a_time_and_of_a_day`, `test_text_that_spells_no_value` |
| A numbered object inside a tuple, or a default, was refused | align | `_sequence_from` reads any mapping. Test: `test_numbered_object` |
| A result shared a default instance with the next load | promise | `_parse_default` copies its fields, or the instance. Test: `test_default_instance_is_not_shared` |
| Exceptions of Python and of the readers reached the user: a list root in TOML, a subclass of `str` in YAML, text that UTF-8 cannot encode, an annotation that is no expression, a `²` in a name, a dotted name beside a nested config | promise | `dumps`, `dump`, `__generate`, `__parse`, `_type_hints`, `__env_vars_parse`. Tests: `test_toml_root_is_an_object`, `test_subclasses_are_written_as_their_base`, `test_text_that_utf8_cannot_hold`, `test_annotation_that_is_no_expression`, `test_digits_outside_the_grammar`, `test_nested_config_completed_by_a_dotted_name` |
| `None` in a union against an untyped collection | released | A null and a text go on to the next member, see the last revision |
| Generic dataclasses with parameters, a name quoted inside `InitVar[...]`, durations written as `P0001-02-03T04:05:06`, `PT`, offsets with seconds, a reference inside a list that is the whole nested config, a line that holds only a tab in YAML, silence while HTTPS opens | narrow | The laws name the supported form |
| Round trip of a default that is a subclass or has keys that are not text | narrow | Conditions of the law on the round trip |
| Text that the same helpers refuse was decided in many copies | align | `__parse_type` raises it for `_sequence_from` and most branches of `__parse`, so one marker holds the kind and the place |
| Markers on forwarders, or missing on the deciding line | none, placement only | The order of a chain, its options, the root types, the types of subclasses, what counts as an object, the text that `dumps` returns, the tag that a release checks out. `Multi.string` has no default loader of its own any more, so `_loader_for` decides HOCON |

### Last revision

The same inputs then ran on the released version and on this tree, and each difference without a source was settled.

| Found | Rule | Change |
| --- | --- | --- |
| The copy of a default instance lost what the released reading gave: text inside a list or a mapping, an instance under `Any` or `dict`, a lock made in `__post_init__`, the declared class | released | `_parse_default`, one mechanism in place of a copy and its exceptions. Tests: `test_default_instance_is_read_as_data`, `test_default_instance_that_cannot_be_copied` |
| `Mapping \| None` left out, `Mapping \| str` given a text | released | `__parse` raises `MissingTypeException` only where it would fill the collection. `list` and `dict` follow the same rule. Test: `test_bare_collection` |
| A JSON key with a dot or a sign, outside an object given to `string`, was split or lost its sign, and two objects under one key kept the last | released, and a question for the owner | `_quoted_keys` gives pyhocon the key between quotes. Test: `test_json_keys_outside_a_string` |
| `allow_missing` failed on a name that no file can have | released | `Multi.file`. Test: `test_allow_missing_name_that_no_file_has` |
| `P_A_0` beside `P_A__1` was refused | released | The branch is gone, and `_name_path` refuses what is no index. A `P_A_2` beside the two loads as well, since the items are put in order once every name is read. Test: `test_ls_index_after_two_underscores` |
| A key `1` became the text `'1'` in YAML | released | `__generate` keeps the keys YAML has a form for. Test: `test_yaml_keeps_its_own_keys` |
| An unknown `out` was hidden by a value without a form | released | `dumps` checks the name first. Test: `test_unknown_dump_format` |
| A `Decimal` lost digits, or became infinite, in the JSON form of HOCON output | explicit | `__to_hocon` refuses it. HOCON syntax writes it whole. Test: `test_decimal_beside_text_that_needs_json` |
| `1275` was midnight for a `time` field | promise | `__parse`. Test: `test_text_that_spells_no_value` |
| Exceptions of Python for an annotation that fails, an alias without a value, a field declared `type`, and a number of thousands of digits in JSON | promise | `_ANNOTATION_ERRORS`, `_unwrap_type`, `_dataclass_children`, `_HOCON_ERRORS`. Tests: `test_annotation_that_raises`, `test_alias_of_an_unknown_name`, `test_annotation_of_any_class`, `test_number_that_python_refuses` |
| A variable outside the prefix could fail the load by its name | promise | `__env_vars_parse` sorts only the variables it reads. Test: `test_variables_outside_the_prefix_are_not_read` |
| The items of a YAML set, a lone carriage return in TOML, the second form of ISO 8601 durations, `24:00` | narrow | The laws or their prose name what is supported |
| Markers on bytes given for a list, on a properties dump that does not read back, on an absent file, on an annotation | none, placement only | Each is on the condition that decides |

Some differences with the released version stay, without a source of their own, since a fix needs them:

- Seven digits or more are no longer a time: `12300050` and `20200102` are refused. Python's reading cannot tell the two apart.
- An enum member whose value would not load back as the same member is written by its name, for the round trip of issue #54.
- `NewType` and alias of `bool` follow `bool` in a union with `str`, and keep the text.
- A native `timedelta` fills a `relativedelta`, so the union `relativedelta \| timedelta` gives the first. Python dicts alone hold such a value.
- JSON and HOCON output write a key `True` as `"True"` and `None` as `"None"`, the text that a load of YAML gives, where the released version wrote `"true"` and `"null"`.
- Properties output refuses an infinite number and an empty collection is written, since leaving either out of the text loses it.
- `None` or bytes given to `string` raise a `ParseException`, where Python's own error came out.

### Answers on keys, sources and layering

These were open questions. Each answer follows a rule above, and where a silent loss and a refusal were both possible, the refusal.

| Question | Rule | Change |
| --- | --- | --- |
| Is a dot in a key a level or a part of the name? | explicit, and the round trip of issue #54 | A part of the name, except outside quotes in HOCON and properties text. `_tree` turns every source into plain data, in place of the tree of pyhocon that splits keys. Two objects under one JSON key merge from every source. An empty key is refused with its place. `test_json_keys` replaces `test_json_keys_outside_a_string`. Tests: `test_dot_in_a_key_is_part_of_the_name`, `test_dot_in_a_key_of_a_dict`, `test_quotes_of_a_parsed_tree`, `test_empty_key`, `test_dot_in_a_name`, `test_key_with_a_sign_loads_back` |
| Are `max-size` and `max_size` one key? | promise of a file followed by the environment, explicit | One key for a field of a class. A merged object keeps the object of each source (`_Merged`), and `_one_spelling` merges them again under the names of the fields, so no second walk over the types is needed. Tests: `test_later_spelling_wins`, `test_later_spelling_wins_inside_an_object`, `test_environment_overrides_a_dashed_key`, `test_one_source_with_both_spellings`, `test_both_spellings_in_a_mapping` |
| What does `env` promise without a prefix? | explicit | `Multi.env` refuses an empty prefix, and `UNSAFE_UNPREFIXED` reads every variable. Tests: `test_empty_prefix_is_refused`, `test_unprefixed`, `test_prefix_keeps_the_grammar` |
| What type do the keys of `dict[int, int]` have? | promise, explicit | The declared type, in the mapping branch of `__parse`. `_key_text` writes keys that load back. Tests: `test_mapping_keys_have_their_type`, `test_mapping_key_that_does_not_fit`, `test_mapping_keys_given_through_dict`, `test_keys_load_back` |
| Can the environment give a number to a `Literal` or an enum? | align, on `int` and `float` | Yes, while strict mode is off, after every text (`_listed_number`). Tests: `test_listed_value_from_text`, `test_enum_number_from_text` |
| When one source gives a value twice, which one counts? | explicit for variables, the order for arguments | The later argument by its position, and the more precise variable. Two variables with one name are refused, also by a doubled underscore. Texts nested in one another merge. `__names_parse` serves both. Tests: `test_later_argument_wins`, `test_two_variables_for_one_key`, `test_precise_name_wins_over_a_nested_config` |
| Does a later `env` undo an explicit `strict=True`? | explicit | `Multi._relax` refuses the step until it is given `strict`. Test: `test_strict_written_before_env_or_cli` |
| Does `dataconf` look for the class in the current directory? | promise | Yes, outside safe-path mode, in `cli.run`. Test: `test_module_in_the_current_directory` |
| Do `file` and `load` accept a `Path`? | align, on `dump` | Yes. Test: `test_path_object` |
| Which exception does broken HOCON text raise? | align, on the majority | `ParseException`. `test_hocon_syntax_error_has_a_position` expects it now. Test: `test_broken_hocon` |
| What happens when a list root meets another source? | explicit | `_layer` refuses a list beside keys, keeps the later of two lists, and passes over a source with no key. Tests: `test_list_root_beside_keys`, `test_list_root_beside_a_list_or_nothing` |
| Which enum member does a text mean when it is the name of one and the value of another? | released | The name, now a clause. Test: `test_enum_member` |
| Does an enum name match in any letter case? | promise, the sample of discussion #13 | Yes, after the exact name and the value, when one member matches. Test: `test_enum_name_in_any_letter_case` |

Two points followed from these. A null in a nested list of HOCON text is now `None`, since `_tree` reads it. A key of a default that does not have its declared type is refused, such as `{1: 2}` for `dict[str, int]`, as a value of a default is.

### Answers on classes, values, dumps and releases

These were open questions too, settled by the same rules.

| Question | Rule | Change |
| --- | --- | --- |
| Should a dump that fails leave the file as it was? | explicit, no loss on a refusal | `dump` encodes the whole text before it opens the file. Test: `test_failed_dump_leaves_the_file` |
| Does `_type` choose in a union of dataclasses? | explicit | Yes. `__parse` refuses a `_type` that does not name the dataclass it fills, so a union goes on to the next member, and a field with a single class refuses it. Null and empty text choose nothing, and a field named `_type` is data. Tests: `test_type_chooses_in_a_union`, `test_type_that_names_another_class`, `test_field_named_type_is_data` |
| Should a dump write `_type`? | promise, the round trip of issue #54 | Yes, under an interface and in a union of several dataclasses. `__generate` follows the declared types (`_kinds`, `_item_kinds`), and `_type_name` gives the shortest name in a union and the full one under an interface. Tests: `test_class_of_a_choice_loads_back`, `test_type_is_written_where_there_is_a_choice`, `test_type_tells_two_classes_of_one_name_apart`, `test_field_named_type_is_dumped_as_data` |
| May a `date` field cut an hour, or a `time` field invent one? | explicit | No, both refuse, as text and as a native value. `test_digits_of_a_time_and_of_a_day` lost its two lines that read a day as a time. Tests: `test_date_or_time_that_holds_more`, `test_date_or_datetime` |
| Does an error raised by the class itself end the load of a union? | align, on a plain field and an interface | Yes. `_REFUSALS`, the exceptions that let the load try another type, holds those of dataconf alone. Test: `test_error_of_the_class_ends_the_load` |
| How deep are absent sections created? | promise, the need of issue #222 | Any depth, in `_absent_section`. A class that requires itself is refused. Tests: `test_absent_sections_at_any_depth`, `test_class_that_requires_itself` |
| Does an ambiguous nested part end an interface as it ends a union? | align, on the union | Yes. Test: `test_ambiguity_ends_an_interface` |
| Is a wrong value in a default instance refused, and which class does a default instance keep? | released for the first, explicit for the second | It is refused, and the instance keeps its own class. `_default_tree` turns each instance of a default into an object that remembers its class, also inside another instance, a list or a mapping, and `__parse` fills that class. This replaces `_parse_default`. Tests: `test_default_instance_with_a_wrong_value`, `test_default_instance_keeps_its_class`, `test_default_instance_that_its_constructor_cannot_rebuild`, `test_default_instance_is_not_shared` |
| Is installation beside other packages a promise? | promise, the fix of issue #144 | Yes, a law on the ranges of the dependencies. The ranges stay as they were |
| Does a higher minimum Python count as a breaking change? | released, three times | No, a clause of the law on the next version |
| Are tags written `vX.Y.Z` or `dataconf-vX.Y.Z`? | promise, the README | `vX.Y.Z`. `include-component-in-tag` is `false` in `release-please-config.json`. The Release workflow passes the tag on as it receives it. Test: `test_release_tags` |

One point followed from these. An instance inside a default list or mapping is checked and copied as well, where 4.0.1 kept it as it was.

### Final verification

The laws were judged a last time, on the revised tree, and the last question was answered.

| Found | Rule | Change |
| --- | --- | --- |
| An absent `InitVar` with a default was refused where its annotation cannot be resolved | released | `__parse` looks at the absence first. Test: `test_absent_initvar_with_an_unknown_annotation` |
| A default instance read as data lost its `init=False` fields | released | `_default_tree` takes every field. Test: `test_default_instance_read_as_data_keeps_computed_fields` |
| A default instance whose class writes its own `__init__` failed with a `TypeError` | released | `__parse` rebuilds an instance through a constructor that takes exactly its fields, and copies any other. Test: `test_default_instance_of_a_class_with_its_own_constructor` |
| A dump wrote a subclass of a subclass, and no load found it | promise, the round trip of issue #54 | `_dataclass_children` walks down every level, and the nearest level that fits counts, so what loaded before gives the same class. Tests: `test_subclass_of_a_subclass`, `test_subclass_with_two_parents_is_one_subclass` |
| An abstract dataclass ended the load of a union or an interface with a `TypeError` | released | `__parse` refuses it, so the next candidate is tried. Test: `test_abstract_dataclass_is_never_built` |
| `Annotated` was refused behind an alias or a `NewType`, and inside `InitVar[...]` | align, on a field | `_unwrap_type`. Tests: `test_annotated_type_behind_another_name`, `test_annotated_type_behind_an_alias` |
| May a `date` or a `datetime` field read a month or a year? | explicit, as for the hour | No, nor a week. `_with_day` refuses them. Test: `test_date_names_its_day` |
| An argument that gives a whole list kept an item of the arguments before it | explicit | `_combined` leaves the earlier items out. Test: `test_later_argument_wins` |
| `P_A_0_` beside `P_A__0_` lost a value | explicit | Each name is read as the path of a key. An argument counts by its position and a variable by the length of its path, and two variables with one path are refused. So `P_A_0_0` completes `P_A__0_`. Tests: `test_two_variables_for_one_key`, `test_precise_name_wins_over_a_nested_config` |
| An unknown option came out after the source was read, or never | explicit | `_check_options` opens each step. Test: `test_unknown_option_comes_before_the_source` |
| `out` failed on a constant with an `AttributeError`, and `dump` declared a text path alone | align, on `loader` and `file` | `dumps`, `dump`. Tests: `test_dump_format_by_constant`, `test_unknown_dump_format` |
| Messages named internal classes, or no place, or a dump during a load | promise | `_given_type`, and `__generate` refuses what a format cannot hold while it knows the path. `__to_toml` and its copies of that refusal are gone. Tests: `test_message_names_no_internal_class`, `test_bytes_key_that_is_not_utf8`, `test_refusal_names_the_place` |
| `P_A_="[${NAME}]"` failed with an error about a class of pyhocon | align, on an object | `_parse_hocon` gives pyhocon the list inside an object. Test: `test_nested_config_reads_the_environment` |
| A HOCON duration too large for Python raised `OverflowError` | align | `_HOCON_ERRORS`, and `_parse_written`. Test: `test_hocon_duration_out_of_range` |
| `UNSAFE_UNPREFIXED` left out `0_B`, which a prefix reads | align | `_NO_ENV_NAME`. Test: `test_unprefixed` |
| No tag of the last release has the new form, so release-please would count the whole history | promise | `bootstrap-sha` in `release-please-config.json` names the commit of 4.0.1, and release-please ignores it once a release of the new form exists. Test: `test_release_tags` |
| A `T` alone and the second form of ISO 8601 durations, `Infinity` in JSON output, the encoding of what the command prints, an exception of dataconf raised by a class, the HOCON path `labels."a.b"` | narrow | The laws, their prose or the README say what is supported |
| Laws whose deciding code had no marker | none, placement only | `_default_tree`, `_item_kinds`, `_tree` and the `push` trigger of `tests.yml` have one |

### Corrections before 5.0.0

Two audits of the code, one for bugs and one for soundness, led to these.

| Found | Rule | Change |
| --- | --- | --- |
| Loads of HOCON in several threads refused good text, and a refused text left a setting of pyparsing changed for the whole process | promise, the reuse of a chain | `_pyhocon_parse`, the one place that calls the parser of pyhocon, holds a lock and puts the setting back. Tests: `test_reading_hocon_leaves_pyparsing_as_it_was`, `test_hocon_in_several_threads`, `test_load_inside_a_load` |
| A tree of objects was read once per candidate class at each level, and the order of unexpected keys changed from run to run | explicit | `_parse_dataclass` checks the keys of an object, then its plain values, before it reads what is nested. Tests: `test_tree_is_read_once`, `test_keys_are_checked_before_values` |
| A YAML key given twice lost its first value | explicit, as TOML does | `_YamlLoader`. Tests: `test_yaml_key_given_twice`, `test_yaml_merge_keys`, `test_yaml_keys_that_are_no_plain_value` |
| A nested config that does not parse printed the grammar of pyparsing, and its own text | promise, the place of a failure | `__names_parse` gives the line and the character, in the message and in the traceback. Test: `test_bad_nested_config_keeps_its_text_out` |
| A byte order mark was refused, except in YAML | align | `_decode`. Test: `test_byte_order_mark` |
| A `relativedelta` too large raised `OverflowError` in a dump | align | `_relativedelta_iso`. Test: `test_value_without_text_form` |
| The annotation of `dict` could not be read, and `timeout` excluded `0.5` | promise | `main.dict`, `Multi.dict` and `Multi.url`. Test: `test_annotations_resolve` |
| A class defined again was ambiguous with itself | promise | `_is_replaced` looks at what the module holds under the name. Two classes made by a function stay ambiguous. Test: `test_class_defined_again_replaces_the_former` |
| A `Decimal` or a logger was refused as no instance of its own class, and an object in a Python dict that Python cannot copy raised a `TypeError` | promise, a value that fits | `_is_held` and `_copied`. Law on [unread classes](decisions/values/unread-classes.md). Tests: `test_instance_of_a_class_without_text`, `test_text_for_a_class_without_text` |
| A field declared `object` let `_type` build any dataclass of the process | explicit | `_parse_interface` refuses it and points to `Any`. Test: `test_object_points_to_any` |
| Properties output took 2.3 s for 800 entries | none, speed | `__to_properties` checks 50 lines at a time, and takes 0.35 s. 700 random dumps give the same text and the same refusals as before. Test: `test_properties_of_many_entries` |
| An enum member that is also a path was written as `E.A` | promise, the round trip of issue #54 | `__generate` looks at the enum first, and takes the name that no base class hides. Test: `test_enum_member_of_another_type` |
| An enum member that is also a tuple was refused as a default and in a Python dict | released | `_default_tree` and `_tree` look at the enum first. Test: `test_enum_member_that_is_a_tuple` |

## Removed

| Candidate | Where its content went |
| --- | --- |
| The check of the default of an `InitVar` and of an absent section | Out, the released version leaves both to the constructor |
| The refusal of a null `_type` | Out, pull request #45 reads it as an absent key |
| HOCON as the format of a string, the YAML and TOML loaders, the suffix, the URL path and the explicit loader, one law each | Merged in the law on the choice of a format |
| JSON and properties through the HOCON path | Split between the laws on HOCON and on JSON |
| The api names the medium and the loader names the content | Prose of [sources](decisions/sources.md) |
| A `None` given to `dataconf.dict` | Out, no source and no reason |
| The value 10 of the timeout | Out, a default with no reason |
| Missing file, optional file, missing URL and query of a `file:` URL, one law each | Clauses of one law on unreadable sources |
| Third-party scope, such as YAML 1.1 words | Out, an absence. Comments opened by `!` stay in prose |
| The order of sources and the merge of objects, one law each | One law on precedence |
| The empty chain | Clause of the law on precedence |
| `strict` and `ignore_unexpected` along a chain, one law each | One law on options |
| Options and sources left unchanged, one law each | One law on reuse |
| One-shot functions equal to chains of one step | Out, no reason stated, and only forwarders carry it |
| The reading of numbers, objects and nested lists in a name, one law each | One law on lists |
| The references and the refusal of a nested config | Clauses of its law |
| Empty keys and keys made of a number | Clauses of the law on nesting |
| Fields with capitals, out of reach of flat names | Prose of [environment and arguments](decisions/environment-and-arguments.md) |
| `P_A__` read as `P_A_`, `--a --b`, `--a=1` | Out, no source |
| Missing field, absent optional, implicit creation, its refusal and the default, one law each | Rows of one law on absent fields |
| A partial config completes a nested default | Prose, a consequence of the same law |
| Typing mistakes as the reason to refuse unknown keys | Out, no source states it |
| `ignore_unexpected` | Clause of the law on unexpected keys |
| A value must already have its declared type | Narrowed to numbers in strict mode. The general part is the law on a value that fits or a failure |
| The exact names of the exceptions in [values](decisions/values.md) | [errors](decisions/errors.md) |
| The name of an enum member before its value | Out of the law at first, and now a clause of it |
| Null, text, numbered object and empty object for a list, one law each | Rows of the law on lists |
| Aliases with parameters, bare `Final`, `set`, `frozenset`, `Sequence`, enum values of other types | Out, they fail and no source promises them |
| Optional types | Clauses of the law on unions |
| `_type` as an expected key | The law on unexpected keys |
| The alphabetical order of subclasses | Out, it only orders messages |
| Two classes of one name in one module | Out of the laws. An interface refuses them as ambiguous, unless the module holds one of them under that name, which a clause now says. A union takes the first. Prose of [dumping](decisions/dumping.md) |
| The position of a list item in a path | Out at first, and now a clause of the law on places |
| The line and character of a HOCON syntax error | Row on the position in a text |
| The exceptions of Python for access failures | The law on unreadable sources |
| Formats that keep a null | Prose of [dumping](decisions/dumping.md), a consequence of the round trip |
| Null, dotted key, bytes and durations refused by a dump, one law each | Clauses of one law on refusals |
| `yml` as a name for `out` | Out, no source |
| The three required options of the command, one law | Head of the law on the command |
| The pull request of a release and its publication, one law each | Rows of the model law of a release |
| No `PYPI_TOKEN` | Prose, an absence |
| The list of supported Python versions | The package metadata, which the law names |
| Minimum versions of dependencies | The values are out. The form of a range is a law of [releases](decisions/releases.md) |
| Model laws for a load, a chain, an environment key or a command run | Out, none of them keeps a state a caller sees |

## Open

No draft is left, and no question for the owner.

### Work left

- **The class at the root of a dump.** `dumps` knows the class of the instance it is given, and no declared type. A config loaded through an interface at its root is written without `_type`, and does not load back where two subclasses have the same fields. Passing the declared type would take a new argument.
- **Public documentation.** The `docs` list of the Silcrow block is empty, so no law is marked as a public promise. The owner has to name the public documentation first.
- **Depth of a config.** Each level of nesting takes two calls since `__parse` hands each type to a function of its own, so the recursion limit of Python ends a load at about 245 nested objects, and at about 490 in 4.0.1.
- **`__version__`.** The marker is on its import in `dataconf/__init__.py`, and its pin skips the number, which each release changes. The equality with the metadata is held by `test_version_attribute`, and by the `extra-files` entry of `release-please-config.json`, which no marker can carry since JSON has no comments. Reading the number from the metadata would put the decision in one line of code.
- **Shared defaults.** A change to a result can still show in the next load, as in 4.0.1, through a plain default of a section that is left out, `f: Frozen = Frozen([1])`. The class builds itself there and hands out the same object, and a copy would fail on one that cannot be copied.
- **Quotes inside a HOCON key.** pyhocon cuts the key `"a\"b"` at its quote and `"""a.b"""` at its dot, and refuses the path `labels."a.b"`, as in 4.0.1. JSON text holds such keys whole. The fix belongs in pyhocon.
- **HOCON text joined to a word that pyhocon reads.** `3d-model` loads as `relativedelta(days=+3)-model`, `true story` as `Truestory`, and `"http://x?debug="${debug}` ends in `True`, as in 4.0.1. The source text is gone when dataconf sees the value. The README asks for quotes, which do not help the reference. The fix belongs in `format_str` of pyhocon.
- **Speed of HOCON.** pyhocon takes a time that grows with the square of the entries of an object: 800 flat keys load in 1.5 s, and their HOCON output takes 0.4 s, most of it in the same check.
- **YAML aliases and texts that include themselves.** 304 bytes of nested aliases take 5 s, and `a: &a [*a]` or a HOCON file that includes itself raises a `RecursionError`, as in 4.0.1.
- **A fork during a load.** A process forked while another thread reads HOCON starts with the lock held, and its first HOCON load waits forever. Python itself warns against such a fork.
- **An include from the same process.** A HOCON text that includes a URL served by the process that loads it waits forever, if the handler of that URL loads HOCON in another thread, since the load holds the lock. 4.0.1 answers.
- **A key that combines members of a `Flag`.** A dump writes it as `R|W`, which no load reads back. 4.0.1 failed in the dump.
- **An untyped tuple or mapping beside a typed one.** `Tuple \| dict[str, int]`, with the bare `typing.Tuple`, refuses an object that 4.0.1 gave to the second member, since `test_missing_type` asks an untyped tuple to refuse an empty object.
- **Files no pin reads.** `py.typed` is empty, and the return types of the loading functions are signatures. The marker is on `parse`, the function they all end in, and `test_types_are_shipped` holds the others.
- **Kind and place of a refusal.** The markers are on `__parse_type`, the shared refusal, and on `path_to_str`, the shared form of a path. The branches with a message of their own, for an enum, a literal, a union, an interface, an annotation, a missing field, an unexpected key, the length of a tuple, a missing type or a text that does not parse, raise under the laws of their own subject. Holding the law on places there would take a marker on every `raise` of `__parse`.
- **`uv.lock`** records dataconf 4.0.0, and CI passes because it uses `--frozen`.
- **Repository description.** The one on GitHub leaves out TOML, which the README lists.
