# Dumping

A program that loads its settings sometimes writes them too: to save a config it built, to hand it to another tool, or to move a file from one format to another. The README offers that last use from the shell, "converting between supported file formats".

The problem is that the text looks right even when it is not. A dropped key, a number that became text or a null that vanished shows only at the next load, perhaps in another program. So the measure of a dump is the load that follows, and what a format cannot hold is refused while the instance is still there.

How a text becomes a config tree is in [sources.md](sources.md), what each type accepts in [values.md](values.md), and the same service from a shell in [command.md](command.md).

## The formats

**§ <a id="fej8fb9g8">fej8fb9g8</a> `dump` and `dumps` write an instance as HOCON, JSON, YAML, TOML or properties, and the caller names the format in `out`, in any letter case.**

- (a) If `out` names anything else, then the call fails with a `ParseException` that lists the accepted names.

- (b) `out` also takes the constant of a loader, `dataconf.HOCON`, `dataconf.YAML` or `dataconf.TOML`.

The README gives one example per format, and pull request #270 added TOML to the four others. Before pull request #271, an unknown format printed the internal `ConfigTree`, which is no config format at all. `test_unknown_dump_format` holds the refusal. Since the same pull request, `dumps` reads the name in any letter case, as a load reads the name of a loader in [sources.md](sources.md). A program that loads with `loader=dataconf.YAML` dumps with the same word (`test_dump_format_by_constant`). JSON and properties have no constant, since their loader is the one of HOCON.

## What comes back

Issue #54 states the expectation as a test: dump an instance, load the file with the same class, and compare the two. `test_dump_fail_54` is that test. `test_dump_roundtrip`, `test_dump_tuple_json_yaml` and `test_bytes_dump_roundtrip` repeat it for other formats and richer types.

**§ <a id="zhqjzbth0">zhqjzbth0</a> An instance that a load can return from text loads back with the same values after a dump to any format that holds them, where its class keeps its constructor arguments unchanged, and each field, item and mapping key declares one concrete type or a choice between classes, optional or not, and holds that very type.**

- (a) If HOCON syntax would not read back the same keys and values, then the HOCON output is JSON text.

- (b) `dump` writes the file in UTF-8 with plain line feeds, whatever the locale or the system of the machine.

- (c) The promise covers fields whose type a load reads from text, and choices between classes that declare no field named `_type`.

The conditions name what the text cannot carry. A choice between classes is an interface, or a union whose members are dataclasses, and the law below writes which one it is. Any other union, or `Any`, leaves the choice of the type to the load, which makes it again by the rules of [alternatives.md](alternatives.md): the text `P1D` written for a duration is text again under `str | timedelta`. A class that turns its arguments into something else, in `__post_init__` or through an `InitVar`, no longer holds what the config said. A field declared `Base` with a default `Sub()` holds another type than its own: its dump loads as a `Base`, or is refused for the fields that `Sub` adds. A `Decimal` is written as a number, which its field does not read. Where a class declares a field named `_type`, the key holds the data of that field, and the text has no place left for the name of the class. No load returns an empty key. Every other key comes back, with its dots and its signs, as the type its mapping declares (`test_keys_load_back`, `test_key_with_a_sign_loads_back`).

HOCON reads most text back, and some it does not. An unquoted key `a.b` becomes two levels, which is why `test_dotted_dict_keys_dump` asks only that the key stays whole in the output. The same reader drops an empty string from a list, keeps the escape of a control character as plain characters, and reads `inf` as text. JSON writes all of these without loss, and the HOCON loader reads JSON text too. Always writing JSON would be simpler, and it lost: the caller who asks for HOCON wants the lighter syntax wherever it is safe.

The readers expect UTF-8: `tomllib` accepts nothing else, and pyhocon opens its files with it. A file written in the encoding of a Latin-1 machine fails at the first accented letter, on that same machine.

## The class of an object

Two classes may have the same fields, and the text of their instances is then the same. Under an interface, such a dump was refused by the next load, which asks for `_type`. Under a union, the second class came back as the first without a word.

**§ <a id="hryhec8mm">hryhec8mm</a> Where the type declared for a field, an item or a mapping value is an interface, or a union with several dataclasses, the dump writes the class of an instance there under the key `_type`.**

