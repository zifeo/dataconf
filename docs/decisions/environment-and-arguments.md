# Environment and arguments

An environment variable and a command-line argument are each a flat name with a text. A config is a tree with typed leaves. Something in the name must therefore say where objects and lists begin, and something in the load must turn text into the declared types.

dataconf answers with one grammar for both. The README section "Parse env vars" shows it side by side with the config it stands for, and the section "Parse CLI arguments" says "Same as env vars parse". Issue #40 asked for arguments as a source, and pull request #48 added them over the environment parser, so a setting keeps its path in both.

The examples below use the prefix `P`:

| variable | config |
|---|---|
| `P_VAR_NAME=b` | `var_name = b` |
| `P_TEST__NAME=c` | `test { name = c }` |
| `P_LS_0=d`, `P_LS_1=e` | `ls = [d, e]` |
| `P_LSLS_0_0=f` | `lsls = [[f]]` |
| `P_LSOB_0__NAME=g` | `lsob = [{ name = g }]` |
| `P_NESTED_="{ name: Test }"` | `nested { name = Test }` |

How the result combines with other sources is in [layering](layering.md), and how it fills a class is in [dataclasses](dataclasses.md).

## Which variables are read

The environment is shared by every program of a process tree. In issue #180 the maintainer gives the purpose of the prefix: "to prevent conflicts, accidental collision and to ensure that variables are clearly scoped to the application". The underscore belongs to that scope: with the prefix `PRE`, `PREFIX_A` belongs to another application. The same issue says that the underscore "will be automatically added", and `test_simple` in `TestEnvVars` reads the same config with `P` and `P_`.

**§ <a id="cxt66n395">cxt66n395</a> Where the caller gives a prefix, `env` reads exactly the variables whose name opens with that prefix and the underscore that closes it.**

- (a) When the prefix does not end with an underscore, `env` adds it, so `P` and `P_` read the same variables.

- (b) If the prefix is empty, then `env` refuses it with a `ParseException` that gives the reason and names the prefix that reads every variable.

The prefix is compared as it is written, capitals included.

Pull request #41 accepted an empty prefix, and the users of issues #180 and #213 took it up in containers whose variables all belong to one program. In an ordinary shell it failed on variables nobody wrote for the program, such as `_`. Issue #180 asks at least for an error that says why a prefix is required, and speaks of an explicit flag for those who do without. The flag is a literal prefix, so the risk is named in the call itself. The risk is that a field called `user`, `path` or `home` is filled by the shell, without the program asking for it.

**§ <a id="br20pb9cj">br20pb9cj</a> With the literal prefix `UNSAFE_UNPREFIXED`, `env` reads every variable of the process under its own name.**

- (a) `env` then leaves out, where a real prefix would refuse it, a variable whose name alone breaks the grammar below, with an empty part or with a word right after the index of a list that `0` opens.

- (b) Of two such variables that differ only in capitals, `env` reads the one written all in capitals.

Shells and systems export names that follow no grammar, such as `_` and `__CF_USER_TEXT_ENCODING`, and a program has no say in them. `http_proxy` and `HTTP_PROXY` are often set together, for tools that read one or the other, and the name in capitals is the usual one for a setting. Where neither name is all in capitals, nothing ranks them and the load refuses both. Everything else stays as strict as under a prefix: a variable `DB_` whose text is no config fails the load and is named, and a variable that fills no field is an unexpected key, which the caller drops with `ignore_unexpected=True`. `test_unprefixed` holds these cases on the variables of a real shell.

## From a name to a key

Shells write variables in capitals, while dataclass fields are written in lower case. The README reads `PREFIX_VAR` as `var`, and `test_nested` in `TestCli` reads `--A-` as `a`.

**§ <a id="vtfkg2srx">vtfkg2srx</a> The name of a variable, after its prefix, and the name of an argument are read in lower case.**

Names that differ in capitals therefore belong to one config: `P_A_1` and `P_a_0` are two items of the list `a`. The keys written inside a nested config, described below, keep their own capitals. A field whose name has a capital, such as `XVar`, is therefore out of reach of a flat name, and only a nested config can fill it.

Field names such as `var_name` already hold an underscore, so one underscore cannot also mean a level. The README gives that role to two underscores. `test_double`, `test_obj` and `test_obj_composed` in `TestEnvVars` hold both readings, and pull request #273 refuses names that leave a key empty (`test_empty_env_and_cli_key`).

**§ <a id="xpr80p7gs">xpr80p7gs</a> Two underscores inside a name enter a nested object, and a single underscore before a word is part of the key.**

