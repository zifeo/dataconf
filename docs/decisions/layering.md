# Layering

A program rarely has one source of configuration. It ships defaults in a file, reads a remote config, lets the environment override a value in production and an argument override it once more on a developer's machine. If each program writes that combination by hand, each one answers differently when two sources disagree.

`dataconf.multi` is the shared answer. It starts a chain: each step (`string`, `file`, `url`, `dict`, `env`, `cli`) adds a source, and `on` turns the whole chain into an instance of one class. The one-shot functions, such as `dataconf.file`, are chains of one step.

```python
dataconf.multi.file("defaults.hocon").env("APP").cli(sys.argv).on(Config)
```

What a source holds is the matter of [sources](sources.md) and of [environment and arguments](environment-and-arguments.md). This note says how sources combine.

## The later source wins

The README shows the chain under "Aggregation", and its `Example` completes a remote file with the environment. `test_complex` in `TestMulti` states the combination: `a { b = 1, c = 2 }` followed by `a { c = 3, d = 4 }` gives `b = 1`, `c = 3` and `d = 4`. The order of the steps is then the order of authority, and a reader of the program sees it at the call.

The rule for one key is the one HOCON gives for a key written twice in one document, under "Duplicate keys and object merging" in its specification: two objects are merged, and in every other case the later value is used. A list is replaced and not extended, so a later source can shorten or empty it. An explicit null is a value like another, and overrides.

**§ <a id="cd16kcq1b">cd16kcq1b</a> A chain reads each source alone, then merges them in the order of its steps, and a later source wins over an earlier one on the same key.**

- (a) When two sources hold the same key, the chain merges the two values key by key, at every depth, if both are objects, and otherwise keeps the later value whole, be it a scalar, a list or a null.

- (b) Where one source spells a dataclass field with dashes and another with underscores, the chain treats both spellings as the same key of that field.

- (c) If a chain has no source, then it reads as an empty config.

- (d) If one source holds both spellings of a field of a dataclass, then the load fails with a `ParseException` that names both, even where unexpected keys are ignored.

- (e) A source with no key leaves the result of the other sources as it is.

- (f) If one source has a list at its root and another has keys there, then the load fails with a `ParseException` that says so.

- (g) Between two sources with a list at their root, the chain keeps the later list whole.

A list written in properties text, `foo.0 = a`, is an object with the keys `0`, `1` and so on until the class asks for a list. Two such texts merge index by index.

Read alone, a source cannot refer to a key of another one: `b = ${a}` fails where only an earlier step defines `a`.

The two spellings come from issue #20: HOCON files follow the Scala habit of dashes, Python fields cannot, and `test_dash_to_underscore_20` lets one fill the other. The environment grammar yields underscores only, so without the second clause a file that says `max-size` could never be overridden by `APP_MAX_SIZE`, in the very chain of a file and the environment that the README shows. The clause stops at the fields of a class. The keys of a mapping are data, where `a-b` and `a_b` are two entries.

Which keys are fields is known only when a class is filled, and a field of a union may be one or the other. A merged object therefore keeps the object of each source in order, and a dataclass merges them again under the names of its fields. Two designs lost. The order of the keys in the merged object does not tell which spelling came last, once three sources alternate. A walk over the types of the class before the merge would repeat the choice among alternatives that the load makes.

Nothing ranks two spellings that stand in one source, so picking one would drop the other without a word. `test_later_spelling_wins` and `test_one_source_with_both_spellings` hold both sides.

A class wants either keys or a list at its root, so a chain that mixes the two holds a mistake, which issue #57 met as a raw `TypeError` of the merge. Two lists follow the rule of every other depth. An environment without a matching variable, an empty file or an allowed missing file says nothing, and says it in any position (`test_list_root_beside_keys`, `test_list_root_beside_a_list_or_nothing`).

The empty chain is the limit case of a program that adds its sources under conditions. Pull request #271 made it load, and `test_empty_multi` expects the defaults of the class.

## Options hold for the whole chain

Two options change how a class is filled: `strict`, which [values](values.md) explains, and `ignore_unexpected`, which [dataclasses](dataclasses.md) explains. The sources are one config by the time the class is filled, and a merged value no longer says where it came from. Pull request #36, which introduced `strict`, looked for a finer design and kept this one: "I see no good alternative without important refactoring".

An option given early used to be forgotten by the next step. Pull request #271 listed this among its fixes, "`ignore_unexpected` persists across `Multi` hops", and `test_ignore_unexpected_persists` holds it. `test_bool_not_cast_to_int_when_non_strict` relies on the same reach for `strict`: a dict followed by an environment step is read as not strict.

**§ <a id="v0hqntrnc">v0hqntrnc</a> The last step that sets `strict` or `ignore_unexpected` decides that option for the whole chain, the sources of earlier steps included.**

- (a) If a step is given `strict=True` and a later `env` or `cli` step is not given `strict`, then that later step fails with a `TypeError` that asks for it.

An `env` or `cli` step counts as one that sets `strict`, even when the caller does not name it: see [environment and arguments](environment-and-arguments.md). Strict mode is on by default, so a program that writes `strict=True` means it, and a default of a later step would undo its words in silence. Keeping the mode on would be as silent the other way, since the numbers of the environment would then be refused. `strict=True` or `strict=False` on the later step settles it, and `test_strict_written_before_env_or_cli` holds the cases. The exception is the one of an option the step does not support, since the mistake is in the call.

## A misspelled option is an error

A step takes its options by name. An ignored name is worse than a refused one: with `strct=False` the program believes it relaxed the load, and with `allow_missing=True` on a URL it believes a missing source is accepted. Before pull request #271, an unknown name reached `parse` and failed there with Python's own `TypeError`. `Multi._next`, introduced by that change, dropped the leftover names without a word, which none of its stated fixes asked for.

**§ <a id="x5499e2rc">x5499e2rc</a> When a step receives an option it does not support, the step fails and names that option.**

The name is checked before the source is read. Otherwise a missing file or a server that answers 404 hides the option that was meant to accept it (`test_unknown_option_comes_before_the_source`).

## A chain can be reused

`multi` is one object shared by the whole process, and every one-shot function starts from it. A program may also keep a base chain and extend it once per tenant, per test or per command. Both are safe only if extending or reading a chain leaves no trace on it.

The project met both halves of the problem. `Multi.env` once relaxed a flag shared by the module, so a call to `dataconf.env` made every later load less strict: pull request #254 removed that, and `test_env_does_not_disable_strict_globally` guards it. `on` once merged later sources into the first one: pull request #271 set that "`on()` does not mutate prior hops", and `test_multi_does_not_mutate` extends a base, then reads the base again.

**§ <a id="yd1z0yvs1">yd1z0yvs1</a> Each step returns a new chain and leaves the chain it extends unchanged, its options included.**

- (a) `on` builds each result from a copy of the chain's sources, so neither building a result nor changing it alters what the chain holds.

- (b) If Python cannot copy an object that a Python dict gives, such as a module or a generator, then every result of the chain holds that same object.

The copy used to fail the load with the `TypeError` of Python. Sharing every object that no config format could write lost: a change to a plain object, such as an `argparse.Namespace`, would show in the next result. A dataclass instance that holds a lock cannot be copied either, and is shared as a whole. [Unread classes](values/unread-classes.md) says which field takes such an object.

What a result takes from the defaults of its class is the matter of [dataclasses](dataclasses.md).
