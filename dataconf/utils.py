import copy
import dataclasses
import json
import re
import sys
import threading
import typing
from collections.abc import Iterable
from collections.abc import Iterator
from collections.abc import Mapping as MappingAbc
from collections.abc import MutableMapping
from collections.abc import Sequence
from dataclasses import MISSING
from dataclasses import fields
from dataclasses import is_dataclass
from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from decimal import Decimal
from enum import Enum
from inspect import getargs
from inspect import isabstract
from inspect import isclass
from itertools import product
from operator import attrgetter
from pathlib import Path
from pathlib import PurePath
from types import UnionType
from typing import Annotated
from typing import Any
from typing import Final
from typing import ForwardRef
from typing import Literal
from typing import Union
from typing import get_args
from typing import get_origin
from typing import get_type_hints
from uuid import UUID

import pyparsing
from dateutil.parser import isoparse
from dateutil.parser import isoparser
from dateutil.relativedelta import relativedelta
from isodate import Duration
from isodate import duration_isoformat
from isodate import parse_duration
from pyhocon import ConfigFactory
from pyhocon import HOCONConverter
from pyhocon.config_tree import ConfigTree
from pyhocon.config_tree import NoneValue
from pyhocon.exceptions import ConfigException
from pyhocon.exceptions import ConfigWrongTypeException
from yaml import YAMLError
from yaml import safe_dump

from dataconf.exceptions import AmbiguousSubclassException
from dataconf.exceptions import EnvListFormatException
from dataconf.exceptions import EnvListOrderException
from dataconf.exceptions import MalformedConfigException
from dataconf.exceptions import MissingTypeException
from dataconf.exceptions import ParseException
from dataconf.exceptions import TypeConfigException
from dataconf.exceptions import UnexpectedKeysException

NoneType = type(None)

_BOOL_TRUE = {"true", "1", "yes", "on", "t", "y"}
_BOOL_FALSE = {"false", "0", "no", "off", "f", "n"}


def __parse_bool(value: Any):
    # § s0phjzxr2@jc1fq
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalised = value.strip().lower()
        if normalised in _BOOL_TRUE:
            # § s0phjzxr2.a@16fec
            return True
        if normalised in _BOOL_FALSE:
            # § s0phjzxr2.b@tpmte
            return False
    return None


def _listed_number(text: str, listed: Sequence[Any]) -> Any:
    """The listed number or boolean that the text spells, or the text."""
    for kind, read in ((int, int), (float, float), (bool, __parse_bool)):
        try:
            number = read(text)
        except ValueError:
            continue
        for v in listed:
            if type(v) is kind and v == number:
                return v
    return text


def __parse_type(value: Any, clazz: type, path: str, check: bool, hint: str = ""):
    # § bzb4axdr8@pvvr8
    if check:
        return value

    # § one n5qb359q3.a@z69w0
    raise TypeConfigException(
        # § one ky5cfc0qb.a@pepp2
        f"expected type {clazz} at {path_to_str(path)}, got {_given_type(value)}{hint}"
    )


def _given_type(value: Any) -> type:
    """The type to name in a message, without the classes of this module."""
    return dict if isinstance(value, dict) else type(value)


def is_union(origin):
    # § q7872nfx3.a@d4a09
    return origin is Union or origin is UnionType


def _kinds(clazz: Any) -> list[Any]:
    """The types that a value of the declared type may have."""
    # § q7872nfx3@pr4f8
    # § one wk8bykfnm.a@1reb1
    clazz = _unwrap_type(clazz)
    if not is_union(get_origin(clazz)):
        return [clazz]
    return [kind for arg in get_args(clazz) for kind in _kinds(arg)]


def is_optional(clazz: Any) -> bool:
    # Optional = Union[T, NoneType]
    kinds = _kinds(clazz)
    return len(kinds) > 1 and NoneType in kinds


def _item_kinds(kinds: list[Any], place: int | None) -> list[Any]:
    """The same for an item, or for the value of a mapping when it has no place."""
    # § hryhec8mm@2mr4k
    items = []
    for kind in kinds:
        origin, args = get_origin(kind), get_args(kind)
        if place is None:
            declared = args[1:] if origin in _DICT_ORIGINS else ()
        elif origin is tuple and Ellipsis not in args:
            declared = args[place : place + 1]
        else:
            declared = args[:1] if origin in (list, tuple) else ()
        for clazz in declared:
            items += _kinds(clazz)
    return items


# What the load says when a type does not take a value, and another may.
_REFUSALS = (
    TypeConfigException,
    MalformedConfigException,
    UnexpectedKeysException,
    ParseException,
)

# Beside its own exceptions, pyhocon lets these out when two values do not combine,
# when an included file is not UTF-8, when a reference holds dots alone and when a
# duration is too large. Python refuses to read a number of thousands of digits with a
# ValueError.
_HOCON_ERRORS = (
    ConfigException,
    ValueError,
    TypeError,
    AttributeError,
    IndexError,
    OverflowError,
)

# An annotation written as text is an expression, and fails as one.
_ANNOTATION_ERRORS = (
    ArithmeticError,
    AttributeError,
    LookupError,
    NameError,
    SyntaxError,
    TypeError,
    ValueError,
)

# Reentrant, since a signal handler or a log handler may load during a load.
_PYHOCON_LOCK = threading.RLock()

UNPREFIXED = "UNSAFE_UNPREFIXED"
_ENV_KEY_PARTS = re.compile(r"(\d+)")
# An empty part, or a word after the index of a list, as in a_0_b.
_NO_ENV_NAME = re.compile(
    r"^_|^$|___|[^_]_0(?:_(?:0|[1-9][0-9]*))*_(?!(?:0|[1-9][0-9]*)(?:_|$))[^_]"
)
_DICT_ORIGINS = {dict, MappingAbc, MutableMapping}

# The classes that hold one value or items. Any other plain class is an interface.
_VALUE_CLASSES = (
    NoneType,
    bool,
    int,
    float,
    str,
    bytes,
    date,
    datetime,
    time,
    timedelta,
    relativedelta,
    PurePath,
    UUID,
    Enum,
    list,
    tuple,
    set,
    MappingAbc,
)

_UNREAD = ", and dataconf does not read this type from text"

# What a format writes beside text, numbers, booleans and null.
_OWN_TYPES = {"yaml": set, "hocon": Decimal, "toml": Decimal, "properties": Decimal}
_YAML_KEYS = {bool, int, float, NoneType, date, datetime}


