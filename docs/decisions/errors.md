# Errors

A config is written by hand, often by somebody who does not know the code that reads it, and it fails at the start of a program or in the middle of a deployment. The person who reads the failure has the message and little else. In issue #213 a program read a file and a whole environment together, and failed with `IndexError: list index out of range` from inside a third-party parser. Nothing in it said which variable was wrong, and the report is titled "Strange errors".

A failure of dataconf therefore answers two questions. Its exception says what kind of mistake was made, for the program that catches it. Its message says where, for the person who corrects it. The exceptions are in `dataconf.exceptions`.

This note holds what failures have in common. What is refused, and when, belongs to the note of each topic: [dataclasses](dataclasses.md), [values](values.md), [alternatives](alternatives.md), [environment and arguments](environment-and-arguments.md) and [dumping](dumping.md). A file or a URL that cannot be read at all keeps the exception of Python, as [sources](sources.md) says.

## The kind of a failure

A missing setting, a misspelled one and a class that forgets a type are corrected in different places, by different people. `dataconf/exceptions.py` gives each its own exception and a line that describes it, such as "Missing type exception (e.g. List instead of List[int]".

**§ <a id="n5qb359q3">n5qb359q3</a> When the content of a config cannot fill the declared class, the exception that the load raises tells the kind of the mistake.**

| row | mistake | exception |
| --- | --- | --- |
| (a) | a value or a mapping key that does not have its declared type, whose `_type` names another class, or whose declared type dataconf can neither read nor check, cannot resolve, or cannot build since it is abstract | `TypeConfigException` |
| (b) | a value that no type of its union, or no subclass of its interface, accepts, whatever the reason of each | `TypeConfigException` |
| (c) | a field that must have a value and has none, a null for a list, a tuple or a mapping, or a wrong number of items for a tuple | `MalformedConfigException` |
| (d) | a key that the class does not know | `UnexpectedKeysException` |
| (e) | an object, or a part of it, that several subclasses accept at the same level of its interface | `AmbiguousSubclassException` |
| (f) | a list, a tuple or a mapping to fill, whose annotation leaves out the types of its items, or gives several types before an ellipsis | `MissingTypeException` |
| (g) | a text that does not spell the declared date, time, duration, UUID or bytes, or a duration that the declared kind of duration cannot hold | `ParseException` |
| (h) | a field that one source spells both with dashes and with underscores, or two keys of a mapping that are equal once read | `ParseException` |

The tests hold the kinds one by one: `test_union` and `test_traits_failure` the first two rows, `test_missing_field`, `test_list` and `test_fixed_length_mismatch` the third, then `test_ignore_unexpected`, `test_traits_ambiguous`, `test_missing_type` and `test_bad_datetime`. The null of the third row comes from pull request #152, whose review asked for a failure. A null for any other type is a value of the wrong type, and falls in the first row. The last row is the kind that two keys with one text form already have, since the source gives one thing twice (`test_one_source_with_both_spellings`, `test_mapping_key_that_does_not_fit`).

The second row speaks of the value as a whole. Trying a type and being refused is a normal step of the choice, so the kind of an inner refusal is no longer the kind of the failure. Three failures are different, and fail the load even while other types remain to try, as [alternatives](alternatives.md) says: an incomplete annotation, a mistake of the class that no config can correct, an ambiguous object, which only `_type` settles, and an error that the class raises itself, which keeps its own exception.

The grammar of the environment has two exceptions of its own for lists, described in [environment and arguments](environment-and-arguments.md).

## The place of a failure

The README shows what a message looks like, in its section "CLI usage": `expected type <class 'datetime.timedelta'> at .duration, got <class 'int'>`. The place matters most where the config is deep or comes from several sources, since the same key name may appear in many objects.

**§ <a id="ky5cfc0qb">ky5cfc0qb</a> When dataconf refuses the content of a config, the message names the place to correct.**

| row | cause | what the message names |
| --- | --- | --- |
| (a) | a value, a key or an annotation that the load refuses | the path of the value it was filling, and what is wrong there |
| (b) | a text that breaks the rules of its format | the position in the text, where the reader of that format reports one |
| (c) | an environment variable or an argument whose name breaks the grammar, or whose nested config is refused | that variable or that argument |

- (d) A path joins the names of fields and keys with dots, from the top of the config, and the top itself is written `root`.

- (e) The path of an item of a list or a tuple ends with its position, counted from 0.

`test_union` and `test_traits_failure` hold such paths, `.b` and `.input_source`. `test_default_implicit` holds `root`, which commit f6a8a46, "better error management", put in place of an empty path. An item of a list adds its position to the path of the list, as in `.nested_list[1].b`: a refusal lists many mistakes, and without the position two items with the same mistake would give the same line. The positions are those of Python, and of the variables that fill a list, such as `PREFIX_LS_0`. A path uses the name of the field even where the config spells the key with dashes. Where a union or an interface refuses a value, its message gives the reasons of its alternatives, as [alternatives](alternatives.md) says, so the path of the inner mistake is there too.

The third row cannot use a path. A name that breaks the grammar has no place in the config yet, and the load reads many variables that the author of the config did not write. The message about a nested config already opens with the variable, `env var P_A_ ends with ...`, and the message about a stray argument quotes it.

