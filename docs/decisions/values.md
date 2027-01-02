# Values

A config format has few types. HOCON and JSON know text, numbers, booleans, null, lists and objects, TOML and YAML add dates, and the environment has text alone. A dataclass declares many more: dates, durations, paths, enums, tuples. Each value must therefore be read as its declared type, and each reading is a chance to guess wrong.

dataconf converts a value where its text has one meaning for the declared type, and refuses it elsewhere, as [promises](promises.md) asks. See [dataclasses](dataclasses.md) for how a class is filled, [alternatives](alternatives.md) for choosing among types, [errors](errors.md) for what a refusal says, and [unread classes](values/unread-classes.md) for objects that no text spells.

## Numbers and strict mode

In a file, `1` is a number and `"1"` is a text, and the author chose between them. An environment variable offers no such choice. Issue #35 reported that `int` and `float` fields could not be loaded from the environment at all, and pull request #36 answered with a strict mode that can be turned off.

**§ <a id="jygrfszgy">jygrfszgy</a> While strict mode is on, `int` and `float` fields refuse text, even text that spells a number.**

- (a) While strict mode is off, text that Python's `int` or `float` reads becomes that number, and any other text is refused.

`test_env_does_not_disable_strict_globally` holds both modes on the same class, and `test_strict_false_hocon` turns the mode off for a HOCON text. Which sources and callers turn it off is in [environment and arguments](environment-and-arguments.md) and [layering](layering.md). The mode concerns numbers, and the numbers and booleans that an enum or a literal lists: text becomes a date, a path or a boolean in both modes, by the rules below.

**§ <a id="fnb49grkm">fnb49grkm</a> A `float` field accepts an integer, and keeps it as an integer.**

People write `1` for `1.0`, and Python's own typing rules accept an `int` where a `float` is expected. The README example declares `b: float`, reads `b : 1` and prints `b=1`. `test_bool_not_accepted_as_float` holds the same case.

## Booleans

Python makes two mistakes easy. `bool("false")` is `True`, so a variable `DC_VAR=false` used to switch a setting on. And `True` is an instance of `int`, so `n = true` used to fill an `int` field. Pull request #254 corrected both.

**§ <a id="s0phjzxr2">s0phjzxr2</a> A `bool` field accepts a boolean or one of the words below, in any letter case and with or without spaces around it, whether strict mode is on or off.**

| row | text | value |
| --- | --- | --- |
| (a) | `true`, `yes`, `on`, `t`, `y`, `1` | `True` |
| (b) | `false`, `no`, `off`, `f`, `n`, `0` | `False` |
| (c) | any other text, the empty one included | a refusal |

`test_env_bool_string_cast` lists the words, and `test_env_bool_unrecognised_raises` the refusals. The words hold in strict mode too, since each has one meaning as a boolean: `test_boolean` reads `"false"` from HOCON, and `test_cli_bool_false` reads it from an argument.

**§ <a id="dz5r8tyx9">dz5r8tyx9</a> A boolean never counts as a number: `int`, `float` and enum fields refuse it.**

`test_bool_not_accepted_as_int`, `test_bool_not_accepted_as_float`, `test_bool_not_accepted_in_int_list` and `test_int_num` hold the refusals, and `test_bool_not_cast_to_int_when_non_strict` shows that turning strict mode off does not lift them.

## Paths, identifiers and bytes

Config formats have no path and no UUID, and only YAML has raw bytes. Pull request #126 added `Path`, and pull request #271 the two others.

**§ <a id="jtrwqnx3s">jtrwqnx3s</a> `Path`, `UUID` and `bytes` fields load from text.**

| row | declared type | value |
| --- | --- | --- |
| (a) | `Path` | the path that the text spells |
| (b) | `UUID` | the UUID that the text spells, or a refusal when it spells none |
| (c) | `bytes` | the text encoded as UTF-8, or a refusal when UTF-8 cannot encode it |

`test_path` and `test_newtype_uuid_bytes` hold them. Bytes are written back as UTF-8 text, so that a dump loads again (`test_bytes_dump_roundtrip`). UTF-8 has no form for half of a surrogate pair, which the JSON escape `\ud800` can leave in a text.