class _Merged(dict):
    """An object that several sources share, with the object of each in `parts`."""

    parts: list[dict]


def _merge(parts: list[dict]) -> _Merged:
    merged = _Merged()
    merged.parts = parts
    for part in parts:
        for k, v in part.items():
            # § cd16kcq1b.a@5g9qg
            if isinstance(merged.get(k), dict) and isinstance(v, dict):
                v = _merge([*_parts(merged[k]), v])
            merged[k] = v
    return merged


class _Instance(dict):
    """The fields of a dataclass instance found in a default, which is `of`."""

    of: Any


def _copied(value: Any) -> Any:
    """A copy, in which an object that Python cannot copy is itself."""
    # § yd1z0yvs1.b@h6ske
    try:
        return copy.deepcopy(value)
    # A class may refuse its copy with any exception.
    except Exception:  # noqa: BLE001
        if isinstance(value, dict):
            return {k: _copied(v) for k, v in value.items()}
        if type(value) in (list, tuple):
            return type(value)(_copied(v) for v in value)
        return value


def _default_tree(value: Any, inside: bool = False) -> Any:
    """A default in which each dataclass instance is an object to read."""
    # A member may also be a tuple or a dataclass instance.
    if isinstance(value, Enum):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        # § x1frjcha0@g8qph
        tree = _Instance(
            (f.name, _default_tree(getattr(value, f.name), True))
            for f in fields(value)
            if hasattr(value, f.name)
        )
        tree.of = value
        return tree
    if isinstance(value, dict):
        return {k: _default_tree(v, inside) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_default_tree(v, inside) for v in value]
    # § one x1frjcha0.c@cs0h3, x1frjcha0.d@6dwe0
    return _copied(value) if inside else value


def _parts(value: dict) -> list[dict]:
    return value.parts if isinstance(value, _Merged) else [value]


def _layer(confs: list[Any]) -> Any:
    # § one cd16kcq1b.e@n1qhq
    held = [conf for conf in confs if not isinstance(conf, dict) or conf]
    if not held:
        # § cd16kcq1b.c@skm6h
        return {}
    roots = sorted({_shape(conf) for conf in held})
    if len(roots) > 1:
        # § cd16kcq1b.f@p5ybs
        raise ParseException(
            f"one source has {roots[0]} at its root and another has {roots[1]}"
        )
    # § one cd16kcq1b.g@c15hq
    return _merge(held) if isinstance(held[-1], dict) else held[-1]


def _one_spelling(value: dict, names: list[str], path: str) -> dict:
    dashed = {name.replace("_", "-"): name for name in names if "_" in name}
    parts = []
    for part in _parts(value):
        for dash, name in dashed.items():
            if dash in part and name in part:
                # § one cd16kcq1b.d@gq0b0, n5qb359q3.h@mw53t
                raise ParseException(
                    f"one source gives both {dash!r} and {name!r} at {path_to_str(path)}"
                )
        # § one hxnwcjcys@bb2yz
        parts.append({dashed.get(k, k): v for k, v in part.items()})
    # § one cd16kcq1b.b@29q9g
    return _merge(parts)


def _loads_as(value: Any, member: Enum, strict: bool) -> bool:
    try:
        # silcrow:skip
        return __parse(value, type(member), "", strict, False) is member
    except TypeConfigException:
        return False


def _key_text(key: Any, path: str) -> str:
    if isinstance(key, Enum):
        value = key._value_
        text = str.__str__(value) if isinstance(value, str) else str(value)
        return text if _loads_as(text, key, strict=False) else key._name_
    if isinstance(key, (bytes, timedelta, relativedelta)):
        # str() of these is no text that their type loads from.
        # silcrow:skip
        return __generate(key, path, "json")
    return str.__str__(key) if isinstance(key, str) else str(key)


def _tree(value: Any, path: str = "") -> Any:
    # § kv8z0tn7w@ha8kb
    if isinstance(value, Enum):
        return value
    if isinstance(value, MappingAbc):
        hocon = isinstance(value, ConfigTree)
        tree = {}
        # ConfigTree splits the keys it is asked for at their dots.
        for k, v in dict.items(value) if hocon else value.items():
            # § one syfs37wmc@rw30z, yfywyagwv.a@t5dhj
            key = k.strip('"') if hocon else _key_text(k, path)
            if key == "":
                # § yfywyagwv.b@v4fs9
                raise ParseException(f"empty key at {path_to_str(path)}")
            if key in tree:
                # § syfs37wmc.a@wd50j
                raise ParseException(
                    f"two keys have the text form {key!r} at {path_to_str(path)}"
                )
            # § one yfywyagwv@12623
            tree[key] = _tree(v, f"{path}.{key}")
        return tree
    if isinstance(value, list):
        return [_tree(v, f"{path}[]") for v in value]
    if isinstance(value, tuple):
        return tuple(_tree(v, f"{path}[]") for v in value)
    return None if isinstance(value, NoneValue) else value


def _json_object(pairs: list[tuple[str, Any]]) -> dict:
    # § bdyazmbqn.b@ews5f
    return _merge([{k: v} for k, v in pairs])


def _pyhocon_parse(text: str, basedir: str | None) -> Any:
    # § one b0ez9w8ym.a@676st
    with _PYHOCON_LOCK:
        # pyhocon changes the spaces that pyparsing skips in the whole process, and
        # leaves them changed when it refuses the text.
        # § b0ez9w8ym@qh9km
        spaces = pyparsing.ParserElement.DEFAULT_WHITE_CHARS
        try:
            return ConfigFactory.parse_string(text, basedir)
        finally:
            pyparsing.ParserElement.set_default_whitespace_chars(spaces)


def _syntax_place(e: pyparsing.ParseBaseException) -> str:
    # § one ky5cfc0qb.b@5pct3
    return f"parsing failure line {e.lineno} character {e.col}"


def _parse_hocon(text: str, basedir: str | None = None) -> Any:
    # pyhocon keeps the escapes of JSON as they are and drops empty list items.
    if text.lstrip()[:1] in ("{", "["):
        # § bdyazmbqn@p5jv3
        try:
            data = json.loads(text, object_pairs_hook=_json_object)
        except json.JSONDecodeError:
            # § bdyazmbqn.a@9gf4f
            pass
        else:
            return _tree(data)
    # § one bxztamats@45yhs
    try:
        return _tree(_pyhocon_parse(text, basedir))
    except AttributeError:
        if not text.lstrip().startswith("["):
            raise
        # pyhocon resolves a reference inside an object alone.
        return _tree(_pyhocon_parse(f'"[]" = {text}', basedir))["[]"]


