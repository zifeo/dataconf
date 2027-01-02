# Alternatives

Some settings have more than one valid shape. A threshold is a number or the word `auto`, a proxy is an address or nothing, a data source is a CSV file with a separator or a Parquet file with an engine. The program declares the alternatives once, and the config only holds the one that applies.

dataconf reads two declarations of this kind. A union lists its members, as in `str | int`. An interface is a plain class, abstract or not, whose subclasses are the alternatives. Both try the alternatives against the value, and they differ when several fit: a union has an order its author wrote, an interface has none.

```mermaid
flowchart TD
  value["A value with several declared types"] --> kind{"Union or interface?"}
  kind -->|union| order["Try the members in their order, without the dataclasses that _type does not name"]
  order -->|one accepts| first["The first that accepts"]
  order -->|none accepts| refused["A refusal"]
  kind -->|interface| fits["Try each subclass, or those that _type names"]
  fits -->|one fits| built["That subclass"]
  fits -->|several fit| ambiguous["A refusal that asks for _type"]
  fits -->|none fits| refused
```

What one type accepts is in [values.md](values.md), and how a dataclass is filled in [dataclasses.md](dataclasses.md).

## Unions

**§ <a id="q7872nfx3">q7872nfx3</a> A union loads a value as the first of its members, in the order the class lists them, that accepts the value.**

- (a) `Union[X, Y]` and `X | Y` declare the same union, and `Optional[X]` declares the union of `X` and `None`.

- (b) When the value is null, a union tries `None` after its other members, wherever the class lists it.

- (c) Where a union lists both `bool` and `str`, the load reads text without trying `bool`.

- (d) Where the caller sets `ignore_unexpected`, a union first looks for a member that accepts the value with no key dropped, and drops unexpected keys only if it finds none.

- (e) If no member accepts the value, then the load refuses it and names the members of the union.

- (f) If the refusal of a member says more than the type of the value itself, such as an item, a key or a text that is no date, then the refusal of the union repeats it.

- (g) If trying a member would fill a list, a tuple or a mapping declared without the types of its items, then the load fails there.

Unions once held two types. Issue #77 declared three, a path or one of two buffers, and pull request #92 replaced the left and right attempts by one attempt per member, in order. `test_union` holds three members, `test_union_dataclasses` a second dataclass chosen because the first refuses the keys, and `test_union_list_or_str` a list beside text.

The order matters when two members accept the same value. A date written as text fits `datetime | str` both ways, and the order says which the program prefers. It also matters in a load that is not strict, where the text `1` is a number for `int | str` and text for `str | int`. Python itself may lose the order: `typing.List[Union[int, str]]` and `typing.List[Union[str, int]]` are one object, the first that the program wrote, where `list[...]` keeps the two apart.

Issue #112 reported that the newer `X | Y` crashed where `Union[X, Y]` loaded, and `test_union_alt_syntax_112` holds both the plain and the optional form since.

Text is the one place where the order gives way. Many words stand for a boolean, as [values.md](values.md) lists, so `bool | str` would turn the setting `"on"` or `"1"` into `True` and the text would be lost. Pull request #273 decided that "`bool | str` keeps `"true"`", and `test_bool_str_union_keeps_string` holds it, a real boolean staying a boolean. A wrapper such as `NewType` or an alias counts as the type it wraps.

Dropping keys makes almost any dataclass fit. With `A(x)` before `B(x, y)`, an object that holds `x` and `y` is a `B`, and dropping `y` would make it an `A`. Pull request #273 fixed that choice, "`ignore_unexpected` no longer picks the wrong dataclass", and `test_ignore_unexpected_does_not_flip_union` holds it.

An optional field used to answer `None` for a value of the wrong type, so a mistake in the config looked like a setting left out. Pull request #271 ended it, and `test_optional_does_not_swallow` and `test_list_none_union` hold the two sides.

