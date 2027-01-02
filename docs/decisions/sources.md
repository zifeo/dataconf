# Sources

A config arrives as a Python dict, as text in hand, as a file or behind a URL, and its text is written in one of several formats. Two things can go wrong before any class is filled. The text can be read by the wrong rules and still give values, only wrong ones. Or the source can be absent and pass for an empty one, so that the program starts on its defaults and nobody notices.

This note says how a source becomes a config tree. [Layering](layering.md) says how several trees combine, [environment and arguments](environment-and-arguments.md) covers the sources made of flat names, and [errors](errors.md) covers what a syntax failure says.

## Choosing the format

YAML and HOCON both extend JSON, which makes them look interchangeable. They are not. Issue #50 showed a nested YAML map, `b:` then an indented `c: test`, read by the HOCON parser as the text `"c: test"`. The maintainer weighed dropping YAML, then kept it with a parser of its own. Issue #50 also proposed a `dataconf.yaml()` function, which lost: "the current api focuses more on the medium than the content". So the function names the medium, `string`, `file` or `url`, and the loader names the format. Pull request #270 later put TOML on the same path.

A suffix is a good guess and no more. Issue #90 reported a `loader` argument that `load` ignored, and the answer was "to use the loader parameter to override the automatic detection", which pull request #92 released. `test_url_loader_override` reads YAML behind a `.hocon` URL this way.

**§ <a id="j4t8kh8qb">j4t8kh8qb</a> The loader the caller names decides the format of a text, and the suffix of the file or URL decides when the caller names none.**

- (a) Where no loader is named, the suffixes `.yaml` and `.yml` select YAML and `.toml` selects TOML, in any letter case.

- (b) Where no loader is named, text with another suffix, or with none, is read as HOCON.

- (c) `url` takes the suffix from the path of the URL, before any query string and without a trailing slash.

`test_yaml_suffix_case` loads `simple.YAML`, and `test_url_trailing_slash_yaml` loads `/simple.yaml/`. A server may need a token or a version in the query string, which says nothing about the format. HOCON is the format of plain text because the README states it, "dataconf.HOCON by default", and because JSON and properties text reach their reader through it.

Python programs often hold a path as an object, and `dump` opens one like any other path. Loading the same path back should not need a conversion.

**§ <a id="hz0222ad1">hz0222ad1</a> `file` and `load` take the path of a file as text or as a path object, such as a `pathlib.Path`.**

The suffix, the relative includes of HOCON and the messages follow from the path in the same way in both forms, as `test_path_object` shows.

Pull request #271 accepts a loader by its name as well as by its constant, `loader="yaml"`, which `test_empty_yaml_defaults` uses. A misspelled name that fell back to HOCON would bring the failure of issue #50 back: YAML text read as HOCON gives a wrong value or an error about types, and neither points at the loader.

**§ <a id="yd9mb381c">yd9mb381c</a> A caller names a loader by its constant, or by the name of a format in any letter case: `hocon`, `json`, `yaml`, `yml`, `toml` or `properties`.**

- (a) If the loader is anything else, then the load fails with a `ParseException` that lists the accepted names.

The names are the formats the README lists for `file` and `url`. `json` and `properties` select the HOCON reader, as their suffixes do. The letter case is free for a name as it is for a suffix, and [dumping](dumping.md) reads the name of an output format the same way.

## What the HOCON reader covers

dataconf writes no HOCON parser. Issue #50 describes pyhocon as the library "to which we are delegating the parsing", and the README sends its readers to the pyhocon page for "full HOCON capabilities". The main README example relies on a substitution from the environment, a comment and durations.

**§ <a id="bxztamats">bxztamats</a> dataconf reads HOCON text through pyhocon, whose rules for substitutions, includes and comments apply.**

- (a) Properties text is read as HOCON: a key, then `=` or `:`, then a value, with a dot between levels and `#` before a comment.

An include is one of those rules: pyhocon logs a warning for a file it cannot include and goes on, and `include required(...)` makes it fail. `test_properties_list_indexes` reads `foo.0 = bar` as the first item of a list. Java allows more in a properties file, such as `!` comments, and pull requests #271 and #273 leave those to the third party.

pyhocon changes a setting that pyparsing keeps for the whole process, the characters that count as spaces, and puts it back only when the text is right. Two loads in two threads then read each other's setting and refuse good text, and after one broken config every other library built on pyparsing misreads its own input. A program meets the first when its workers load at their start, and the second when it catches the failure and goes on.

**§ <a id="b0ez9w8ym">b0ez9w8ym</a> Reading HOCON text, in a load or in the check of a dump, leaves the settings of pyparsing as the program had them, even when the text is refused.**