def _type_hints(clazz: type) -> dict[str, Any]:
    # § knmj28401@s6tzt
    try:
        return get_type_hints(clazz)
    except _ANNOTATION_ERRORS:
        pass

    hints = {}
    for name, f in clazz.__dataclass_fields__.items():
        owner = next(
            base
            for base in reversed(clazz.__mro__)
            if vars(base).get("__dataclass_fields__", {}).get(name) is f
        )
        alone = type(owner.__name__, (), {"__annotations__": {name: f.type}})
        try:
            # The module comes first, as get_type_hints does for a class: a field may
            # have the name of its own type.
            hints |= get_type_hints(
                alone,
                globalns=dict(vars(owner)),
                localns=getattr(sys.modules.get(owner.__module__), "__dict__", {}),
            )
        except _ANNOTATION_ERRORS:
            # § knmj28401.a@h35nd
            continue
    return hints


def _constructor_args(clazz: type):
    hints = _type_hints(clazz)
    for f in clazz.__dataclass_fields__.values():
        # § one hje7mp07j@4meqw
        if f._field_type is dataclasses._FIELD_CLASSVAR or not f.init:
            continue
        ftype = hints.get(f.name, f.type)
        # § one hje7mp07j.a@2jae8
        if isinstance(ftype, dataclasses.InitVar):
            ftype = ftype.type
        # § one wk8bykfnm.a@mbt49
        yield f, _unwrap_type(ftype)


def _unwrap_type(clazz: Any) -> Any:
    # § wk8bykfnm@ve4mb
    if clazz is None:
        return clazz
    supertype = getattr(clazz, "__supertype__", None)
    if supertype is not None:
        return _unwrap_type(supertype)
    origin = get_origin(clazz)
    # § one wk8bykfnm.b@tvwqt
    if origin in (Final, Annotated):
        args = get_args(clazz)
        return _unwrap_type(args[0]) if args else clazz
    type_alias = getattr(typing, "TypeAliasType", None)
    if type_alias is not None and isinstance(clazz, type_alias):
        try:
            return _unwrap_type(clazz.__value__)
        except _ANNOTATION_ERRORS:
            # Python evaluates an alias here only. Its name stays an unresolved text.
            # § knmj28401.a@7rs5n
            return clazz.__name__
    return clazz


def _is_collection(value: Any) -> bool:
    return isinstance(value, dict) or (
        isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))
    )


def _plain(value: Any) -> Any:
    # § hbvzby4d3@m03ta
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _sequence_from(value: Any, path: str, clazz: type):
    # § gj88bxsaa@xqzq0
    # § one gj88bxsaa.e@ndamr
    if value is None:
        # § n5qb359q3.c@k5esr
        raise MalformedConfigException(
            f"expected {clazz.__name__} at {path_to_str(path)} but received None"
        )
    if isinstance(value, dict):
        # § gj88bxsaa.c@71xv0
        try:
            items = {int(k): v for k, v in value.items()}
        except (TypeError, ValueError):
            items = {}
        # § one gj88bxsaa.b@7shqb
        if items and items.keys() == set(range(len(value))):
            return [items[i] for i in range(len(value))]
    elif _is_collection(value):
        # § gj88bxsaa.a@a5qjz
        return list(value)
    # § one gj88bxsaa.d@n3qkh
    return __parse_type(value, clazz, path, False)


def _with_day(text: str) -> str:
    # § wcxge63vj.e@ft90b
    if re.fullmatch(r"\d{4}(-\d\d|-?W\d\d)?", text):
        raise ValueError(f"{text!r} names no day")
    return text


def _relativedelta_iso(value: relativedelta, path: str) -> str:
    # § kphmn82k8.b@3qg9t
    parts = {
        unit: getattr(value, unit)
        for unit in (
            "years",
            "months",
            "days",
            "hours",
            "minutes",
            "seconds",
            "microseconds",
        )
    }
    try:
        duration = Duration(**parts)
        text = duration_isoformat(duration)
        same = relativedelta(**parts) == value and parse_duration(text) == duration
    except (ValueError, OverflowError):
        same = False
    if not same:
        # § vrzeva34k.d@qj7eb
        raise ParseException(
            f"no ISO 8601 duration expresses {value!r} at {path_to_str(path)}"
        )
    return text


def _absent_section(owners: tuple[type, ...], name: str, clazz: type, path: str) -> Any:
    """Build the dataclass that the last owner requires under the absent name."""
    if isabstract(clazz):
        # § g7fzegeny.b@se5pr
        raise TypeConfigException(
            f"abstract type {clazz} cannot be built at {path_to_str(f'{path}.{name}')}"
        )
    refusal = f'expected type {owners[-1]} at {path_to_str(path)}, no field "{name}" found and {clazz} cannot be implicitly created'
    if clazz in owners:
        # § dmv805kg4.g@9q0q9
        raise MalformedConfigException(f"{refusal}, since it requires itself")
    # § dmv805kg4.c@868bw
    args = {}
    for f, ftype in _constructor_args(clazz):
        if f.default is not MISSING or f.default_factory is not MISSING:
            continue
        if is_optional(ftype):
            args[f.name] = None
        elif is_dataclass(ftype):
            args[f.name] = _absent_section(
                (*owners, clazz), f.name, ftype, f"{path}.{name}"
            )
        else:
            # § one dmv805kg4.d@2g5nj, n5qb359q3.c@h0618
            raise MalformedConfigException(refusal)
    return clazz(**args)


def _is_replaced(c: type, clazz: type) -> bool:
    """Whether the module of a subclass now holds another definition of it."""
    # § cw5wwagxy.g@11vr2
    try:
        # The name of a class made in a function leads nowhere.
        held = attrgetter(c.__qualname__)(sys.modules[c.__module__])
    except (AttributeError, KeyError):
        return False
    return (
        held is not c
        and isclass(held)
        and issubclass(held, clazz)
        and (held.__module__, held.__qualname__) == (c.__module__, c.__qualname__)
    )


