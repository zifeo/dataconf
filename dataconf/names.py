"""The names of environment variables and arguments, and the tree they spell."""

import re
from collections.abc import Iterator
from typing import Any

import pyparsing
from pyhocon.exceptions import ConfigWrongTypeException

from dataconf.exceptions import EnvListFormatException
from dataconf.exceptions import EnvListOrderException
from dataconf.exceptions import ParseException
from dataconf.hocon import _HOCON_ERRORS
from dataconf.hocon import _parse_hocon
from dataconf.hocon import _syntax_place
from dataconf.trees import _Item
from dataconf.trees import _pairs
from dataconf.trees import _shape

UNPREFIXED = "UNSAFE_UNPREFIXED"


_ENV_KEY_PARTS = re.compile(r"(\d+)")


# An empty part, or a word after the index of a list, as in a_0_b.
_NO_ENV_NAME = re.compile(
    r"^_|^$|___|[^_]_0(?:_(?:0|[1-9][0-9]*))*_(?!(?:0|[1-9][0-9]*)(?:_|$))[^_]"
)


def _flat_name(name: str) -> str:
    # § one vtfkg2srx@2kess
    name = name.lower()
    # Two underscores at the end announce a nested config as one does.
    return name[:-1] if name.endswith("__") and name[-3:] != "___" else name


def _list_paths(value: Any, path: tuple) -> Iterator[tuple]:
    """The path of each list in a nested config."""
    if isinstance(value, list):
        yield path
    if isinstance(value, (dict, list)):
        for k, v in _pairs(value):
            yield from _list_paths(v, (*path, k))


def _name_path(
    name: str, label: str, rank: int, lists: dict[tuple, int], replaced: dict
) -> tuple | None:
    """The keys and the indexes of a name, or None if a later list replaces its item.

    `lists` has the path of each list that the names read so far open, with the rank of
    the name that gives it whole, and `replaced` has those that replaced names open.
    """
    path = ()
    parts = [_int_or_string(e) for e in name.split("_")]
    while parts:
        is_replaced = lists.get(path, rank) > rank
        if is_replaced:
            lists = replaced
            lists[path] = rank
        key = parts.pop(0)
        if path not in lists:
            # § xpr80p7gs.a@we44q
            key = str(key)
        # § one g9wsj5dx8@wg5ag
        while parts and parts[0] not in ("", 0):
            # § one g9wsj5dx8.b@hkf9t
            if isinstance(parts[0], int) and (*path, key) in lists:
                break
            # § one xpr80p7gs@4zhb6, g9wsj5dx8.c@5s84z
            key = f"{key}_{parts.pop(0)}"
        if path in lists and not isinstance(key, int):
            # § g9wsj5dx8.h@x5k61
            raise EnvListFormatException(
                f"{label} gives the key {key!r} to a list, which takes indexes"
            )
        path = (*path, key)
        # § one g9wsj5dx8.e@mv1bb
        if parts and parts[0] == "":
            # § one xpr80p7gs@jn05v
            parts.pop(0)
        elif parts:
            # § one g9wsj5dx8.a@m1y3g
            lists.setdefault(path, -1)
        if is_replaced:
            # § qwqkb130c.e@34747
            return None
    return path


def _combined(given: list[tuple[Any, str]], key: Any = None) -> Any:
    """The value of a key from what each name gives to it, the one that counts last."""
    shape = _shape(given[0][0])
    for value, label in given:
        if _shape(value) != shape:
            # § b70k7h571@a77ts
            raise ParseException(
                f"{label} makes {key!r} {_shape(value)}, and it already is {shape}"
            )
    if shape == "a plain value":
        # § qwqkb130c@s27qz
        return given[-1][0]

    parts = {}
    for value, label in given:
        if isinstance(value, list):
            # § qwqkb130c.e@jmqnr
            parts = {}
        for k, v in _pairs(value):
            parts.setdefault(k, []).append((v, label))
    if shape == "an object":
        # § qwqkb130c.c@2q2sy
        return {k: _combined(v, k) for k, v in parts.items()}
    for expected, index in enumerate(sorted(parts)):
        if index != expected:
            # § g9wsj5dx8.g@c1kp9
            raise EnvListOrderException(
                f"{parts[index][0][1]} gives the index {index} to a list that expects {expected}"
            )
    return [_combined(parts[i], i) for i in range(len(parts))]


