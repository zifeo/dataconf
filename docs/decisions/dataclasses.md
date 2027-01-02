# Dataclasses

A dataclass is the whole description of a configuration: its field names say which keys are read, its annotations say which types are accepted, and its defaults say what may be left out. This note says how a config object fills such a class, and what happens to a field the config leaves out and to a key the class does not know.

The problem is trust. A program reads its settings once and then relies on them everywhere, so a field filled with the wrong thing, or a setting dropped in silence, surfaces far from its cause. Each rule below either fills a field as the class declares it or fails the load.

How a single value is checked against its type is in [values.md](values.md), the choice among several types in [alternatives.md](alternatives.md), and the content of the failures in [errors.md](errors.md).

## Nested objects

**§ <a id="g7fzegeny">g7fzegeny</a> The load reads a value declared as a dataclass from an object of the config, at any depth.**

- (a) If the value is neither an object nor an instance of the dataclass, null included, then it is refused.

- (b) If the dataclass is abstract, then the load refuses the object or the absent section, and a union or an interface goes on to its other candidates.

The README example shows both shapes, `nested` for one object and `nested_list` for a list of them, and `test_nested` checks the first. Null is refused like any other mismatch: the review of pull request #152 chose a failure over a null where the type does not allow one, since a null there "seems to break the safety this library wants to bring". A value that already is an instance of the class needs no reading and is kept. The declaration names the class itself: with type parameters, as in `Box[int]`, it is a type that dataconf does not support.

Python refuses to build a class that leaves an abstract method open, whatever the object holds. Its `TypeError` is no error that the class raised about its values, and letting it out ended a union whose next member fits (`test_abstract_dataclass_is_never_built`, `test_absent_section_of_an_abstract_dataclass`).

A refused value fails the load, which still reads the other values to give all the mistakes at once, as [errors.md](errors.md) says. Where the type offers other candidates, the next one is tried, as [alternatives.md](alternatives.md) says.

## Names

**§ <a id="hxnwcjcys">hxnwcjcys</a> A field reads the key of its own name, or its name with every underscore written as a dash.**

Configuration files often write their keys with dashes, and a Python field cannot. Issue #20 describes the habit, where HOCON keys written `french-hens` fill fields named with underscores. The README example reads `dash-to-underscore` into `dash_to_underscore`, and `test_dash_to_underscore_20` holds it. The environment and the command line have their own spelling, described in [environment-and-arguments.md](environment-and-arguments.md), and [layering.md](layering.md) says what happens when both spellings are given.

## What the constructor takes

**§ <a id="hje7mp07j">hje7mp07j</a> The load fills the fields a dataclass takes in its constructor, and a field declared `init=False` keeps the value its class gives it.**

- (a) An `InitVar` that the config gives, or that has no default, follows the rules of a field for its name, its type and its absence, and its value goes to the constructor.

- (b) When the config leaves out an `InitVar` that has a default, the constructor uses that default as the class wrote it.

The load ends by calling the constructor, so the constructor is the list of what a config can set. A field declared `init=False` is computed by the class, and passing it would make the constructor fail. Pull request #271 took both decisions, `init=False` skipped and `InitVar` parsed, and `test_init_false` and `test_initvar_default` hold them. An `InitVar` often has the default `None` beside a type that excludes it, to tell `__post_init__` that nothing was given. The same pull request leaves such a default to the constructor. No value is read then, so the annotation may name a type imported for type checkers only, as `db: InitVar["Session"] = None` does (`test_absent_initvar_with_an_unknown_annotation`). Dumping leaves the same fields out, so that a dump loads again, as `test_init_false_not_dumped` checks.

## Absent fields

**§ <a id="dmv805kg4">dmv805kg4</a> A field whose key is absent from the config gets the value its declaration allows, or its dataclass refuses the object.**

| row | declaration of the absent field | outcome |
| --- | --- | --- |
| (a) | a default or a default factory | the default, or a new value of the factory, checked against the declared type |
| (b) | no default, and an optional type | `None` |
| (c) | no default, and a dataclass whose constructor asks only for arguments with a default, optional arguments, or dataclasses that this row also builds | that dataclass, built by its constructor from its own defaults, with `None` for an optional argument and a dataclass built the same way for another |
| (d) | no default, and a dataclass whose constructor asks for an argument that has no default and whose type is neither optional nor a dataclass | a refusal that names, at the depth of that dataclass, the field and the dataclass it cannot create |
| (e) | no default, and a type that is neither optional nor a dataclass | a refusal that names the field |