def _dataclass_children(clazz: type) -> list[list[type]]:
    """The dataclasses below the class, the nearest first, level by level."""
    # § cw5wwagxy@9h0st
    levels = []
    level = [clazz]
    while level:
        # slots=True rebuilds the class with the same fields object, and the first one
        # stays in __subclasses__() until it is collected.
        children = {
            id(vars(c).get("__dataclass_fields__", c)): c
            for parent in level
            # Called on `type` itself, parent.__subclasses__() would miss its argument.
            for c in type.__subclasses__(parent)
        }
        # A replaced class may still have subclasses of its own.
        level = sorted(children.values(), key=lambda c: c.__name__)
        levels.append(
            [c for c in level if is_dataclass(c) and not _is_replaced(c, clazz)]
        )
    return levels


def _is_named(clazz: type, name: Any) -> bool:
    # § gvq8v43gc.a@t0kcg
    return f".{clazz.__module__}.{clazz.__name__}".endswith(f".{name}")


def _has_type_field(clazz: type) -> bool:
    return any(f.name == "_type" for f, _ in _constructor_args(clazz))


def _type_name(clazz: type, kinds: Sequence[Any]) -> str | None:
    """What `_type` holds where these types leave a choice of class."""
    classes = {kind for kind in kinds if is_dataclass(kind)}
    parts = f"{clazz.__module__}.{clazz.__name__}".split(".")
    names = [".".join(parts[i:]) for i in reversed(range(len(parts)))]
    # A module imported later may add a subclass of any name to an interface.
    # § one hryhec8mm.b@7950b
    if any(
        isclass(kind)
        and kind not in (Any, object)
        and not is_dataclass(kind)
        and not issubclass(kind, _VALUE_CLASSES)
        for kind in kinds
    ):
        return names[-1]
    # § one hryhec8mm@7ez5f
    if len(classes) < 2:
        return None
    # § one hryhec8mm.a@jvp6w
    for name in names:
        if not any(_is_named(other, name) for other in classes - {clazz}):
            return name
    return names[-1]


# silcrow:technical
def __parse(value: any, clazz: type, path: str, strict: bool, ignore_unexpected: bool):
    # § one wk8bykfnm@g9sx4
    clazz = _unwrap_type(clazz)

    if isinstance(clazz, (str, ForwardRef)):
        # § knmj28401.a@6n4gh
        raise TypeConfigException(
            f"unresolved type annotation {clazz!r} at {path_to_str(path)}"
        )

    # isinstance raises for Any and for a protocol.
    if is_dataclass(value) and clazz in type(value).__mro__:
        return value

    if isinstance(value, _Instance):
        own = type(value.of)
        # signature() would read the annotations, and object.__init__ has no code.
        code = getattr(own.__init__, "__code__", None)
        if not any(kind in own.__mro__ for kind in _kinds(clazz)):
            # § x1frjcha0.b@122xt
            value = dict(value)
        elif code and set(getargs(code).args[1:]) == set(value):
            # § x1frjcha0@29tk8
            clazz = own
        else:
            return _copy_instance(value, own, path, strict, ignore_unexpected)

    if is_dataclass(clazz):
        return _parse_dataclass(value, clazz, path, strict, ignore_unexpected)

    origin = get_origin(clazz)
    args = get_args(clazz)

    if clazz is list or origin is list:
        return _parse_list(value, args, path, strict, ignore_unexpected)

    if clazz is tuple or origin is tuple:
        return _parse_tuple(value, clazz, args, path, strict, ignore_unexpected)

    if clazz in _DICT_ORIGINS or origin in _DICT_ORIGINS:
        return _parse_mapping(value, clazz, args, path, strict, ignore_unexpected)

    if is_union(origin):
        return _parse_union(value, clazz, args, path, strict, ignore_unexpected)

    if clazz is bool:
        # § s0phjzxr2.c@8gym3
        parsed = __parse_bool(value)
        if parsed is not None:
            return parsed
        return __parse_type(value, clazz, path, False)

    if clazz in (int, float):
        return _parse_number(value, clazz, path, strict)

    if clazz is str:
        return __parse_type(value, clazz, path, isinstance(value, str))

    # § one hbvzby4d3@84cce
    if clazz is Any:
        return _plain(value)

    if isclass(clazz) and issubclass(clazz, Enum):
        return _parse_enum(value, clazz, path, strict)

    if isclass(clazz) and issubclass(clazz, Path):
        # § jtrwqnx3s.a@3qh58
        if isinstance(value, (str, Path)):
            return clazz(value)
        return __parse_type(value, clazz, path, False)

    if get_origin(clazz) is (Literal):
        return _parse_literal(value, args, path, strict)

    if clazz in _READERS:
        return _parse_written(value, clazz, path)

    if not isclass(clazz):
        # § bzb4axdr8@qfyc8
        return __parse_type(value, clazz, path, False, _UNREAD)
    return _parse_interface(value, clazz, path, strict, ignore_unexpected)


def _copy_instance(
    value: _Instance, own: type, path: str, strict: bool, ignore_unexpected: bool
):
    # § x1frjcha0.a@1ge2d
    kept = copy.deepcopy(value.of)
    for f, ftype in _constructor_args(own):
        if f.name in value:
            fpath = f"{path}.{f.name}"
            item = __parse(value[f.name], ftype, fpath, strict, ignore_unexpected)
            object.__setattr__(kept, f.name, item)
    return kept