`test_union` holds the message of the refusal where a number meets text and a dataclass: naming the members says it all. It is not enough for an optional section, such as `list[Server] | None`, where the mistake is one key of the second server. The refusal then gives the reasons, as an interface does since pull request #10, and the path of the mistake stays visible.

A collection without the types of its items is a mistake of the class, which no config can correct, and [values.md](values.md) refuses to fill it. Hiding it behind the next member would hand that member a value the class gave to another. So `list | list[int]` fails on `[1]`, and `list[int] | list` loads it. A value that the collection would not read anyway, such as a text or a null, goes on to the next member: `Mapping | str` loads a text, and a field `Mapping | None` left out is `None`, as programs rely on.

## Interfaces

**§ <a id="cw5wwagxy">cw5wwagxy</a> A plain class used as a type is an interface: the load reads an object as the one of its dataclass subclasses, direct or not, that the object fits.**

- (a) ~~If the value is neither an object nor a dataclass instance of the interface, then the interface refuses it.~~

- (b) Where the caller sets `ignore_unexpected`, an interface first looks for the subclasses that the object fits with no key dropped, and drops unexpected keys only if it finds none.

- (c) If the load refuses the object for every subclass it tries, then the interface refuses it and gives the reason of each.

- (d) If trying a subclass would fill a list, a tuple or a mapping declared without the types of its items, then the load fails there.

- (e) An interface tries its direct subclasses, then the subclasses of those and so on, and stops at the first level where one fits.

- (f) If the value is neither an object nor an instance of the interface, then the interface refuses it.

- (g) When the module of a subclass holds another definition of it under the same name, that definition replaces it among the subclasses.

The README declares `people` and `zone` with the same `AbstractBaseClass` and gets a `Person` and a `Zone`. The idea comes from Scala, where a configuration library reads a family of classes through their common trait. Pull request #10 brought it with classes nested in one another, and its review preferred "simple inheritance". The reason given there is that an interface can have many subclasses, and finding them is nicer for the user than "a long union list". Python only knows the subclasses whose modules the program has imported.

The object itself tells the subclasses apart, by its keys and by the types of its values. Issue #19 asked that two subclasses may share a field name, and `test_name_conflict_19` holds it: both have `file_path`, and `engine` or `sep` decides. `test_traits_string_impl` and `test_traits_int_impl` hold the simple cases. A text that is no date rules out a subclass that wants a date, as it rules out a member of a union.

A subclass of a subclass belongs to the family for Python, and for a dump, which writes its name. The load found the direct ones alone, and refused what the dump had written. A class and its own subclass often fit the same object, since the second only adds fields with a default. Trying the nearest level first keeps the class that such an object always gave, and asks for no `_type` (`test_subclass_of_a_subclass`).

Clause (f) took the place of (a), which refused an instance that is no dataclass. An interface is a plain class, and whether it has a dataclass below depends on the modules the program has imported. An instance of it has the declared type either way, as [unread classes](values/unread-classes.md) says of any class.

Running a notebook cell again, reloading a module and `slots=True` all make a class a second time, and Python lists the former one until it is collected. Both fitted the same object, and `_type` could not tell them apart. The definition that the module holds is the one the program means, and a subclass of a former definition still counts while nothing replaces it. Two classes that a function makes under one name are both alive, and no module holds them, so the object stays ambiguous: losing one of them in silence would be worse than the refusal (`test_class_defined_again_replaces_the_former`, `test_slots_subclass_is_one_subclass`).

A key can only decide if it is not dropped first, so an interface follows unions when unexpected keys are ignored.

An interface that answers "nothing fits" leaves the user with one question, why the subclass they meant was refused. Pull request #10 collects the reasons, and `test_traits_failure` holds the message: a missing field for one subclass, an unexpected key for the other. A subclass with an incomplete annotation fails the load for the reason given above for unions.

## When several fit

**§ <a id="svmphfmwn">svmphfmwn</a> When an object fits several subclasses at the same level of an interface, the interface refuses it, names them and asks for `_type`.**