- (a) A number that opens a name, or that follows two underscores where no list stands before them, is a key of the object it stands in, as text.

- (b) If the name of an argument, or of a variable after its prefix, is empty, opens with a further underscore, or holds three underscores in a row, then the load fails with a `ParseException`.

The number rule comes from `test_env_int_dict_keys_are_strings`: `P_0=1` is the config `{"0": "1"}`, since no name stands before the number for a list to hang on. It lets a mapping keyed by numbers come from the environment. Underscores at the end of a name announce a nested config, described below, and two of them say the same as one. Another sign, such as a dot, belongs to the key, as [sources](sources.md) says of every key.

## Lists

An index in a name builds a list. Names also hold numbers that are no index, such as the `EFC_5748` of issue #180, which used to crash the load. Commit 5ea7c7a settled the difference with "list must start with 0", and `test_number` and `test_env_compose_without_parent` hold it: `A_80` alone is the key `a_80`.

**§ <a id="g9wsj5dx8">g9wsj5dx8</a> A number after a name is a list index once the index `0` opens the list of that name, and is part of the key otherwise.**

| row | number after a name | reading |
|---|---|---|
| (a) | `0` | the first index of the list under that name |
| (b) | another number, while the name holds a list | an index of that list |
| (c) | another number, while the name holds no list | part of the key, as in `a_80` |
| (d) | a number with a leading zero, or in digits other than `0` to `9` | part of the key, as in `a_01` |

- (e) An item is itself an object when two underscores follow its index, and a list when `0` follows it.

- (f) Indexes are read in the order of numbers, so `10` comes after `9`.

- (g) If an index leaves a gap after the previous items, then the load fails with an `EnvListOrderException`.

- (h) If a list is given a key in place of an index, as in `P_A_0_B`, then the load fails with an `EnvListFormatException`.

`test_ls`, `test_ls_obj` and `test_env_nested_list_no_spare` hold the shapes, and `test_env_leading_zeros_and_unicode_digits` the numbers that stay in the key. Order by text would place `P_LS_10` before `P_LS_2` and report a gap in a complete list, which pull request #271 fixed (`test_env_list_10`).

Once the list is open, two underscores before an index say the same as one: `P_A_0`, `P_A__1` and `P_A_2` are three items of `a` (`test_ls_index_after_two_underscores`).

A gap is refused rather than closed, since closing it would move every later item to an index nobody wrote (`test_ls_order`). A key such as `P_A_0_B` usually misses an underscore: the object form is `P_A_0__B` (`test_ls_wrong_obj`).

## One shape per key

`P_A=1` makes `a` a value, and `P_A__B=2` makes it an object. Keeping either would drop a variable somebody set, without a word. Pull request #271 made "nest-under-scalar" raise, and pull request #273 did so for "scalar+index conflicts" (`test_env_nest_under_scalar`, `test_env_scalar_then_index`).

**§ <a id="b70k7h571">b70k7h571</a> If names of one source give the same key two different shapes among a plain value, an object and a list, then the load fails.**

- (a) A nested config counts as the object or the list its text describes.

With the clause, `P_A=1` beside `P_A_="{ b: 1 }"` is refused like `P_A=1` beside `P_A__B=1`. An object described by `P_A_` and completed by `P_A__C` keeps one shape, and loads. So does a list inside it: `P_A_="{ b: [1] }"` completed by `P_A__B_1`.

## One value per key

Two names of one source may also give one key two values of the same shape. Arguments stand in an order, and repeating an option to override it is a common shell habit, which HOCON shares for a key written twice. The environment has no order that a person wrote, so a choice between `APP_A=1` and `APP_a=2` would be an accident of names. What it does have is names that say more than others: `APP_A__B` names a value inside the text that `APP_A_` holds, and whoever sets it means that value.

**§ <a id="qwqkb130c">qwqkb130c</a> When two names of one source give one key a value of the same shape, the later argument of the command line counts, and the more precise variable of the environment.**

- (a) A variable is the more precise one when its name goes on inside the nested config that the other holds.

- (b) If two variables after one prefix name the same key or the same list item, such as `P_A` and `P_a`, or `P_A_0_` and `P_A__0_`, then the load fails with a `ParseException` that names both.

- (c) Where both values are objects, they merge key by key, and the rule applies to each key that both hold.

- (d) When one argument is given several times, only its last value is read, whatever the shape of the others.

- (e) When an argument gives a whole list, it replaces the items that earlier arguments gave, whatever their shape, and an argument after it replaces or adds one item.