def _parse_dataclass(
    value: Any, clazz: type, path: str, strict: bool, ignore_unexpected: bool
):
    # § one g7fzegeny.a@3ggez
    if not isinstance(value, dict):
        return __parse_type(value, clazz, path, False)
    if isabstract(clazz):
        # § g7fzegeny.b@pm6er
        raise TypeConfigException(
            f"abstract type {clazz} cannot be built at {path_to_str(path)}"
        )

    fs = {}
    given = []
    constructor_args = list(_constructor_args(clazz))
    value = _one_spelling(value, [f.name for f, _ in constructor_args], path)

    # § one gvq8v43gc.e@g1a3b
    name = None if _has_type_field(clazz) else value.get("_type")
    # § one gvq8v43gc.c@mek9k
    if name not in (None, "") and not _is_named(clazz, name):
        # § one gvq8v43gc.d@760s7, n5qb359q3.a@x6p27
        raise TypeConfigException(
            f"expected type {clazz} at {path_to_str(path)}, and '_type' names {name!r}"
        )

    for f, ftype in constructor_args:
        # § one ky5cfc0qb.d@j7syk
        fpath = f"{path}.{f.name}"
        # § one dmv805kg4@rhg1r
        if f.name in value:
            # § one hxnwcjcys@rh568, dmv805kg4.f@8mf69
            val = value[f.name]
        elif f._field_type is dataclasses._FIELD_INITVAR and f.default is not MISSING:
            # § hje7mp07j.b@byba4
            continue
        elif f.default_factory is not MISSING or f.default is not MISSING:
            # § dmv805kg4.a@tfsnf
            val = _default_tree(
                f.default_factory() if f.default is MISSING else f.default
            )

        elif isinstance(ftype, (str, ForwardRef)):
            # Refused below: the type would say whether the field may be absent.
            val = None

        elif is_optional(ftype):
            # Optional not found
            # § dmv805kg4.b@ejgcf
            fs[f.name] = None
            continue

        elif is_dataclass(ftype):
            fs[f.name] = _absent_section((clazz,), f.name, ftype, path)
            continue

        else:
            # § dmv805kg4.e@kmtsj
            raise MalformedConfigException(
                f'expected type {clazz} at {path_to_str(path)}, no field "{f.name}" found'
            )

        # A tree would otherwise be read once per candidate class at each of its levels.
        # § one hy1a8pc0m.b@90t4w
        given.append((f.name, val, ftype, fpath))

    # § hy1a8pc0m@4dmws
    known = {"_type", *(f.name for f, _ in constructor_args)}
    # § one hy1a8pc0m.c@vckj7
    unexpected_keys = [str(k) for k in value if k not in known]
    # § one hy1a8pc0m.a@7cn2z
    if unexpected_keys and not ignore_unexpected:
        # § n5qb359q3.d@w5a9j
        raise UnexpectedKeysException(
            f'unexpected key(s) "{", ".join(unexpected_keys)}" detected for type {clazz} at {path_to_str(path)}'
        )
    # § end hy1a8pc0m

    # A kind declared after the children rules the class out before they are read.
    # § one hy1a8pc0m.d@bhpx3
    given.sort(key=lambda field: isinstance(field[1], (dict, list, tuple)))
    for name, val, ftype, fpath in given:
        # § one ky5cfc0qb@m2tf1
        fs[name] = __parse(val, ftype, fpath, strict, ignore_unexpected)

    # § one g7fzegeny@raxg5
    return clazz(**fs)


def _parse_list(
    value: Any, args: tuple, path: str, strict: bool, ignore_unexpected: bool
):
    # § one c3y22kjv3@n7n9c
    if len(args) != 1 and _is_collection(value):
        # § n5qb359q3.f@36q4d
        raise MissingTypeException(
            f"expected list with type information at {path_to_str(path)}: List[?]"
        )

    # § one c3y22kjv3.a@55qq9, rmpjdhqng.b@02kbk
    return [
        __parse(v, args[0], f"{path}[]", strict, ignore_unexpected)
        for v in _sequence_from(value, path, list)
    ]


def _parse_tuple(
    value: Any,
    clazz: type,
    args: tuple,
    path: str,
    strict: bool,
    ignore_unexpected: bool,
):
    # typing.Tuple has the origin and the arguments of tuple[()].
    # § one c3y22kjv3@6epk1
    if clazz in (tuple, typing.Tuple) and _is_collection(value):  # noqa: UP006
        # § n5qb359q3.f@c1xt1
        raise MissingTypeException(
            f"expected tuple with type information at {path_to_str(path)}: Tuple[?]"
        )

    seq = _sequence_from(value, path, tuple)
    has_ellipsis = args[-1:] == (Ellipsis,)
    if has_ellipsis and len(args) != 2:
        # § n5qb359q3.f@zv7vm
        raise MissingTypeException(
            f"expected one type since ellipsis is used at {path_to_str(path)}: Tuple[?, ...]"
        )
    # § ey2zmpjbj@vdfr0
    # § one ey2zmpjbj.a@q7j5m
    _args = args if not has_ellipsis else [args[0]] * len(seq)
    # § one ey2zmpjbj.b@yxyzv
    if len(seq) != len(_args):
        # § n5qb359q3.c@tqq62
        raise MalformedConfigException(
            f"expected {len(_args)} values for tuple at {path_to_str(path)}, got {len(seq)}"
        )
    # § one c3y22kjv3.a@yv1m8
    return tuple(
        __parse(v, arg, f"{path}[]", strict, ignore_unexpected)
        for v, arg in zip(seq, _args)
    )


def _parse_mapping(
    value: Any,
    clazz: type,
    args: tuple,
    path: str,
    strict: bool,
    ignore_unexpected: bool,
):
    # § jx2wqqx3h@gk1wn
    # § one jx2wqqx3h.a@qzx8h
    if not isinstance(value, dict):
        if value is None:
            # § n5qb359q3.c@4m8rw
            raise MalformedConfigException(
                f"expected dict at {path_to_str(path)} but received None"
            )
        return __parse_type(value, clazz, path, False)
    # § one c3y22kjv3@9ctp0
    if len(args) != 2:
        # § n5qb359q3.f@t2kqa
        raise MissingTypeException(
            f"expected dict with type information at {path_to_str(path)}: Dict[?, ?]"
        )
    key_type, parse_candidate = args
    parsed = {}
    for k, v in value.items():
        # A source has text keys alone, so a number is always spelled as text.
        # § one jx2wqqx3h.b@qttfg
        key = __parse(k, key_type, f"key {k!r} of {path_to_str(path)}", False, False)
        if key in parsed:
            # § one jx2wqqx3h.c@ynz0n, n5qb359q3.h@enc55
            raise ParseException(
                f"the key {k!r} equals another key once read as {key_type} at {path_to_str(path)}"
            )
        # § one c3y22kjv3.a@pc9hs, rmpjdhqng.b@5tx3n
        parsed[key] = __parse(
            v,
            parse_candidate,
            # § one ky5cfc0qb.d@5eh0y
            f"{path}.{k}",
            strict,
            ignore_unexpected,
        )
    return parsed