## Dates and times

TOML and YAML have dates of their own, and the other sources carry text. Pull request #32 read a `datetime` from ISO 8601 text, and #270, #271 and #273 added the dates of TOML, `date` and `time`.

**§ <a id="wcxge63vj">wcxge63vj</a> `date`, `time` and `datetime` fields load from ISO 8601 text, or from a native value of the source.**

- (a) If a text does not spell a real date or time, then it is refused.

- (b) A date given for a `datetime` field means midnight of that day.

- (c) If a value holds an hour for a `date` field, or a day for a `time` field, then it is refused.

- (d) A `datetime` or a `time` given with an offset from UTC keeps that offset, and one given without an offset stays without.

- (e) If a text names a year, a month or a week and no day, such as `2000-01`, then a `date` or a `datetime` field refuses it.

The README reads `"2000-01-01T20:00:00"`, and `test_datetime`, `test_date_field` and `test_time_value` hold the three types. `test_bad_datetime` holds the first refusal. The text is the one the source hands over: YAML reads an unquoted `12:30:00` as a number in base 60, so such a time needs quotes there. Python reads the eight digits of a day, `20000101`, as the time 20:00:01.01, and a `time` field refuses seven digits or more for that reason. Four digits are an hour and its minutes there, so `1275` is refused. Whether `24:00` alone is midnight or is refused follows the version of Python. `test_datetime` in `TestToml` holds midnight: the day the config gives is kept whole.

The opposite direction loses what somebody wrote. Cutting `2000-01-01T20:00:00` down to a `date` drops the hour without a word, and reading `2000-01-01` as a `time` invents midnight. Under `date | datetime`, every datetime became a date. Midnight is refused too, since somebody may have chosen that hour. `test_date_or_time_that_holds_more` and `test_date_or_datetime` hold the clause.

`2000-01`, `2000` and `2000-W01` are ISO 8601 for a month, a year and a week. Their first day would be invented, as midnight would above. Every form that names a day loads: `20000110`, `2000-W02-1` and the day of a year `2000-010` (`test_date_names_its_day`).

The two tests named `test_datetime` hold the clause on offsets. Python refuses to compare a time that has an offset with one that has none, so an offset added or dropped by the load would break the program that compares them.

## Durations

Issue #133 asked for ISO 8601 durations, as Pydantic reads them, and pull request #134 added them for `timedelta`. HOCON has durations of its own, such as `2s` or `3 days`, which pyhocon turns into a duration before dataconf sees them.

**§ <a id="gjwywnjqq">gjwywnjqq</a> `timedelta` and `relativedelta` fields load from ISO 8601 text that gives each amount its unit, such as `P1DT2H`, or from a duration the source already holds, such as `2s` in HOCON.**

- (a) If a text holds a word, a space or a number that belongs to no form of an ISO 8601 duration, as in `1 day`, then it is refused.

- (b) If a duration is given as a bare number, then it is refused, since nothing says its unit.

The README reads `"P123DT4H5M6S"` into a `timedelta` and `2s` into a `relativedelta`. `test_duration`, `test_relativedelta` and `test_timedelta_native` hold the accepted forms, and `test_bad_duration` the refused text. The README section "CLI usage" shows the refused number: "expected type <class 'datetime.timedelta'> at .duration, got <class 'int'>".

The supported form has a letter after each amount. The reader lets a little more through, which nothing here promises: a `T` with no time after it, as in `P1DT`, and a line break at the end. ISO 8601 has a second form, `P0003-06-04T12:30:05`, whose amounts the reader takes for a day of the calendar: it refuses a day `00` and reads the month `00` as `01`.

In quotes, or in an environment variable, `2s` is a plain text and no ISO 8601 duration. Without quotes, HOCON reads it as a duration even where the field is a `str`, which then needs the quotes.

A `timedelta` counts days, seconds and microseconds, and a month has no fixed number of days. `relativedelta` exists to hold the calendar units.

**§ <a id="syv390wdh">syv390wdh</a> A `relativedelta` field keeps the years and months of a duration, and a `timedelta` field refuses a duration that has any.**

- (a) If the years or the months of a duration are not whole numbers, then a `relativedelta` field refuses it.