- (a) When several threads read HOCON text, each reading waits for the one before it.

The wait covers what the text includes, so a slow URL there holds the HOCON loads of the other threads. A load started inside another one, by a log handler or a signal handler, goes on at once. Another library that builds a parser of pyparsing in a second thread, or a program that calls pyhocon itself there, can still meet the changed setting, which only pyhocon can avoid. `test_reading_hocon_leaves_pyparsing_as_it_was`, `test_hocon_in_several_threads` and `test_load_inside_a_load` hold the law.

An include can also bring in what nobody expected. A text that comes from a URL names its includes itself: `include "/etc/secret"` reads that file of the machine that loads, and `include "part.conf"` finds nothing, since pyhocon opens the joined address as a local file. The README asks its reader to load HOCON only from a URL they trust.

pyhocon reads a duration, a boolean or a null before the word it is joined to, so `3d-model` and `true story` do not give the text that stands there. The source text is gone when dataconf sees the value, and the README asks for quotes.

JSON is the exception within that path. HOCON is described as a superset of JSON, but the reader does not keep that promise: it leaves the escape `\u00e9` as six characters, and drops an empty string from a list. Python's `json.dump` writes such escapes by default, so an accented name in a generated file would arrive damaged and without an error. Pull request #273 fixed the escapes, and `test_json_unicode_escape` holds them. The same text must mean the same config wherever it comes from, the nested configs of [environment and arguments](environment-and-arguments.md) included.

**§ <a id="bdyazmbqn">bdyazmbqn</a> Where the HOCON format applies, a text that is a JSON object or array is decoded by the rules of JSON, keys included, be it a string, a file, a URL or a config nested in a variable or an argument.**

- (a) If a text that opens with a brace or a bracket is no JSON for Python's `json` module, then it is read as HOCON.

- (b) When a JSON object gives one key twice, the two values merge if both are objects, and otherwise the later one counts.

The README sample `{ name: Test }` depends on that second reading, since HOCON also opens with a brace. Python's module also reads `NaN` and `Infinity`, and writes them, so a dump that holds one loads again. A whole number of more digits than Python reads, 4300 by default, is JSON all the same, and the load refuses it as YAML and TOML text do.

JSON itself leaves a repeated key open. The text is a HOCON text too, and HOCON answers under "Duplicate keys and object merging" in its specification.

YAML and TOML forbid it. The TOML reader refuses such a text, and the YAML reader kept the last value without a word: a file that opens a second `db:` after a bad merge lost its first section, and the program started on the defaults of the class.

**§ <a id="thwrdfth0">thwrdfth0</a> If a YAML mapping gives one key twice, then the load fails with a `ParseException` that names the key and its line.**

- (a) Two keys are the same when YAML reads them as values that Python holds equal, such as `1`, `0x1` and `true`.

- (b) A merge, written `<<`, may bring a key that the mapping gives too, and the value of the mapping counts.

Merging the two mappings, as HOCON does, would give YAML a meaning that no other reader of the same file has. `1` and `true` are two keys for YAML, and one for the Python dict that holds them, so one value would be lost (`test_yaml_key_given_twice`, `test_yaml_merge_keys`).

## A key is one name

Host names, file names and versions are common keys, and they hold dots. A YAML key, a JSON key and a quoted TOML key are one name by the rules of their formats, yet the config tree of pyhocon reads a dot as a path: `example.com: 80` under `ports` became `ports.example.com`, and `a.b: 1` followed by `a: 2` lost the 1 without a word. The same library could write such a key and not read it back, against the round trip that issue #54 asks for.

**§ <a id="yfywyagwv">yfywyagwv</a> A key is one plain name in a Python dict, in YAML, TOML and JSON text, and in a variable or an argument: a dot or another sign belongs to the name.**

- (a) In HOCON and properties text, a dot outside quotes separates two levels, and the quotes around a key are no part of it.

- (b) If a key is empty, then the load fails with a `ParseException` that names the place.

`{"a.b": 1}` is thus one key in a dict as in JSON text, and a nested object is written as one, `{"a": {"b": 1}}`. The argument `--a.b 1` gives the key `a.b`, which a class refuses as unexpected and a mapping keeps. HOCON gives quotes to a key that holds a sign of its syntax, and the quotes are how the text is written, as around a value. `test_dot_in_a_key_is_part_of_the_name` and `test_quotes_of_a_parsed_tree` hold the clauses.

An empty name fills no field, and a path cannot show it, so a config that holds one is taken for a mistake. Three forms of a HOCON key stay with pyhocon. One with an escaped quote, `"a\"b"`, and one between triple quotes are cut at the quote or the dot, and a path that holds quotes, `labels."a.b" = 1`, is refused as broken text. `labels { "a.b" = 1 }` says the same and loads, and JSON text holds every key whole.

