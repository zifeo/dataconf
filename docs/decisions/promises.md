# Promises

A Python program often takes its configuration from several places at once: a file in the repository, a remote default, environment variables in production, arguments on a developer's machine. Without a common target, each place brings its own parser, its own shape and its own errors, and a wrong value is found late, where the program uses it.

dataconf answers with one target, a dataclass the program already writes. A load is a single pass: sources go in, one instance or one failure comes out, and nothing is kept between two loads.

```mermaid
flowchart LR
  sources["Text, files, URLs, dicts, environment, arguments"] --> tree["One config tree"]
  held["A tree the caller already holds"] --> tree
  tree --> fill["Fill the declared class"]
  fill -->|every value fits| instance["An instance"]
  fill -->|a value does not fit| failure["An exception"]
```

This note holds the promises that span the whole product. The other notes detail them, in this reading order:

1. [Sources](sources.md): what can be read, and in which format.
2. [Layering](layering.md): how several sources combine.
3. [Environment and arguments](environment-and-arguments.md): how flat names describe a nested config.
4. [Dataclasses](dataclasses.md): how a class is filled, and what happens to absent and unexpected keys.
5. [Values](values.md): what each declared type accepts.
6. [Alternatives](alternatives.md): how one type is chosen among several.
7. [Errors](errors.md): what the caller learns from a failure.
8. [Dumping](dumping.md): how an instance is written back.
9. [Command](command.md): the same services from a shell.
10. [Releases](releases.md): which Python versions are supported, and how a version is published.

## One class, every source

The README opens on this promise: "Simple dataclasses configuration management for Python with hocon/json/yaml/toml/properties/env-vars/dict/cli support". It is what lets a program move a setting from a file to the environment without touching the code that reads it. `test_simple` in `TestMulti` loads one class from text and from a dict and expects the same instance, and `test_multi_source` completes the same class from the environment, then from arguments.

**§ <a id="rmpjdhqng">rmpjdhqng</a> One dataclass declares a config for every source: text, files and URLs in HOCON, JSON, YAML, TOML or properties, Python dicts, environment variables and command-line arguments.**

- (a) Each source is read into the same kind of config tree, and the class is filled from that tree alone.

- (b) Where the caller gives a `dict` or `list` type with the types of its items in place of a dataclass, the load fills it from the root of the config.

The tree is what keeps the promise affordable. When YAML was added, issue #50 rejected a method per format in favour of a loader whose result joins the path a dict already takes, and pull request #270 put TOML "on the same path as YAML". A new format therefore brings a reader, and no new rule for filling a class.

Some configs have no fixed keys at their root, only names that the user chose. `test_misformat` declares such a root as `dict[str, Clazz]`, one dataclass per name, and `test_root_dict` as `dict[str, str]`.

Which names and types a source can express differs: the environment carries only text, variables and arguments reach only fields written in lower case, and TOML has no null. The note of each source says how it reaches the tree.

## A value that fits, or a failure

A type annotation is worth something only if the program can rely on it after the load. Pull request #152 met the question with a null given for a tuple. Returning `None` was the existing behaviour for lists, and the contributor hesitated to break it. The review settled it the other way: "expecting a tuple and getting a null seems to break the safety this library wants to bring". Pull request #271 applied the same rule to optional fields, where a mismatched value had been turned into `None` without a word. `test_list`, `test_tuple` and `test_optional_does_not_swallow` hold both cases.

**§ <a id="bzb4axdr8">bzb4axdr8</a> When a value or a mapping key read from a source does not fit the type declared for it, the load raises instead of returning it or a substitute.**

A value fits when it has the declared type, or when [values](values.md) or [alternatives](alternatives.md) gives a conversion to it, such as an ISO 8601 text for a date. The default of a field passes the same check, as [dataclasses](dataclasses.md) says. The keys of a mapping follow the same rule as its values, since a program looks them up by their type.

## A config the caller already holds

A framework often owns one config file with a section for each piece of user code. It knows the section by its key, and only the user code knows the class. Discussion #16 describes that pipeline, and pull request #30 exposed `parse` for it: "useful if someone has to pass part of a config, a config tree, on to another library". A config tree is the `ConfigTree` that pyhocon returns. Pull request #46 later stopped offering it as a field type, and left this entry point in place.

**§ <a id="qx24fhf67">qx24fhf67</a> `dataconf.parse` fills a class from a config tree the caller has already parsed, be it a whole config or one section of it.**

## Familiar names

Discussion #16 proposed to deprecate `load` and `loads` in favour of names taken from Scala's pureconfig. The maintainer kept them, since the pair "eases new user used to similar pythonic api", and added `file` and `string` beside them. The README states the kinship with "Python json/yaml packages". The kinship is in the names: a file is given by its path, where `json` takes an open file, and the class or the output format comes as a further argument.

**§ <a id="vec8s27q6">vec8s27q6</a> As in Python's `json` package, `load` and `dump` read and write a file, and `loads` and `dumps` read and return text.**

`test_yaml_file` and `test_dump_roundtrip` use the file pair, and most parsing tests use `loads`.