`test_unsupported_duration_with_year` and `test_unsupported_duration_with_month` hold the refusal, and `test_relativedelta_roundtrip` the units that are kept. Half a month is as undefined as a month in days: `relativedelta` itself calls fractional years and months "ambiguous" and raises. Rounding `P1.5Y` to one year would hide that.

## Enums and literals

**§ <a id="bbeczeamd">bbeczeamd</a> An enum field loads from the name of a member, or from the value of a member given as the text or the integer that it is.**

Issue #2 asked for enums. Pull request #44 read names, and values when they are integers. Pull request #88 added text values, for a class whose member `HOURLY` is written `"hourly"` in the config, and pull request #271 gave every enum both readings. `test_enum`, `test_int_num`, `test_str_enum`, `test_strenum_class` and `test_enum_name_and_value` hold them.

- (a) A text that is the exact name of a member gives that member, even where it is the value of another.

- (b) While strict mode is off, a text that is no exact name and no value gives the member whose value is the number or the boolean it spells.

- (c) A text that matches none of these gives the member whose name it is in another letter case.

- (d) If several members have that name in other letter cases, then the load refuses the text and names them.

The name comes first because it is unique in its enum, which a dump relies on. With the value first, two members `A = "B"` and `B = "A"` would swap, and a member could be hidden by the value of its neighbour. Pull request #88 read values alone for an enum of texts, and pull request #271 put names first.

An environment variable has text alone, so without the second clause `APP_LEVEL=2` is refused for a member whose value is 2, the complaint of issue #35 for plain numbers. The class lists the values, so the text has one meaning. Text comes before numbers: where the values are `2` and `"2"`, the text `2` is the second (`test_enum_number_from_text`).

The sample of discussion #13 expects `red` and `RED` to give `Color.RED`, and the letter case is free for the words of a boolean and the names of a loader as well. A value is compared first, since somebody wrote it in the class with its case. `test_enum_name_in_any_letter_case` holds the order, and the refusal for an enum with both `Green` and `GREEN`.

**§ <a id="b9pzfjy3a">b9pzfjy3a</a> A `Literal` field accepts a value that equals one of its listed values and has the same type.**

- (a) While strict mode is off, a text that equals no listed text gives the listed number or boolean it spells.

The clause is the one of enums, for the same reason: `APP_REPLICAS=3` must be able to fill `Literal[1, 3]`, which has no name to use instead. Numbers come before booleans, so `1` is the number in `Literal[True, 1]` (`test_listed_value_from_text`).

Pull request #119 added literals as a lighter form of enum, and `test_literals` holds the match and the refusal of a value outside the list. Equality alone is too weak in Python, where `True == 1`. Pull request #271 added the type, and `test_literal_rejects_bool_for_int` holds it.

## Lists, tuples and mappings

A field declared `list` says nothing of its items, and filling it would hand out values nobody checked.

**§ <a id="c3y22kjv3">c3y22kjv3</a> The load refuses to fill a list, a tuple or a mapping whose type does not declare the type of its items.**

- (a) Each item is loaded as its declared type, and one item that does not fit fails the load.

`test_missing_type` holds the refusal, which comes even when the config is empty: the mistake is in the class. A list or a tuple is refused this way when it is given a list or an object, and a mapping when it is given an object. Any other value, such as a text or a null, does not fit whatever the items are, and is refused for that reason, as below. `test_bool_not_accepted_in_int_list` holds the check of the items, and the README loads a list of dataclasses this way. A program that does want open items says so with `Any`, as `test_list_any` does.

**§ <a id="gj88bxsaa">gj88bxsaa</a> A `list` or `tuple` field reads a sequence of items, or an object numbered like one, and refuses every other value.**

| row | value | reading |
| --- | --- | --- |
| (a) | a list, or another sequence of items that a Python dict holds, such as a tuple | its items, in order |
| (b) | an object whose keys read as the numbers 0, 1, 2 and so on, without a gap | its values, in the order of the numbers |
| (c) | an object with other keys, or with no key | a refusal |
| (d) | text or bytes | a refusal |
| (e) | null | a refusal |

