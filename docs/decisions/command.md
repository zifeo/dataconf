# Command

A config file is often edited by someone who does not run the program that reads it, and its mistakes then show up at the next start. Checking the file earlier, by hand or in a script, should not require writing a Python program first. The same goes for moving a config from one format to another.

The class already says what the file must hold, so the `dataconf` command reuses it. The README gives its two purposes: "validation or converting between supported file formats". It adds no rule of its own about configs: [sources](sources.md) says how the file is read, [dataclasses](dataclasses.md) and [values](values.md) say what it may hold, and [dumping](dumping.md) says how the result is written.

## Validating and converting

Both purposes are one operation. The command loads the file, and a file that loads is valid. It then prints what was loaded, and choosing another format for that print is a conversion. The first version of `run` printed the Python form of the instance, and the next one replaced it with `dumps`, so that the output is a config again.

**§ <a id="jzt7vdyme">jzt7vdyme</a> The command loads the config file given by `-c` into the class that `-d` names in the module `-m`, then prints the loaded instance as config text.**

- (a) If the file does not load, or the instance cannot be written in the chosen format, then the command prints no config, reports the exception on standard error and exits with a failure status.

What is printed is the instance, not the file: a default of the class is written out, and the comments of the file are gone.

The text goes out in the encoding of the terminal, as for any program that prints, also where a shell sends it to a file. Under a Latin-1 locale such a file is not the UTF-8 that a load expects. `PYTHONUTF8=1`, or `dump` in place of the command, gives UTF-8 everywhere.

The refusal is what makes the command a validation. The README shows one, a duration given as a number, answered with `TypeConfigException: expected type <class 'datetime.timedelta'> at .duration, got <class 'int'>`. A person reads that message. A script reads the exit status, and `run` exits with zero only after the config is printed.

## Choosing the output format

**§ <a id="wqn0vaj79">wqn0vaj79</a> `-o` chooses the format of the printed config among those that `dumps` writes.**

- (a) Where the caller gives no `-o`, the command prints HOCON.

- (b) If `-o` names another format, then the command refuses it and lists the accepted names.

Someone who only validates a file has no format to choose, so the option has to be optional. For a while an omitted `-o`, like an unknown one, reached `dumps` without a usable format, and the command printed the internal form of a config tree as if it had worked. Pull request #271 closed both cases: "CLI `-o` defaults to `hocon` with format choices". HOCON is also the format the library assumes for text, as the README states. The names are those of `out` in [dumping](dumping.md), read in any letter case as `dumps` reads them.

## Two ways to start it

**§ <a id="fnh947p7w">fnh947p7w</a> `dataconf` and `python -m dataconf` start the same command, with the same options.**

- (a) Both look for the module of `-m` in the current directory first, unless Python runs in safe-path mode.

Pull request #271 added the second form, and `test_python_module_entrypoint` runs it. When the packaging moved to another tool, pull request #273 listed both among the things that stay: "CLI entry point stays `dataconf.cli:run` (`python -m dataconf` still goes through `__main__.py`)".

The sample of the README names `app.config`, a module of the project being worked on, which is often not installed. Python puts the current directory on its path for `python -m` alone, so the installed `dataconf` used to fail on the README's own command. The cost is that a module planted in the directory is run, as with `python -m`. Python's safe-path mode, `PYTHONSAFEPATH`, exists for a caller who fears that, and both forms follow it (`test_module_in_the_current_directory`).