- (a) If an object or a part of it is ambiguous while the load tries a member of a union or a subclass of an interface, then the load fails there.

Nothing in the program ranks the subclasses. The first version built the first one that fit, in alphabetical order, so a new subclass, or a new name for an old one, could silently change what an existing config builds. Pull request #45 replaced that by an error, and `test_traits_ambiguous` holds its message. Moving on to the next candidate would hide the two classes and the key that settles them, and would make one level higher the silent choice that pull request #45 ended. The price is a config refused although a later candidate fits it, or although the ambiguous one would have failed on another field. `_type` is the way out at either level (`test_ambiguity_ends_a_union`, `test_ambiguity_ends_an_interface`).

**§ <a id="gvq8v43gc">gvq8v43gc</a> In an object that the load reads as a class, the key `_type` names that class.**

- (a) `_type` holds the name of the class, alone or after one or more of the last parts of its module path, and each part is compared whole.

- (b) If `_type` names no subclass of the interface, then the interface refuses the object and quotes what `_type` holds.

- (c) When `_type` is null or an empty text, the load chooses the class as if the key were absent.

- (d) If `_type` names another class than the dataclass to fill, then the dataclass refuses the object and quotes what `_type` holds.

- (e) Where the dataclass to fill declares a field named `_type`, the key holds the value of that field.

Pull request #45 introduced the key for subclasses with the same fields, and gives the forms. The class `a.b.c.d.AmbigImplTwo` is named by `AmbigImplTwo`, by `d.AmbigImplTwo`, by `c.d.AmbigImplTwo` or in full. The short form keeps configs readable, and the longer ones separate two classes of the same name in two modules. If the name still fits several, "it will still throw an error", as the law above says.

A part is compared whole because names often end alike. `Impl` names `Impl` and leaves `OtherImpl` out.

The fourth clause carries the key to unions. Pull request #45 speaks of subclasses alone, and for `source: Csv | Parquet`, two classes that both have only a `path`, the config `_type = Parquet` built a `Csv` without a word. Now `Csv` refuses the object and the union goes on to `Parquet`. A field with a single class follows the same rule: a `_type` that names something else is a mistake, or belongs to another program, and building the class anyway would hide it. Ignoring the key on such a field lost, since the load would then need to know whether a dataclass stands alone or in a union. `test_type_chooses_in_a_union` and `test_type_that_names_another_class` hold both sides.

A class may have a field called `_type` for a reason of its own. The key is then data, and `test_field_named_type_is_data` holds it. An interface reads the key first, so the value there must name one of its subclasses too.

The named subclass must still fit the object, and its refusal is given like any other. A name that matches nothing is a mistake of the config, even when the rest of the object fits some subclass. A null or an empty text is no name: it is what a template leaves when nobody chose. Pull request #45 reads a null like an absent key, and an empty text matched every class there, which comes to the same. `test_type_does_not_mutate_config` loads a whole config through an interface with `_type`, so the key works at the root too. [dumping.md](dumping.md) says when a dump writes it.

## Errors of a class

A class may check its own fields, and raise where they make no sense together.

**§ <a id="jkkcpx44y">jkkcpx44y</a> When the constructor of a dataclass raises an exception that is not one of dataconf, such as a `ValueError` in `__post_init__`, the load ends and the exception reaches the caller as it was raised.**

- (a) If another value already failed the load, then the refusal gives its mistakes in place of the exception, as [hbq9eyf6r](errors.md#hbq9eyf6r) says.

A plain field and an interface let such an error through, and only a union absorbed it. An optional section `K | None` then answered "expected one of K, NoneType" and the reason of the class was lost, and `K | Other` handed out an `Other` holding the very value that `K` forbids. Other validation libraries use such errors to tell the members of a union apart. That reading lost: the type of a value and its `_type` already choose the class, and an error of the class says that the chosen one is wrong. An exception of dataconf raised by the class counts as a refusal like any other, since nothing tells the two apart. `test_error_of_the_class_ends_the_load` holds a plain field, both unions and an interface.