Properties text has no list, and writes the first item of `foo` as `foo.0`. Pull request #271 reads that form, and `test_properties_list_indexes` holds it. An empty object numbers nothing, so it stays an object (`test_empty_mapping_is_not_a_list`).

Text is a sequence for Python, and `"ab"` would become `["a", "b"]` (`test_str_not_a_list`). Null used to give `None`, and the review of pull request #152 chose a failure over it, since "expecting a tuple and getting a null seems to break the safety this library wants to bring". It is no empty list either: `test_list` and `test_tuple` hold the refusal. A field that may be null says so, as `list[str] | None` in `test_list_none_union`.

Issue #147 asked for tuples so that a frozen dataclass can be hashed.

**§ <a id="ey2zmpjbj">ey2zmpjbj</a> A `tuple` field takes exactly as many items as its type lists, each read as the type at its position.**

- (a) `tuple[T, ...]` takes any number of items, each read as `T`.

- (b) `tuple[()]` takes only an empty list.

The README reads `[a, P1D]` as `Tuple[Text, timedelta]` and a list of three numbers as `Tuple[int, ...]`. `test_fixed_length_tuple` and `test_fixed_length_mismatch` hold the count, `test_empty_fixed_tuple` refuses an empty list for two items, and `test_empty_tuple_type` holds the last clause.

**§ <a id="jx2wqqx3h">jx2wqqx3h</a> A field declared as `dict`, `Mapping` or `MutableMapping` reads an object as a plain `dict`.**

- (a) If the value is null, or anything else that is no object, then it is refused.

- (b) Each key is read as its declared type, by the rules that hold while strict mode is off, and one key that does not fit fails the load.

- (c) If two keys are equal once they are read, then the load fails with a `ParseException`.

`dict[int, int]` used to hand out the key `'1'`, a text under a type that looks checked, and the review of pull request #152 names what is at stake: "the safety this library wants to bring". A source gives every key as text, whatever its format, so a key has no other way to spell a number than the one the environment has for a value, in strict mode too. `1` and `01` are two keys for the source and one for `int`, and keeping either would drop a value. `test_mapping_keys_have_their_type` and `test_mapping_key_that_does_not_fit` hold the clauses. A flat name of the environment gives its keys in lower case, and a nested config keeps their case.

Pull request #273 accepts `Mapping` (`test_mapping_annotation`). `test_dict` holds the plain form, and `test_dict_none_required` the refusal of null, for the same reason as a list. How a source turns its keys into text is in [sources](sources.md).

## Open values

Some settings have no shape the program can declare, such as the options it passes on to another library. Issue #34 reported that `Dict[Text, Any]` crashed. The discussion in pull request #45 weighed refusing `Any`, since it would hand out the internal tree, then a flag to allow it. Both lost: "`ConfigTree` should be internal only", and pull request #46 extended the support of `Any` instead.

**§ <a id="hbvzby4d3">hbvzby4d3</a> An `Any` field receives plain Python data: each object as a `dict` and each list or tuple as a `list`, at every depth, and every other value as the source gives it.**

`test_any`, `test_nested_any`, `test_list_any` and `test_tuple_any` hold it at several depths, and `test_any_tuple_and_null` a null at each.

## Types under another name

`NewType`, `Final` and a type alias give a type another name, or a note for the type checker. Pull requests #271 and #273 made the load see through them, and `test_newtype_uuid_bytes`, `test_final_int` and `test_pep695_alias` hold the three.

**§ <a id="wk8bykfnm">wk8bykfnm</a> A type behind `NewType`, `Final[...]` or an alias without parameters, written `type X = T`, loads by the rules of the type it stands for.**

- (a) The same holds for a member of a union and for a field that is absent from the config.

- (b) The type inside `Annotated[...]` loads by its own rules, behind another name, in a list and in an `InitVar` too.

Renaming a type is a change for readers, so it must not change what loads. With `type Flag = bool`, the union `Flag | str` keeps the text `"true"` as `bool | str` does, and an absent field declared with `type Port = int | None` is `None`.

Python drops the note of `Annotated[int, "a port"]` from a field, and keeps it behind another name and inside `InitVar[...]`, where the type used to be refused (`test_annotated_type_behind_another_name`).