def _int_or_string(v):
    # § g9wsj5dx8.d@9exgg
    if v.isascii() and v.isdigit() and (len(v) == 1 or not v.startswith("0")):
        return int(v)
    return v


def _env_sort_key(k: str):
    # § g9wsj5dx8.f@1a1sn
    return tuple(
        int(part) if part.isdecimal() else part for part in _ENV_KEY_PARTS.split(k)
    )


def __names_parse(names: list[tuple[str, str, str, int]]):
    """Read names, each with its text, its label and its rank: the highest counts."""
    lists, replaced = {}, {}
    entries = {}
    # In this order, the name that opens a list comes before the others of that list.
    for name, v, label, rank in sorted(names, key=lambda x: _env_sort_key(x[0])):
        if name.endswith("_"):
            # § gs5et5wak@r3sh3
            try:
                # § one gs5et5wak.a@xtmmd
                v = _parse_hocon(v)
            except (ParseException, pyparsing.ParseBaseException, *_HOCON_ERRORS) as e:
                # § gs5et5wak.b@nvajh
                reason = str(e)
                # § gs5et5wak.c@npmsb
                if isinstance(e, pyparsing.ParseBaseException):
                    reason = _syntax_place(e)
                elif isinstance(e, ConfigWrongTypeException):
                    reason = "values that do not combine"
                # § end gs5et5wak.c
                # The cause would print the text in a traceback.
                raise ParseException(
                    f"{label} ends with `{label[-1]}` and expects a nested config, got: {reason}"
                ) from None
            name = name[:-1]

        # The added underscores make three in a row of an empty first or last part too.
        if "___" in f"__{name}_":
            # § xpr80p7gs.b@cz1et
            raise ParseException(f"{label} has an empty key")

        path = _name_path(name, label, rank, lists, replaced)
        if path is None:
            continue
        for opened in _list_paths(v, path):
            lists[opened] = max(rank, lists.get(opened, -1))
        # Of two names with one rank, the one that goes on inside the other counts.
        # § one qwqkb130c.a@2f5bf
        place = (rank, len(path), path)
        if place in entries:
            # § qwqkb130c.b@8h195
            raise ParseException(f"{entries[place][1]} and {label} give the same key")
        entries[place] = (v, label)

    given = [({}, "")]
    # § one qwqkb130c@zqcvf
    for place in sorted(entries, key=lambda place: place[:2]):
        v, label = entries[place]
        for key in reversed(place[-1]):
            v = _Item({key: v}) if isinstance(key, int) else {key: v}
        given.append((v, label))
    return _combined(given)


def __env_vars_parse(prefix: str, obj: dict[str, str]):
    unprefixed = prefix == UNPREFIXED
    if unprefixed:
        # § br20pb9cj@xdaf1
        prefix = ""
    elif not prefix.endswith("_") and prefix != "":
        # § cxt66n395.a@gvca8
        prefix = f"{prefix}_"

    capitals = {k.lower() for k in obj if k == k.upper()}
    names = []
    # § one cxt66n395@0b1pk
    for k in sorted(k for k in obj if k.startswith(prefix)):
        name = _flat_name(k[len(prefix) :])
        if unprefixed and _NO_ENV_NAME.search(name):
            # § br20pb9cj.a@rfana
            continue
        if unprefixed and k != k.upper() and k.lower() in capitals:
            # § br20pb9cj.b@0gpwz
            continue
        # § one ky5cfc0qb.c@e1sdw
        names.append((name, obj[k], f"env var {k}", 0))
    # silcrow:skip
    return __names_parse(names)


def __cli_parse(argv: list[str]):
    names = {}
    # § one h6bk22erb.b@k0ps5
    if argv and not argv[0].startswith("--"):
        # § h6bk22erb.a@ze9pd
        argv = argv[1:]

    # § h6bk22erb@rdzj3
    for i in range(0, len(argv), 2):
        curr = argv[i]
        if not curr.startswith("--"):
            # § h6bk22erb.c@p52cx
            raise ParseException(f"cli argument {curr} is misplaced")

        if i + 1 == len(argv):
            # § h6bk22erb.c@tn99r
            raise ParseException(f"cli argument {curr} has no value")

        name = _flat_name(curr[2:].replace("-", "_"))
        # § one ky5cfc0qb.c@dse0w
        label = f"cli argument {curr}"
        # § one qwqkb130c.d@m122h
        names[name] = (name, argv[i + 1], label, i)

    # silcrow:skip
    return __names_parse(list(names.values()))