- (a) In a union, `_type` holds the shortest name of the class that names no other dataclass of the union.

- (b) Where an interface is among the declared types, `_type` holds the full name of the class, with its module.

- (c) Where the class declares a field named `_type`, the key holds the value of that field.

The key is there for every such instance, and not only where two classes fit today. Python knows only the subclasses that the program has imported, so a file written without the key could become ambiguous when a class is added later, and the text would depend on what the dumping process had loaded. For the same reason an interface gets the full name: a subclass of the same short name may live in a module imported later, whereas the members of a union are all written in its annotation. A field with a single class has nothing to choose, and its text stays clean for other tools and for hand editing. The cost is one more key under an interface, which another tool may refuse. `test_class_of_a_choice_loads_back` and `test_type_is_written_where_there_is_a_choice` hold the law.

The instance given to `dump` or `dumps` has no declared type, and neither has an item of a list given there. The dump knows its class alone, so a config loaded through an interface at its root is written without the key, and two subclasses with the same fields do not come back from it. The name can also promise more than the next load accepts: a class of the script that Python runs, `__main__.Config`, loaded from another program. The load then refuses the name, which is better than another class in its place. Two classes with one name in one module share their `_type`.

## Fields

**§ <a id="csmn0mg07">csmn0mg07</a> The dump writes the fields the constructor takes, each under its own name, and leaves out the fields declared `init=False`.**

- (a) If a field holds `None` and the class gives `None` when that field is absent, then the dump leaves it out.

- (b) If a field holds `None` and the class does not give `None` when that field is absent, then the dump writes a null.

The class computes an `init=False` field itself, and a load refuses its key as unexpected. Pull request #273 left these fields out, and `test_init_false_not_dumped` holds the load that follows. An `InitVar` is an argument of the constructor and no field: the instance does not keep it, so the dump has no value to write.

Pull request #270 omits an optional field that holds `None`, because "TOML has no null", and `test_dump_skips_none` checks that the field comes back as `None`. That works when absence means `None`. For a field declared `str | None = "x"`, absence means `"x"`, and omitting the null would turn a setting switched off into its default without a word. The null is then written, or refused where the format has none.

## Values without a native form

**§ <a id="kphmn82k8">kphmn82k8</a> A value that the formats do not share, such as a date, a path or an enum member, is written in every format in one same form that its type loads from.**

| row | value | what the dump writes |
| --- | --- | --- |
| (a) | `datetime`, `date`, `time`, with an offset of whole minutes or none, outside a set | ISO 8601 text |
| (b) | `timedelta`, `relativedelta` | an ISO 8601 duration of the same length |
| (c) | an enum member | its value where that value loads as the same member, else its name |
| (d) | `bytes`, outside a set | the text they encode in UTF-8 |
| (e) | a `Path` or a `UUID` | its usual text |
| (f) | a mapping key that is not plain text, the next row aside | the text of the rows above for an enum member, a duration and bytes, and its Python text form otherwise, which is also how a load reads such a key |
| (g) | in YAML, a mapping key that is a number, a boolean, a null, a date or a `datetime` | that key in the form YAML has for it, which a load reads as the same text |

Pull request #270 chose ISO 8601 for `relativedelta`, so that it "reloads", and pull request #271 extended the list to dates, paths and enums. `test_dump_tuple_json_yaml`, `test_relativedelta_hocon_dump`, `test_relativedelta_roundtrip` and `test_timedelta_roundtrip` hold it. Pull request #273 settled on UTF-8 for bytes, which [values.md](values.md) reads back the same way.

ISO 8601 writes an offset in hours and minutes. Time zones had seconds too before they were unified, and Python writes them, as `+00:09:21` for Paris in 1800, in a form that no `datetime` field loads.

Only YAML has a set, and a field declared `set` or `Any` takes one as it is, without a check of its items. PyYAML writes its items in YAML's own forms, a day as `2000-01-01` without quotes and bytes as `!!binary`.

A key `1` stays the number `1` in YAML, since other programs read the file too. JSON, TOML, HOCON and properties have only text keys. Python's `str` gives most keys a text that loads back. An enum member would be `E.X`, which names no member, so its key is its value, or its name where the text of the value would load as another member. A duration is ISO 8601 text and bytes are UTF-8 text, as they are for a value.