- (f) While a key holds null, its field is present: the load checks null against the declared type, whatever the default.

- (g) If building an absent dataclass requires another instance of a dataclass that waits for it, then the load refuses the absence and says that the class requires itself.

A default comes first, even on an optional field: `test_implicit_optional_keeps_default` expects the declared `"hello"`, not `None`. The default of a field passes the same check as a value of the config, for the reason of pull request #152 above: a class that declares `int` must not hand its reader a null. It also lets a default be written as a config writes it, such as `"P1D"` for a duration.

An optional type is written `T | None` or `Optional[T]`. Such a field left out is `None` since issue #5, which brought the habit of optional parameters from configuration in other languages. `test_optional_with_default` and `test_env_var_cast_35` hold it.

The third row comes from issue #222 and pull request #224. A section whose every setting has a default or is optional may itself be left out, and nobody has to write an empty section to get the defaults. Since pull request #224 the class builds itself there, so a default that does not fit its own type, such as `i: int = None`, stays as the class wrote it, and a plain default that can change is shared, as between any two instances of that class. Written in the config, an empty section `b {}` is an object like any other, and its defaults are checked.

The rule holds at any depth. With `App(db: Db)`, `Db(pool: Pool)` and `Pool(size: int = 1)`, an empty config misses nothing, since `db {}` loads, and a limit of one level would ask for that empty section without a reason. The price is that a large config left out by mistake loads on its defaults. A class that requires itself has no first instance, and the message says so in place of a `RecursionError` (`test_absent_sections_at_any_depth`, `test_class_that_requires_itself`). `test_default_implicit` holds the rows for the created and the refused dataclass, with the exact message of the refusal. `test_missing_field` holds the last row.

A nested object that the config holds only in part is not absent. It is read with its own class, so these rows apply to each field it leaves out, as `test_deeply_nested_with_defaults` shows.

A null is something the author wrote. The review of pull request #152 asked what `{"a": null}` gives for a tuple, and chose to check the null rather than read it as a gap. With a default the difference shows: for a field declared `str | None = "x"`, leaving the key out gives `"x"`, and a null switches the setting off. [dumping.md](dumping.md) writes a null for that reason.

**§ <a id="x1frjcha0">x1frjcha0</a> When the default of a field is or holds an instance of a dataclass, the load reads the fields of that instance as their declared types and builds a new instance of the same class from them.**

- (a) Where the constructor of the class takes other arguments than its fields, the new instance is a copy of the default, on which the load sets the fields it read.

- (b) Where the declared type takes no instance of that class, such as `dict` or `Any`, the load reads the instance as an object of the config that holds every field, those declared `init=False` included.

- (c) The load copies each value that it takes from the instance, so that a change to a result stays out of the next load.

- (d) If Python cannot copy a value of the instance, such as a module or a generator, then the load takes the value itself.

Issues #97 and #219 reported that a default factory that returned a dataclass failed the load, first at one level, then at two, with a message that expected a class and got the same class. Pull requests #98 and #220 answered by turning the instance into config data and reading it again. `test_nested_with_defaults`, `test_deeply_nested_with_defaults` and `test_default_factory_dataclass_list` hold the cases since.

Programs rely on what that reading gives. A field of the instance written `"P1D"` becomes a duration, also inside a list or a mapping. The instance fills a field declared `Any` or `dict[str, int]` as a mapping. The class builds the object again, so an attribute that cannot be copied, such as a lock made in `__post_init__`, is made anew.

The check matters as much. A default `Db(port="8080")` breaks the promise of its own class, and the program would meet the text far from its cause. It is refused at `.db.port`, as the same value in a config is (`test_default_instance_with_a_wrong_value`).

The fields of an instance say less than the instance. They leave out its class, which the program chose when it wrote `Sub()` as the default of a field declared `Base`, with the methods of `Sub`. The reading therefore keeps the class of each instance it meets, also inside another instance, a list or a mapping, and behind a union or an interface (`test_default_instance_keeps_its_class`). They also leave out what an `InitVar` was, and the constructor does not take an `init=False` field: calling it again would lose the first and compute the second anew. A class may also write an `__init__` of its own, with other arguments than its fields. Each of these classes gets a copy, whose fields are checked and converted like the others (`test_default_instance_that_its_constructor_cannot_rebuild`, `test_default_instance_of_a_class_with_its_own_constructor`).