def _parse_union(
    value: Any,
    clazz: type,
    args: tuple,
    path: str,
    strict: bool,
    ignore_unexpected: bool,
):
    # Optional = Union[T, NoneType]
    members = _kinds(clazz)
    has_none = NoneType in members
    candidates = [m for m in members if m is not NoneType]

    ignore_flags = (False, True) if ignore_unexpected else (False,)
    # § one q7872nfx3.d@w0761
    for ignore_flag in ignore_flags:
        failures = []
        # § one q7872nfx3@gkk2z
        for parse_candidate in candidates:
            # § one q7872nfx3.c@rm5gb
            if parse_candidate is bool and str in members and isinstance(value, str):
                continue
            # § one svmphfmwn.a@xnn3z, jkkcpx44y@vwmen
            try:
                return __parse(value, parse_candidate, path, strict, ignore_flag)
            except _REFUSALS as e:
                # § q7872nfx3.g@9y7qz
                failures += [str(e)]

    if has_none and value is None:
        # § q7872nfx3.b@hxzba
        return None

    expected = f"expected one of {', '.join(map(str, args))}"
    wrong_type = f" at {path_to_str(path)}, got {_given_type(value)}"
    # § q7872nfx3.f@gpgxz
    reasons = [f for f in failures if not f.endswith(wrong_type)]
    if reasons and value is not None:
        listed = "\n- ".join(reasons)
        # § one n5qb359q3.b@00fgh
        raise TypeConfigException(
            f"{expected} at {path_to_str(path)}, failed members:\n- {listed}"
        )
    # § end q7872nfx3.f

    # § one q7872nfx3.e@a6gk7
    raise TypeConfigException(f"{expected}{wrong_type}")


def _parse_number(value: Any, clazz: type, path: str, strict: bool):
    # § one dz5r8tyx9@pcj57
    if isinstance(value, bool):
        return __parse_type(value, clazz, path, False)
    # § jygrfszgy@9vad4
    if not strict and isinstance(value, str):
        # § jygrfszgy.a@w0fmc
        try:
            value = clazz(value)
        except ValueError:
            pass
    # § one fnb49grkm@fyegv
    return __parse_type(value, clazz, path, isinstance(value, (int, clazz)))


def _parse_enum(value: Any, clazz: type, path: str, strict: bool):
    if isinstance(value, clazz):
        return value
    # § one dz5r8tyx9@ytyyr
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise TypeConfigException(
            f"expected str or int at {path_to_str(path)}, got {_given_type(value)}"
        )
    # § one bbeczeamd.a@8ctr9
    if isinstance(value, str) and value in clazz.__members__:
        return clazz[value]
    # § one bbeczeamd@0hp5h
    try:
        return clazz(value)
    except (KeyError, ValueError):
        pass
    named = {}
    if isinstance(value, str):
        # § one bbeczeamd.b@9kj8k
        if not strict:
            number = _listed_number(value, [m.value for m in clazz])
            if number is not value:
                return clazz(number)
        # § bbeczeamd.c@jythj
        named = {
            m._name_: m
            for name, m in clazz.__members__.items()
            if name.casefold() == value.casefold()
        }
        if len(named) == 1:
            return next(iter(named.values()))
        # § end bbeczeamd.c
    # § bbeczeamd.d@m7njg
    several = f", which could be {', '.join(named)}" if named else ""
    raise TypeConfigException(
        f"expected type {clazz} at {path_to_str(path)}, got {value!r}{several}"
    )


def _parse_literal(value: Any, args: tuple, path: str, strict: bool):
    # § b9pzfjy3a@bj2k2
    if any(v == value and type(v) is type(value) for v in args):
        return value
    if not strict and isinstance(value, str):
        # § b9pzfjy3a.a@cvj3h
        listed = _listed_number(value, args)
        if listed is not value:
            return listed
    raise TypeConfigException(
        f"expected one of {', '.join(map(str, args))} at {path_to_str(path)}, got {value}"
    )


def _read_time(text: str) -> time:
    # Python reads the day 20000101 as the time 20:00:01.01.
    # § one wcxge63vj.c@c5hwq
    if re.match(r"T?\d{7}", text):
        raise ValueError(f"{text!r} has more digits than a time")
    # § one wcxge63vj.d@5081b
    return time.fromisoformat(text)


def _read_date(text: str) -> date:
    # § one wcxge63vj.c@dzynd
    return isoparser().parse_isodate(_with_day(text))


def _read_datetime(value: str | date) -> datetime:
    if isinstance(value, date):
        # § wcxge63vj.b@t71te
        return datetime.combine(value, time())
    # § one wcxge63vj.d@mw682
    return isoparse(_with_day(value))


def _read_timedelta(value: str | relativedelta) -> timedelta:
    # § syv390wdh@3vnvx
    if isinstance(value, relativedelta):
        calendar = value.years or value.months
        duration = timedelta(
            days=value.days,
            hours=value.hours,
            minutes=value.minutes,
            seconds=value.seconds,
            microseconds=value.microseconds,
        )
    else:
        duration = parse_duration(value)
        calendar = isinstance(duration, Duration)
    if calendar:
        raise ValueError(f"years or months in {value!r}, which have no fixed length")
    return duration


def _read_relativedelta(value: str | timedelta) -> relativedelta:
    duration = value if isinstance(value, timedelta) else parse_duration(value)
    years = months = 0
    if isinstance(duration, Duration):
        years, months, duration = duration.years, duration.months, duration.tdelta
    # § one syv390wdh.a@ee5w4
    if years != int(years) or months != int(months):
        raise ValueError(f"years or months in {value!r}, which are not whole numbers")
    # § one syv390wdh@9ts76
    return relativedelta(
        years=int(years),
        months=int(months),
        days=duration.days,
        seconds=duration.seconds,
        microseconds=duration.microseconds,
    )


# What each type loads from, beside a value of its own, and how.
# § one wcxge63vj@4xbw8, gjwywnjqq@w05yk
_READERS = {
    # § one jtrwqnx3s.c@5z9jk
    bytes: (str, str.encode),
    # § one jtrwqnx3s.b@k9s1f
    UUID: (str, UUID),
    time: (str, _read_time),
    date: (str, _read_date),
    datetime: ((str, date), _read_datetime),
    timedelta: ((str, relativedelta), _read_timedelta),
    relativedelta: ((str, timedelta), _read_relativedelta),
}


def _parse_written(value: Any, clazz: type, path: str):
    # Python counts a datetime as a date.
    # § one wcxge63vj.c@x1ccf
    if isinstance(value, clazz) and not (clazz is date and isinstance(value, datetime)):
        return value
    sources, read = _READERS[clazz]
    # § one gjwywnjqq.b@844w9
    source = __parse_type(value, clazz, path, isinstance(value, sources))
    # § one wcxge63vj.a@92158, gjwywnjqq.a@x7sb3
    try:
        return read(source)
    except (ValueError, OverflowError) as e:
        # § n5qb359q3.g@q9801
        raise ParseException(
            f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
        )