A key has no path of its own where it is the key that is wrong. The message then names the path of its object: `empty key at .ports`, or `expected type <class 'int'> at key 'x' of .ports` for a key that does not fit its declared type (`test_empty_key`, `test_mapping_key_that_does_not_fit`, `test_bytes_key_that_is_not_utf8`).

An object of the config is a `dict` in these messages, whatever dataconf holds it in: the name of an internal class sends the reader to the wrong place (`test_message_names_no_internal_class`).

## Several mistakes

A config written by hand often holds more than one mistake. A misspelled key is already two: the key that the class does not know, and the field that is left without a value. Giving one mistake per attempt makes the person start the program once per mistake, and a deployment makes each attempt long.

**§ <a id="hbq9eyf6r">hbq9eyf6r</a> When the values of a config hold several mistakes, the refusal of the load lists them all.**

- (a) The refusal has the exception of the first mistake that the load meets.

- (b) Where a type offers several candidates for a value, the load leaves a candidate at its first mistake.

- (c) If a class raises an exception of its own after another value failed the load, then the refusal gives the mistakes of the config in place of the exception.

- (d) When a load meets its 100th mistake, it stops reading the config, and the refusal says that more may follow.

- (e) Where the load refuses a value as a whole, such as a tuple of the wrong length or an object that spells a field twice, the refusal gives that mistake alone for the value.

- (f) The load leaves the default of an absent field at its first mistake.

A program that catches `UnexpectedKeysException` or `MalformedConfigException` keeps working, since the first mistake is the one that alone ended the load before (`test_first_mistake_gives_the_kind`). An `ExceptionGroup` of Python lost: none of these handlers would catch it. A refusal with one mistake is that mistake, with no list around it. The order is the one of [dataclasses](dataclasses.md): the keys of an object, its plain values, then the objects and lists below. `test_several_mistakes_are_given_at_once` holds the whole message.

A candidate that does not fit is often the wrong one, and the mistakes past its first say little. Looking for them would also read a tree once per candidate at each of its levels, the cost that [dataclasses](dataclasses.md) avoids. An optional section has one candidate, and so has an interface where `_type` names one subclass, so these give all their mistakes (`test_several_mistakes_of_one_candidate`).

An exception of the class may follow from nothing the config says wrong, and the program can only see one exception. The config is corrected first, and the next load meets the error of the class. A `SystemExit` of the class counts as such an exception, and an interruption from the keyboard ends the load at once (`test_mistakes_met_before_an_error_of_the_class`).

A list of the wrong type has one mistake for each item, and a long one would fill the log and the memory of the program. Nobody corrects a hundred mistakes before the next attempt. The count is the one of the whole load, since the optional sections of a config may hold one another, and a value with several candidates counts for one mistake (`test_load_stops_after_many_mistakes`).

A tuple of the wrong length does not say which item is missing, and an object that spells a field twice does not say which value is meant, so what lies inside has no type to be read as.

A default belongs to the program, and the person who corrects the config cannot change it. A class that holds itself through its defaults has no end either: each one read in full would bring the next (`test_default_is_left_at_its_first_mistake`).

The laws above and below speak of one source at a time: text that breaks its format, a file that is absent and a variable whose name breaks the grammar end the load before any value is read.

## Text that cannot be read

Each format has a reader from another project, and the choice of that reader is not part of what dataconf promises. TOML started with two of them: pull request #270 read it with `tomllib`, and with `tomli` on Python 3.10. A program that had to catch the exceptions of the reader would depend on that choice, and would need to know which reader ran. Pull request #273 lists the decision, "yaml/toml/hocon errors wrapped".

**§ <a id="yk3gh9k5v">yk3gh9k5v</a> When text breaks the rules of its format, the load raises an exception of dataconf in place of the one of the library that reads the format.**

- (a) If HOCON, YAML or TOML text is malformed, then the load raises a `ParseException`.

- (b) If HOCON text is well formed and a reference or a combination of values in it cannot be resolved, then the load raises a `ParseException`.

- (c) If the bytes of the file or the URL that the caller names are not UTF-8 text, then the load raises a `ParseException`.

`test_yaml_and_toml_errors_are_parse_exception` holds the first clause. It includes a YAML value that looks like a date and is none, such as `2020-13-45`: YAML itself reads such a value as a date, so the text is at fault whatever the class declares. The second clause covers a `${NAME}` that nothing defines, a list joined with an object, and a duration of more milliseconds than Python counts. `test_env_missing_substitution_is_parse_exception` holds the same failure for a config nested in a variable. The third clause follows from [sources](sources.md), where every file and URL is UTF-8: bytes in another encoding are text of no format. A file that HOCON text includes is read by pyhocon, and its failure falls under the law itself.

HOCON text whose grammar is broken, such as `a = {`, once raised a `MalformedConfigException`, the "Missing values exception" of `dataconf/exceptions.py`, where the same text nested in a variable and the two other formats raised a `ParseException`. A program that catches the latter for a broken file would have missed the main format. An exception that is both lost: it would exist for compatibility alone. `test_broken_hocon` holds every source.