A mapping has no constructor to compute a field, so an instance read as data gives all of them (`test_default_instance_read_as_data_keeps_computed_fields`).

Two other designs lost. Always copying the instance fails on the lock above, and skips what `__post_init__` derives from a converted field. Reading the fields and falling back on an unchecked copy where that fails kept a wrong value in silence, and the class only where a subclass happened to add a field.

One limit follows from the copies: an instance copied as a whole fails the load where one of its attributes cannot be copied. A key of a dictionary inside the instance keeps its dots, since the program wrote a key and no path.

Python shares a plain default between all the instances of a class, and allows a frozen instance or a tuple there, which may hold a list. Without the copies, a change to one result would show in the next load (`test_default_instance_is_not_shared`).

## Unexpected keys

**§ <a id="hy1a8pc0m">hy1a8pc0m</a> A dataclass refuses an object that holds a key matching nothing its constructor takes, the `_type` selector aside, and the refusal names the key.**

- (a) Where the caller sets `ignore_unexpected`, the load drops these keys at every depth and fills the rest.

- (b) The load checks the keys of an object, those that are missing and those that nothing takes, before it reads the values of the object.

- (c) The refusal names several unexpected keys in the order in which the config gives them.

- (d) Of the values of an object, the load reads those that are neither an object nor a list first.

An unknown key tells two classes apart: in `test_name_conflict_19`, which comes from issue #19, two subclasses share `file_path`, and only the refusal of `engine` or `sep` says which one the config describes. The refusal also keeps a misspelled key from being dropped in silence. `test_ignore_unexpected` and `test_misformat` hold the refusal.

The keys cost little to check, and a value may hold a whole tree. In a tree of menus or filters, each object is tried against several classes. Read before the keys, the objects below it are read once per class at each level, so two classes and a depth of fourteen took ten seconds, and one typo gave a message of fourteen million characters. With the keys first, then the plain values, each object is read once where its keys or a plain value, such as `kind: Literal["and"]`, leave one class. Where two classes differ only by an object or a list, the objects below are still read once for each, and `_type` avoids it. An object with two mistakes reports the key before the value, and the plain value before the nested one (`test_tree_is_read_once`, `test_keys_are_checked_before_values`).

Some sources carry keys meant for others. The program of issue #213 reads a whole environment after its file and sets `ignore_unexpected` to keep only its own settings. Commit 7c2c637 added the option "to ignore unwanted keys", and `test_ignore_unexpected` holds it too. How the option travels along a chain of sources is in [layering.md](layering.md), and what `_type` selects is in [alternatives.md](alternatives.md).

## Annotations

**§ <a id="knmj28401">knmj28401</a> An annotation written as text, postponed or quoted as a whole, loads as the type it names in the module of its class.**

- (a) If the type of a value cannot be found from its annotation, then it is refused, and the refusal names the field and the annotation.

With `from __future__ import annotations`, Python keeps every annotation as text, and issues #43 and #179 report that a single such line made every class of a module unloadable. Pull request #269 resolves the text, and `TestPostponedAnnotations` covers simple, nested, optional and forward references.

Some names stay out of reach, such as a class defined inside a function or imported for type checkers only. Pull request #269 chose to keep loading what can still be resolved around them. A value whose own type is unknown cannot be checked, so it fails, and the failure points at that field rather than at a neighbour whose type is fine. The same goes for a text that names no type at all, for an expression that fails, such as `TYPES["port"]` without that key, for an alias `type Bad = Missing` whose value does not exist, and for a name quoted inside `InitVar["Name"]`, which Python leaves as it is: the quotes belong around the whole annotation.

## The config tree

**§ <a id="kv8z0tn7w">kv8z0tn7w</a> The load leaves the config tree it reads as it was given.**

A program may hand an already parsed tree to `dataconf.parse`, keep it, and load another class from it. An interface also reads one object several times, once per candidate subclass, and each must see the same keys. Reading `_type` used to remove it from the tree. Pull request #273 ended that, and `test_type_does_not_mutate_config` holds it.