def _is_held(value: Any, clazz: type) -> bool:
    """Whether the value already is an instance of a class that no text spells."""
    # § bca5y78ez.a@3nmsj
    if type(value) in _VALUE_CLASSES or isinstance(value, dict):
        # Python counts a text as a Hashable, and every value as an object.
        return type(value) is clazz
    try:
        return isinstance(value, clazz)
    except TypeError:
        # A protocol without @runtime_checkable.
        return clazz in type(value).__mro__


def _parse_interface(
    value: Any, clazz: type, path: str, strict: bool, ignore_unexpected: bool
):
    # § one bca5y78ez@nmb7s
    if _is_held(value, clazz):
        return value
    if clazz is object:
        # § bca5y78ez.c@t3w9k
        return __parse_type(
            value, clazz, path, False, ": declare `Any` to take any value"
        )
    levels = _dataclass_children(clazz)
    # § one cw5wwagxy.f@ea9hg
    if not isinstance(value, dict):
        # § one bca5y78ez.b@abn30
        hint = "" if any(levels) else _UNREAD
        return __parse_type(value, clazz, path, False, hint)
    subtype = value.get("_type", None)
    # § one gvq8v43gc.c@03b77
    if subtype is not None and subtype != "":
        # § gvq8v43gc@f2vd3
        levels = [[c for c in level if _is_named(c, subtype)] for level in levels]
        if not any(levels):
            # § gvq8v43gc.b@67mef
            raise TypeConfigException(
                f"expected type {clazz} at {path_to_str(path)}, no subclass is named {subtype!r}"
            )

    ignore_flags = (False, True) if ignore_unexpected else (False,)
    child_failures = {}
    child_successes = []
    # § one cw5wwagxy.b@0da5a
    for ignore_flag, level in product(ignore_flags, levels):
        # § one cw5wwagxy@nrpxb
        for child_clazz in level:
            # § one cw5wwagxy.d@1w5hj, svmphfmwn.a@grv33, jkkcpx44y@e1rkm
            try:
                child_successes.append(
                    (
                        child_clazz,
                        __parse(value, child_clazz, path, strict, ignore_flag),
                    )
                )
            except _REFUSALS as e:
                child_failures[child_clazz] = e
        # § one cw5wwagxy.e@4nvsn
        if child_successes:
            break

    if len(child_successes) == 1:
        # § cw5wwagxy@16f4r
        return child_successes[0][1]
    elif len(child_successes) > 1:
        # § svmphfmwn@16az1
        matching_classes = "\n- ".join(x[0].__name__ for x in child_successes)
        # § one n5qb359q3.e@r7vzn
        raise AmbiguousSubclassException(
            f"""multiple subtypes of {clazz} matched at {path_to_str(path)}, use '_type' to disambiguate:\n- {matching_classes}"""
        )

    # no need to check length; false if empty
    if child_failures:
        # § cw5wwagxy.c@2es5v
        failures = "\n- ".join(map(str, child_failures.values()))
        # § one n5qb359q3.b@nhejm
        raise TypeConfigException(
            f"expected type {clazz} at {path_to_str(path)}, failed subclasses:\n- {failures}"
        )

    # § one n5qb359q3@waxax
    return __parse_type(value, clazz, path, False, _UNREAD)


# silcrow:functional
def _reads_back(text: str, tree: object) -> bool:
    # § vrzeva34k@dpm41
    try:
        return _parse_hocon(text) == tree
    except (ParseException, pyparsing.ParseBaseException, *_HOCON_ERRORS):
        return False


def _absent_is_none(f: dataclasses.Field, ftype: Any) -> bool:
    # § csmn0mg07.a@fxt41
    if f.default_factory is not MISSING:
        return f.default_factory() is None
    if f.default is not MISSING:
        return f.default is None
    return is_optional(ftype)


def __generate(value: object, path: str, out: str, kinds: Sequence[Any] = ()):
    # § zhqjzbth0@53y3e
    # A member may also be a path, whose own `name` hides the one of the member.
    if isinstance(value, Enum):
        # § kphmn82k8.c@mt85y
        by_value = _loads_as(value._value_, value, strict=True)
        return __generate(value._value_ if by_value else value._name_, path, out)

    if is_dataclass(value) and not isinstance(value, type):
        return _generate_dataclass(value, path, out, kinds)

    if isinstance(value, dict):
        return _generate_mapping(value, path, out, kinds)

    if isinstance(value, (list, tuple)):
        return [
            __generate(e, f"{path}[]", out, _item_kinds(kinds, i))
            for i, e in enumerate(value)
        ]

    # § kphmn82k8@tjjv3
    if isinstance(value, (PurePath, UUID)):
        # § kphmn82k8.e@4cxkv
        return str(value)

    # § one kphmn82k8.a@6mvvm
    if isinstance(value, (date, time)):
        return value.isoformat()

    if isinstance(value, bytes):
        # § kphmn82k8.d@xbwn9
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError as e:
            # § vrzeva34k.c@xrjzb
            raise ParseException(
                f"bytes that are not UTF-8 text at {path_to_str(path)}"
            ) from e

    if isinstance(value, relativedelta):
        return _relativedelta_iso(value, path)

    if isinstance(value, timedelta):
        # § kphmn82k8.b@nvj7a
        return duration_isoformat(value)
    # § end kphmn82k8

    if value is None and out in ("toml", "properties"):
        # § vrzeva34k.a@b8vqs
        kind = "list items" if path.endswith("[]") else "dict values"
        # § one vrzeva34k.j@8xxh5
        raise ParseException(f"{out} cannot encode null {kind} at {path_to_str(path)}")

    if isinstance(value, set) and out == "yaml":
        # PyYAML writes the items of a set itself.
        try:
            safe_dump(value)
        except YAMLError as e:
            # § vrzeva34k.f@7ktk6
            raise ParseException(
                f"YAML cannot hold an item of the set at {path_to_str(path)}: {e}"
            ) from e

    # § one vrzeva34k.f@804tj
    if value is None or isinstance(value, (bool, _OWN_TYPES.get(out, bool))):
        return value

    # A subclass is written as its base, since PyYAML refuses it.
    if isinstance(value, str):
        return str.__str__(value)

    if isinstance(value, int):
        return int(value)

    if isinstance(value, float):
        return float(value)

    # § one vrzeva34k.f@4mqt7
    raise ParseException(f"cannot dump {type(value)} at {path_to_str(path)}")