The position on the command line decides, whatever the names are: `--k--b 1 --k- "{b: 2}"` gives 2, and the other order gives 1. The third clause is the rule of [layering](layering.md) for two sources, and so is the last one: a list is replaced, not extended. `--k-0 5 --k-1 6 --k- "[1]"` gives `[1]`, where the 6 would otherwise survive in a list its author wrote whole. `--k- "[1]" --k-1 6` gives `[1, 6]`. The name of a replaced argument still follows the grammar of lists: `--k-0-2 5 --k- "[]"` gives the list `k` a key `0_2`, and is refused. The number of underscores before an index says nothing of precision, since one and two name the same item: `P_A_0_0` completes the list that `P_A__0_` holds, as `P_A_0__B` completes an object there. `test_later_argument_wins`, `test_replaced_argument_keeps_the_grammar`, `test_precise_name_wins_over_a_nested_config` and `test_two_variables_for_one_key` hold the cases.

## Nested configs

A large object is tedious to spell one variable at a time, so a variable may hold config text. Earlier versions tried to parse every value, and the changelog of 1.1.1 gives the reason for the suffix: "to avoid collision with string (e.g. url)". `test_url` keeps a URL whole, and `test_nested` in `TestEnvVars` reads the same text as a config with the suffix and as a plain text without it.

**§ <a id="gs5et5wak">gs5et5wak</a> A name that ends with an underscore holds a nested config as HOCON text, and every other name holds its text unchanged.**

- (a) When a nested config refers to `${NAME}` and defines no such key itself, the value comes from the environment variable of that name.

- (b) If the text is no valid config, or a required `${NAME}` is found in neither place, then the load fails with a `ParseException` that names the variable.

- (c) If HOCON cannot read the text or combine its values, then the message leaves the text out, and gives the line and the character of a mistake of grammar.

The README calls the reference "useful for aliases": `PREFIX_SUB_="{ value: ${PREFIX_VAR} }"` gives `value` the text of `PREFIX_VAR`. pyhocon resolves a reference inside an object only, and fails with an error about its own classes on a text that is a list, such as `[${NAME}]`. dataconf gives it that list inside an object when the text opens with the bracket, and a comment before the bracket still fails (`test_nested_config_reads_the_environment`). `test_bad_nested_config` and `test_env_missing_substitution_is_parse_exception` hold the refusals. The name matters there, since one faulty text is hard to find among all the variables of a process, as the report of issue #213 shows.

A variable often holds a password, and a failure ends up in the logs. `P_DB_=hunter2`, with an underscore too many, used to print the grammar of the parser over 2,500 characters and the word it met. Neither the message nor the traceback holds it now (`test_bad_nested_config_keeps_its_text_out`). A file or a text the caller names still has its broken line quoted, since its author needs it.

JSON text is HOCON text too, and [sources](sources.md) says how it is decoded. The key `_type`, which selects a subclass in [alternatives](alternatives.md), is given in a nested config, `P_V_="{ _type: X }"`: a flat name would need the three underscores that the grammar refuses.

## Types

Issue #35 found that an `int`, a `float` or a `bool` could not be loaded from the environment at all, since a variable is always text. Pull request #36 answered with a strict mode that `env` turns off, and the README states it: "the strict mode is disabled and value might be casted". An argument is text for the same reason, and the README gives it the same parsing.

**§ <a id="hvzt0ease">hvzt0ease</a> `env` and `cli` turn strict mode off, so that text that spells a number fills a field that declares numbers, unless the caller passes `strict` to them.**

`test_env_var_cast_35` holds the conversion and `test_env_strict_kwarg_overrides_default` the choice of the caller. An enum and a `Literal` declare numbers by listing them. The conversions are in [values](values.md), and the reach of the mode over a chain of sources is in [layering](layering.md).

## Arguments

The README writes `TEST_A` as `--test-a`, the usual spelling of an option, and passes `sys.argv` as it is. Its first word is the name of the program, which is no setting (`test_with_cmd`).

**§ <a id="h6bk22erb">h6bk22erb</a> `cli` reads `--name value` pairs, where each name follows the grammar of environment variables without a prefix and a dash stands for an underscore.**

- (a) If the first word does not open with `--`, then `cli` takes it as the name of the program and reads the pairs after it.

- (b) When no pair is given, the source is an empty config.

- (c) If a later word stands where a `--name` is expected, or the last name has no value, then the load fails with a `ParseException`.

`--test--a 1` is thus `test { a = 1 }`, and `--test-0 1` opens the list `test`. An empty list of arguments used to crash, which pull request #267 fixed (`test_empty`, `test_cmd_only`): a program started without options loads the defaults of its class. `test_invalid` holds the missing value.