A duration keeps its length, not its spelling: twenty-five hours and one day plus one hour are the same duration.

A load looks for the name of a member before a value, as [values.md](values.md) says. A member `A` whose value is `"B"`, in an enum that also has a member `B`, would therefore come back as `B`, and a member whose value is a tuple would not come back at all. Its name always does. A member may also be a path or a tuple, as in `class Root(PurePosixPath, Enum)`, and it is written as a member all the same (`test_enum_member_of_another_type`).

## Properties

**§ <a id="rfpwp7tqc">rfpwp7tqc</a> Properties output is written for the HOCON reader: text stands between quotes, list items are numbered from 0, and an empty list or object is written as `[]` or `{}`.**

dataconf reads properties text through HOCON, where a bare `1` is a number. Quotes keep text what it was. An empty collection has no item to number, and leaving its line out would make a required field missing at the next load. Pull request #273 lists "properties quoting/empty lists/nulls" among its fixes, and `test_properties_quotes_and_empty_list` holds the quotes and the empty list. The cost is that a Java program sees the quotes as part of the value.

## Refusals

**§ <a id="vrzeva34k">vrzeva34k</a> If the format cannot hold a key or a value of the instance, then the dump fails with a `ParseException` instead of dropping or changing it.**

- (a) TOML and properties output refuse a null wherever one would be written.

- (b) Properties output refuses a key or a value that the HOCON reader would not read back the same, such as a key with a dot or an infinite number.

- (c) Every format refuses bytes that are not valid UTF-8, outside a set.

- (d) Every format refuses a duration that ISO 8601 text cannot express, such as one month less one day.

- (e) Every format refuses two keys of one mapping that have the same text form.

- (f) Every format refuses a value of a type it has no form for, such as a complex number.

- (g) TOML output refuses a root that is no object.

- (h) `dump` refuses an output that UTF-8 cannot encode, such as half of a surrogate pair in any format but YAML, which escapes it.

- (i) If HOCON output takes the form of JSON text, then it refuses a `Decimal` that a `float` does not hold whole.

- (j) The refusal names the path of the key or the value, and for a text that UTF-8 cannot encode its position in the output.

Pull request #270 states the principle for a list in TOML: the dump "raises if a list contains `None` instead of silently dropping items". Pull request #273 extended it to null mapping values, which "raise instead of dropping", and to properties. `test_dump_list_none_raises`, `test_toml_none_dict_value_raises` and `test_properties_quotes_and_empty_list` hold the nulls, and `test_dotted_dict_keys_dump` the key with a dot. In a list, a dropped null would also move every item after it. HOCON, JSON and YAML have a null and keep it, as `test_yaml_keeps_list_null` shows.

The check of properties output reads the text back in parts, since pyhocon takes a time that grows with the square of the number of lines.

A refused instance may hold hundreds of values, so the refusal says which one is at fault, with the paths of [errors.md](errors.md) (`test_refusal_names_the_place`).

The formats differ in the types they have a form for. YAML has a set of its own. A `Decimal` is a number in HOCON and TOML, text in properties, and nothing that the writers of JSON and YAML accept. HOCON syntax writes all its digits. JSON text, which HOCON output becomes when another value needs it, goes through Python's `float`, so `0.1` is written and a number of twenty-five digits is refused. HOCON and properties output used to hold the Python text of any other value, such as `{1}` or `1j`, which comes back as something else or not at all. JSON, YAML and TOML failed on such a value with an error of their own library.

An infinite number and `NaN` are written in JSON output as Python's `json` writes them, `Infinity` and `NaN`. Standard JSON has no such values, so another tool may refuse the file, while dataconf and Python read it back. TOML and YAML have forms of their own for them.

**§ <a id="hw7x6r9mt">hw7x6r9mt</a> If a dump is refused, then the file it was to write stays as it was.**

With this many refusals, a program that saves its settings meets one sooner or later, and the file on disk is often the only copy of the last good config. The text is therefore complete, and encoded, before the file is opened. Writing beside the file and renaming would also cover a full disk, and it lost: a rename replaces links and permissions, for a case nobody reported. `test_failed_dump_leaves_the_file` holds the law.