def _generate_dataclass(value: object, path: str, out: str, kinds: Sequence[Any]):
    tree = {}
    name = _type_name(type(value), kinds)
    # § one hryhec8mm.c@fpq05, zhqjzbth0.c@yn02x
    if name is not None and not _has_type_field(type(value)):
        tree["_type"] = name
    hints = _type_hints(type(value))
    # § one csmn0mg07@2taa3
    for f in fields(value):
        if not f.init:
            continue
        item = getattr(value, f.name)
        ftype = hints.get(f.name, f.type)
        # § one csmn0mg07.b@8txh2
        if item is None and _absent_is_none(f, ftype):
            continue
        tree[f.name] = __generate(item, f"{path}.{f.name}", out, _kinds(ftype))
    return tree


def _generate_mapping(value: dict, path: str, out: str, kinds: Sequence[Any]):
    tree = {}
    texts = set()
    for k, v in value.items():
        # § one kphmn82k8.f@cc6a5
        text = _key_text(k, path)
        if text in texts:
            # § vrzeva34k.e@4j654
            raise ParseException(
                f"two keys have the text form {text!r} at {path_to_str(path)}"
            )
        if out == "properties" and "." in text:
            # § vrzeva34k.b@rbr4h
            raise ParseException(
                f"properties cannot encode dict keys that contain '.', got {text!r} at {path_to_str(path)}"
            )
        texts.add(text)
        # § one kphmn82k8.g@99dea
        key = k if out == "yaml" and type(k) in _YAML_KEYS else text
        tree[key] = __generate(v, f"{path}.{text}", out, _item_kinds(kinds, None))
    return tree


def _pairs(value: dict | list) -> Iterable[tuple[Any, Any]]:
    return value.items() if isinstance(value, dict) else enumerate(value)


def _leaves(value: Any, keys: tuple = ()) -> Iterator[tuple[tuple, Any]]:
    """Each value that holds no other, after the keys and the indexes that lead there."""
    if isinstance(value, (dict, list)) and value:
        for k, v in _pairs(value):
            yield from _leaves(v, (*keys, k))
    else:
        yield keys, value


def _leaf_place(keys: tuple) -> str:
    # § vrzeva34k.j@9pq7x
    return path_to_str(
        "".join("[]" if isinstance(key, int) else f".{key}" for key in keys)
    )


def __to_hocon(value: object) -> str:
    # § zhqjzbth0.a@dtp4w
    try:
        text = HOCONConverter.to_hocon(ConfigFactory.from_dict(value))
        # A load reads a Decimal as a float.
        if _reads_back(text, json.loads(json.dumps(value, default=float))):
            return text
    except IndexError:
        # pyhocon has no empty key.
        pass
    for keys, leaf in _leaves(value):
        # § vrzeva34k.i@sgsz9
        number = isinstance(leaf, Decimal) and leaf.is_finite()
        if number and Decimal(repr(float(leaf))) != leaf:
            raise ParseException(
                f"HOCON output needs JSON text, which cannot hold {leaf!r} whole at {_leaf_place(keys)}"
            )
    return json.dumps(value, indent=2, ensure_ascii=False, default=float) + "\n"


def _indexed(value: object) -> object:
    if isinstance(value, dict):
        return {k: _indexed(v) for k, v in value.items()}
    if isinstance(value, list) and value:
        return {str(i): _indexed(v) for i, v in enumerate(value)}
    if isinstance(value, Decimal):
        return str(value)
    return value


def _property(keys: tuple, leaf: Any) -> str:
    # § rfpwp7tqc@7gdzz
    if isinstance(leaf, bool):
        text = str(leaf).lower()
    elif isinstance(leaf, (int, float, dict, list)):
        text = str(leaf)
    else:
        text = json.dumps(str(leaf), ensure_ascii=False)
    return f"{'.'.join(map(str, keys))} = {text}\n"


def _property_tree(keys: tuple, leaf: Any) -> Any:
    tree = _indexed(leaf)
    for key in reversed(keys):
        tree = {str(key): tree}
    return tree


def __to_properties(value: object) -> str:
    leaves = [] if value == {} else list(_leaves(value))
    # pyhocon takes a time that grows with the square of the number of lines.
    for start in range(0, len(leaves), 50):
        part = leaves[start : start + 50]
        text = "".join(_property(*line) for line in part)
        # § one vrzeva34k.b@x75vs
        if not _reads_back(text, _layer([_property_tree(*line) for line in part])):
            place = next(
                (
                    k
                    for k, v in part
                    if not _reads_back(_property(k, v), _property_tree(k, v))
                ),
                (),
            )
            raise ParseException(
                f"properties cannot encode a key or a value that would not read back the same at {_leaf_place(place)}"
            )
    return "".join(_property(*line) for line in leaves)


def _shape(value: Any) -> str:
    # § b70k7h571.a@a8de6
    if isinstance(value, (list, tuple, _Item)):
        return "a list"
    return "an object" if isinstance(value, dict) else "a plain value"


def _flat_name(name: str) -> str:
    # § one vtfkg2srx@2kess
    name = name.lower()
    # Two underscores at the end announce a nested config as one does.
    return name[:-1] if name.endswith("__") and name[-3:] != "___" else name


class _Item(dict):
    """One item of a list under its index, as a name gives it."""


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
            # § b70k7h571@1nfaq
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
            # § gs5et5wak@bxayp
            try:
                # § one gs5et5wak.a@xcx2j
                v = _parse_hocon(v)
            except (ParseException, pyparsing.ParseBaseException, *_HOCON_ERRORS) as e:
                # § gs5et5wak.b@c8w7y
                reason = str(e)
                # § gs5et5wak.c@ymzr8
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
            # § xpr80p7gs.b@8s70g
            raise ParseException(f"{label} has an empty key")

        path = _name_path(name, label, rank, lists, replaced)
        if path is None:
            continue
        for opened in _list_paths(v, path):
            lists[opened] = max(rank, lists.get(opened, -1))
        # Of two names with one rank, the one that goes on inside the other counts.
        # § one qwqkb130c.a@ty87j
        place = (rank, len(path), path)
        if place in entries:
            # § qwqkb130c.b@87e4r
            raise ParseException(f"{entries[place][1]} and {label} give the same key")
        entries[place] = (v, label)

    given = [({}, "")]
    # § one qwqkb130c@sjr3z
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


def path_to_str(path: str) -> str:
    # § ky5cfc0qb.d@196p5
    return path if len(path) > 0 else "root"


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