## Text and keys

Files and URLs hold bytes, and the values must not depend on where the program runs. Read with the encoding of the machine, a YAML file that holds `é` loads as `Ã©` under a Latin-1 locale, without an error. pyhocon reads its files as UTF-8, `tomllib` accepts nothing else, and `Multi.url` decodes UTF-8 for each format.

**§ <a id="hzfwt46w3">hzfwt46w3</a> dataconf decodes files and URLs as UTF-8 in every format, whatever the locale of the machine.**

- (a) When the content opens with the byte order mark of UTF-8, dataconf reads what follows it.

Some Windows tools write that mark. YAML allows it, and the other readers refused the file at its first character, with a message that showed nothing wrong, since the mark is invisible (`test_byte_order_mark`).

YAML and Python dicts allow keys that are not text, such as `1` or `true`, while HOCON, JSON and TOML have only text keys and a field name is text. Pull request #273 added the conversion, and `test_yaml_non_str_keys` expects `1` as `"1"` and `true` as `"True"`.

**§ <a id="syfs37wmc">syfs37wmc</a> A mapping key that is not text is read as if the source had written its text form, at every depth of mappings, lists and tuples.**

- (a) If a key that is not text has the text form of another key of the same mapping, then the load fails with a `ParseException`.

Without that refusal, `{1: "a", "1": "b"}` would lose a value without a word. The text form is the one Python's `str` gives, such as `1.5`. An enum member, a duration and bytes, which only a Python dict or YAML can hold as keys, have the text that a dump writes for them, since `str` gives one that their type does not load. Which type the key then takes is in [values](values.md).

## Empty is not missing

A file that exists and says nothing is a choice: the defaults are right. Pull request #271 fixed the YAML case, where the parser answers `None`, and `test_empty_yaml_defaults` and `test_default_value` hold YAML and HOCON.

**§ <a id="je1f7z430">je1f7z430</a> In every format, text that is empty or holds only what the format reads as spaces, line breaks and comments loads as a config with no key, so the defaults of the class apply.**

A source that cannot be read says something else. Issue #57 came from a README sample whose remote file did not exist: "the remote file was not found and did not trigger an error message", and the user saw a `TypeError` from the merge instead. Issue #1 had asked the same for a local file. Issue #205 then described the one case where absence is normal, a program that reads "file or environment variables", and pull request #207 made it a choice the caller writes down.

**§ <a id="chmvpwf6r">chmvpwf6r</a> A load fails when the file or URL it is given cannot be read.**

- (a) If a file does not exist and the caller did not allow it, then `file` raises the exception of Python's `open`, a `FileNotFoundError` where its directory exists.

- (b) If a well-formed URL cannot be reached or answers with an error status, then `url` raises `URLError`.

- (c) Where the caller passes `allow_missing` to `file`, a path that names no existing file counts as a config with no key, unless a directory without access hides whether the file exists.

- (d) If a `file:` URL carries a query string, then `url` refuses it with a `ParseException`.

`test_non_existent_file` and `test_404` hold the first three. Some paths name a file that cannot exist: one that goes through a regular file, as `conf.yaml/other.yaml`, a name longer than the system allows, a link that loops, a name with a null character. Python's `open` has another exception for each, and the option covers them all. It covers absence alone: a file that exists and that the program has no right to read, or whose text is malformed, still fails, since somebody meant it to count. `test_file_url_query_rejected` holds the last one. Python versions disagree on such a URL: up to 3.13 `urlopen` opens a file whose name contains the query, and 3.14 drops the query, so one URL could name two files.

A text that is no URL, such as `nope` or an address whose port is no number, never gets as far as a source. Python refuses it with an exception of its own, a `ValueError` for `nope`.

A remote source can also neither answer nor fail. The review of pull request #51 gives two reasons for a timeout: it is "good practice to always use a timeout when loading a remote resource, networks can be very capricious", and pyhocon already had one, so the behaviour stays "consistent between loaders".

**§ <a id="hj6ay6kah">hj6ay6kah</a> `url` gives up on a server that stays silent longer than a timeout, which the caller can set and which is the same for every format.**

- (a) If the server takes the request and then stays silent, then `url` raises `TimeoutError`.

A server that never takes the request, because it accepts no connection or stays silent while HTTPS opens it, is one that cannot be reached, so the law above gives its exception. Both are an `OSError` for Python, which a program can catch in one place. The timeout applies to the URL the caller gives. A URL included from HOCON text follows pyhocon.
