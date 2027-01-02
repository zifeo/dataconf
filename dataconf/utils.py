import copy
import dataclasses
import json
import re
import sys
import typing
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
from enum import IntEnum
from inspect import getargs
from inspect import isabstract
from inspect import isclass
from itertools import product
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


def __parse_type(value: Any, clazz: type, path: str, check: bool):
    # § bzb4axdr8@p8pqc
    try:
        if check:
            return value
    except TypeError:
        pass

    # § one n5qb359q3.a@kpar7
    raise TypeConfigException(
        # § one ky5cfc0qb.a@dfn19
        f"expected type {clazz} at {path_to_str(path)}, got {_given_type(value)}"
    )


def _given_type(value: Any) -> type:
    """The type to name in a message, without the classes of this module."""
    return dict if isinstance(value, dict) else type(value)


def is_union(origin):
    # § q7872nfx3.a@d4a09
    return origin is Union or origin is UnionType


def _union_members(clazz: Any) -> list[Any]:
    # § q7872nfx3@whd0e
    members = []
    for arg in get_args(clazz):
        # § one wk8bykfnm.a@nb2hv
        member = _unwrap_type(arg)
        if is_union(get_origin(member)):
            members.extend(_union_members(member))
        else:
            members.append(member)
    return members


def is_optional(type: type | Any | str):
    # Optional = Union[T, NoneType]
    clazz = _unwrap_type(type)
    return is_union(get_origin(clazz)) and NoneType in _union_members(clazz)


def _kinds(clazz: Any) -> list[Any]:
    """The types that a value of the declared type may have."""
    clazz = _unwrap_type(clazz)
    return _union_members(clazz) if is_union(get_origin(clazz)) else [clazz]


def _item_kinds(kinds: list[Any], place: int | None) -> list[Any]:
    """The same for an item, or for the value of a mapping when it has no place."""
    # § hryhec8mm@9a9mc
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
    int,
    float,
    str,
    bytes,
    date,
    time,
    timedelta,
    relativedelta,
    PurePath,
    UUID,
    Enum,
    list,
    tuple,
    MappingAbc,
)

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
            # § cd16kcq1b.a@taefh
            if _is_mapping(merged.get(k)) and _is_mapping(v):
                v = _merge([*_parts(merged[k]), v])
            merged[k] = v
    return merged


class _Instance(dict):
    """The fields of a dataclass instance found in a default, which is `of`."""

    of: Any


def _default_tree(value: Any, inside: bool = False) -> Any:
    """A default in which each dataclass instance is an object to read."""
    if is_dataclass(value) and not isinstance(value, type):
        # § x1frjcha0@zskd9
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
    # § one x1frjcha0.c@k3556
    return copy.deepcopy(value) if inside else value


def _parts(value: dict) -> list[dict]:
    return value.parts if isinstance(value, _Merged) else [value]


def _layer(confs: list[Any]) -> Any:
    # § one cd16kcq1b.e@s0z3r
    held = [conf for conf in confs if not _is_mapping(conf) or conf]
    if not held:
        # § cd16kcq1b.c@9g3dr
        return {}
    roots = sorted({_shape(conf) for conf in held})
    if len(roots) > 1:
        # § cd16kcq1b.f@115ds
        raise ParseException(
            f"one source has {roots[0]} at its root and another has {roots[1]}"
        )
    # § one cd16kcq1b.g@wk3ex
    return _merge(held) if _is_mapping(held[-1]) else held[-1]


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
    # § one cd16kcq1b.b@zwb9r
    return _merge(parts)


def _key_text(key: Any, path: str) -> str:
    if isinstance(key, Enum):
        value = key.value
        text = str.__str__(value) if isinstance(value, str) else str(value)
        try:
            # silcrow:skip
            by_value = __parse(text, type(key), path, False, False) is key
        except TypeConfigException:
            by_value = False
        return text if by_value else key.name
    if isinstance(key, (bytes, timedelta, relativedelta)):
        # str() of these is no text that their type loads from.
        # silcrow:skip
        return __generate(key, path, "json")
    return str.__str__(key) if isinstance(key, str) else str(key)


def _tree(value: Any, path: str = "") -> Any:
    # § kv8z0tn7w@63ydb
    if isinstance(value, MappingAbc):
        hocon = isinstance(value, ConfigTree)
        tree = {}
        # ConfigTree splits the keys it is asked for at their dots.
        for k, v in dict.items(value) if hocon else value.items():
            # § one syfs37wmc@x2yw9, yfywyagwv.a@ssg7m
            key = k.strip('"') if hocon else _key_text(k, path)
            if key == "":
                # § yfywyagwv.b@j18qe
                raise ParseException(f"empty key at {path_to_str(path)}")
            if key in tree:
                # § syfs37wmc.a@tfzq2
                raise ParseException(
                    f"two keys have the text form {key!r} at {path_to_str(path)}"
                )
            # § one yfywyagwv@z9bj5
            tree[key] = _tree(v, f"{path}.{key}")
        return tree
    if isinstance(value, list):
        return [_tree(v, f"{path}[]") for v in value]
    if isinstance(value, tuple):
        return tuple(_tree(v, f"{path}[]") for v in value)
    return None if isinstance(value, NoneValue) else value


def _json_object(pairs: list[tuple[str, Any]]) -> dict:
    # § bdyazmbqn.b@yr2a7
    return _merge([{k: v} for k, v in pairs])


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
    # § one bxztamats@ygfmg
    try:
        return _tree(ConfigFactory.parse_string(text, basedir))
    except AttributeError:
        if not text.lstrip().startswith("["):
            raise
        # pyhocon resolves a reference inside an object alone.
        return _tree(ConfigFactory.parse_string(f'"[]" = {text}', basedir))["[]"]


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


def _is_mapping(value: Any) -> bool:
    return isinstance(value, dict)


def _is_collection(value: Any) -> bool:
    return _is_mapping(value) or (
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
    # § gj88bxsaa@d5c18
    # § one gj88bxsaa.e@ndamr
    if value is None:
        # § n5qb359q3.c@k5esr
        raise MalformedConfigException(
            f"expected {clazz.__name__} at {path_to_str(path)} but received None"
        )
    if isinstance(value, (str, bytes, bytearray)):
        # § gj88bxsaa.d@pav3q
        return __parse_type(value, clazz, path, False)
    if _is_mapping(value):
        keys = list(value.keys())
        if not keys:
            # § gj88bxsaa.c@rb0d6
            return __parse_type(value, clazz, path, False)
        try:
            idxs = [int(k) for k in keys]
        except (TypeError, ValueError):
            # § gj88bxsaa.c@p3jcs
            return __parse_type(value, clazz, path, False)
        if set(idxs) != set(range(len(idxs))):
            # § gj88bxsaa.c@zka3b
            return __parse_type(value, clazz, path, False)
        # § one gj88bxsaa.b@f07rm
        return [value[k] for k in sorted(keys, key=lambda k: int(k))]
    if isinstance(value, Sequence):
        # § gj88bxsaa.a@8cyxd
        return list(value)
    return __parse_type(value, clazz, path, False)


def _with_day(text: str) -> str:
    # § wcxge63vj.e@ft90b
    if re.fullmatch(r"\d{4}(-\d\d|-?W\d\d)?", text):
        raise ValueError(f"{text!r} names no day")
    return text


def _relativedelta_iso(value: relativedelta, path: str) -> str:
    # § kphmn82k8.b@k6csx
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
    duration = Duration(**parts)
    text = duration_isoformat(duration)
    if relativedelta(**parts) != value or parse_duration(text) != duration:
        # § vrzeva34k.d@ca5sz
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
    # § dmv805kg4.c@a9tye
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


def _dataclass_children(clazz: type) -> list[list[type]]:
    """The dataclasses below the class, the nearest first, level by level."""
    # § cw5wwagxy@632b3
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
        level = sorted(children.values(), key=lambda c: c.__name__)
        levels.append([c for c in level if is_dataclass(c)])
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
    # § one hryhec8mm.b@gmbvt
    if any(
        isclass(kind)
        and kind is not Any
        and not is_dataclass(kind)
        and not issubclass(kind, _VALUE_CLASSES)
        for kind in kinds
    ):
        return names[-1]
    # § one hryhec8mm@mr17x
    if len(classes) < 2:
        return None
    # § one hryhec8mm.a@zv2ya
    for name in names:
        if not any(_is_named(other, name) for other in classes - {clazz}):
            return name
    return names[-1]


def _has_index(focus, key) -> bool:
    if isinstance(focus, list):
        return isinstance(key, int) and 0 <= key < len(focus)
    return key in focus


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

    if clazz is int:
        return _parse_int(value, clazz, path, strict)

    if clazz is float:
        return _parse_float(value, clazz, path, strict)

    if clazz is str:
        return __parse_type(value, clazz, path, isinstance(value, str))

    # § one hbvzby4d3@5mpwn
    if clazz is Any:
        return _plain(value)

    if isclass(clazz) and (issubclass(clazz, Enum) or issubclass(clazz, IntEnum)):
        return _parse_enum(value, clazz, path, strict)

    if isclass(clazz) and issubclass(clazz, Path):
        # § jtrwqnx3s.a@s93p7
        if isinstance(value, (str, Path)):
            return clazz(value)
        return __parse_type(value, clazz, path, False)

    if get_origin(clazz) is (Literal):
        return _parse_literal(value, args, path, strict)

    if clazz is time:
        return _parse_time(value, clazz, path)

    if clazz is datetime:
        return _parse_datetime(value, clazz, path)

    if clazz is date:
        return _parse_date(value, clazz, path)

    if clazz is timedelta:
        return _parse_timedelta(value, clazz, path)

    if clazz is bytes:
        return _parse_bytes(value, clazz, path)

    if clazz is UUID:
        return _parse_uuid(value, clazz, path)

    if clazz is relativedelta:
        return _parse_relativedelta(value, clazz, path)

    if not isinstance(clazz, type) or not isclass(clazz):
        # § bzb4axdr8@j0eth
        return __parse_type(value, clazz, path, False)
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
    # § one g7fzegeny.a@pjq7c
    if not _is_mapping(value):
        return __parse_type(value, clazz, path, False)
    if isabstract(clazz):
        # § g7fzegeny.b@b22ex
        raise TypeConfigException(
            f"abstract type {clazz} cannot be built at {path_to_str(path)}"
        )

    fs = {}
    used_keys = set()
    constructor_args = list(_constructor_args(clazz))
    value = _one_spelling(value, [f.name for f, _ in constructor_args], path)

    # § one gvq8v43gc.e@14bvg
    name = None if _has_type_field(clazz) else value.get("_type")
    # § one gvq8v43gc.c@kfab2
    if name not in (None, "") and not _is_named(clazz, name):
        # § one gvq8v43gc.d@vgsgt, n5qb359q3.a@0f1rm
        raise TypeConfigException(
            f"expected type {clazz} at {path_to_str(path)}, and '_type' names {name!r}"
        )

    for f, ftype in constructor_args:
        # § one ky5cfc0qb.d@98925
        fpath = f"{path}.{f.name}"
        # § one dmv805kg4@20fbg
        if f.name in value:
            # § hxnwcjcys@t08rt
            # § one dmv805kg4.f@pafd6
            val = value[f.name]
            used_keys.add(f.name)
        elif f._field_type is dataclasses._FIELD_INITVAR and f.default is not MISSING:
            # § hje7mp07j.b@tvqp0
            continue
        elif f.default_factory is not MISSING or f.default is not MISSING:
            # § dmv805kg4.a@skftd
            val = _default_tree(
                f.default_factory() if f.default is MISSING else f.default
            )

        elif isinstance(ftype, (str, ForwardRef)):
            # Refused below: the type would say whether the field may be absent.
            val = None

        elif is_optional(ftype):
            # Optional not found
            # § dmv805kg4.b@fa378
            fs[f.name] = None
            continue

        elif is_dataclass(ftype):
            fs[f.name] = _absent_section((clazz,), f.name, ftype, path)
            continue

        else:
            # § dmv805kg4.e@9b83w
            raise MalformedConfigException(
                f'expected type {clazz} at {path_to_str(path)}, no field "{f.name}" found'
            )

        # § one ky5cfc0qb@mw3df
        fs[f.name] = __parse(val, ftype, fpath, strict, ignore_unexpected)

    # § hy1a8pc0m@qk9cd
    unexpected_keys = set(value.keys()) - used_keys
    unexpected_keys.discard("_type")
    # § one hy1a8pc0m.a@4xqew
    if len(unexpected_keys) > 0 and not ignore_unexpected:
        # § n5qb359q3.d@vvq0f
        raise UnexpectedKeysException(
            f'unexpected key(s) "{", ".join(map(str, unexpected_keys))}" detected for type {clazz} at {path_to_str(path)}'
        )
    # § end hy1a8pc0m

    # § one g7fzegeny@1k92q
    return clazz(**fs)


def _parse_list(
    value: Any, args: tuple, path: str, strict: bool, ignore_unexpected: bool
):
    # § one c3y22kjv3@pbmj9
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
    # § one c3y22kjv3@8b83n
    if clazz in (tuple, typing.Tuple) and _is_collection(value):  # noqa: UP006
        # § n5qb359q3.f@c1xt1
        raise MissingTypeException(
            f"expected tuple with type information at {path_to_str(path)}: Tuple[?]"
        )

    seq = _sequence_from(value, path, tuple)
    # § one ey2zmpjbj.b@3xysz
    if args == ():
        if len(seq) != 0:
            # § n5qb359q3.c@6p75k
            raise MalformedConfigException(
                f"expected 0 values for tuple at {path_to_str(path)}, got {len(seq)}"
            )
        return ()

    has_ellipsis = args[-1] == Ellipsis
    if has_ellipsis and len(args) != 2:
        # § n5qb359q3.f@1ybhz
        raise MissingTypeException(
            f"expected one type since ellipsis is used at {path_to_str(path)}: Tuple[?, ...]"
        )
    # § ey2zmpjbj@a803n
    # § one ey2zmpjbj.a@crqdv
    _args = args if not has_ellipsis else [args[0]] * len(seq)
    if len(seq) != len(_args):
        # § n5qb359q3.c@e92xb
        raise MalformedConfigException(
            f"expected {len(_args)} values for tuple at {path_to_str(path)}, got {len(seq)}"
        )
    # § one c3y22kjv3.a@pdb2h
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
    # § one jx2wqqx3h.a@hv48q
    if not _is_mapping(value):
        if value is None:
            # § n5qb359q3.c@rykc5
            raise MalformedConfigException(
                f"expected dict at {path_to_str(path)} but received None"
            )
        return __parse_type(value, clazz, path, False)
    # § one c3y22kjv3@qdmg6
    if len(args) != 2:
        # § n5qb359q3.f@xtrnm
        raise MissingTypeException(
            f"expected dict with type information at {path_to_str(path)}: Dict[?, ?]"
        )
    key_type, parse_candidate = args
    parsed = {}
    for k, v in value.items():
        # A source has text keys alone, so a number is always spelled as text.
        # § one jx2wqqx3h.b@fwvk7
        key = __parse(k, key_type, f"key {k!r} of {path_to_str(path)}", False, False)
        if key in parsed:
            # § one jx2wqqx3h.c@0nm2h, n5qb359q3.h@yhkje
            raise ParseException(
                f"the key {k!r} equals another key once read as {key_type} at {path_to_str(path)}"
            )
        # § one c3y22kjv3.a@m75bf, rmpjdhqng.b@nqt7n
        parsed[key] = __parse(
            v,
            parse_candidate,
            # § one ky5cfc0qb.d@xpkbf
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
    members = _union_members(clazz)
    has_none = NoneType in members
    candidates = [m for m in members if m is not NoneType]

    ignore_flags = (False, True) if ignore_unexpected else (False,)
    # § one q7872nfx3.d@5882y
    for ignore_flag in ignore_flags:
        failures = []
        # § one q7872nfx3@whwxb
        for parse_candidate in candidates:
            # § one q7872nfx3.c@7zt3n
            if parse_candidate is bool and str in members and isinstance(value, str):
                continue
            # § one svmphfmwn.a@c6t7c, jkkcpx44y@b0k0c
            try:
                return __parse(value, parse_candidate, path, strict, ignore_flag)
            except _REFUSALS as e:
                # § q7872nfx3.g@wwvx2
                failures += [str(e)]

    if has_none and value is None:
        # § q7872nfx3.b@t25tr
        return None

    expected = f"expected one of {', '.join(map(str, args))}"
    wrong_type = f" at {path_to_str(path)}, got {_given_type(value)}"
    # § q7872nfx3.f@n1qbm
    reasons = [f for f in failures if not f.endswith(wrong_type)]
    if reasons and value is not None:
        listed = "\n- ".join(reasons)
        # § one n5qb359q3.b@skmas
        raise TypeConfigException(
            f"{expected} at {path_to_str(path)}, failed members:\n- {listed}"
        )
    # § end q7872nfx3.f

    # § one q7872nfx3.e@nt8dk
    raise TypeConfigException(f"{expected}{wrong_type}")


def _parse_int(value: Any, clazz: type, path: str, strict: bool):
    # § one dz5r8tyx9@pcj57
    if isinstance(value, bool):
        return __parse_type(value, clazz, path, False)
    # § jygrfszgy@3gh8k
    if not strict and isinstance(value, str):
        # § jygrfszgy.a@34yxz
        try:
            value = int(value)
        except ValueError:
            pass
    return __parse_type(value, clazz, path, isinstance(value, int))


def _parse_float(value: Any, clazz: type, path: str, strict: bool):
    # § one dz5r8tyx9@pcj57
    if isinstance(value, bool):
        return __parse_type(value, clazz, path, False)
    # § jygrfszgy@9vad4
    if not strict and isinstance(value, str):
        # § jygrfszgy.a@326gz
        try:
            value = float(value)
        except ValueError:
            pass
    # § one fnb49grkm@g3g87
    return __parse_type(value, clazz, path, isinstance(value, (float, int)))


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
        # § bbeczeamd.c@vdytw
        named = {
            m.name: m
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


def _parse_time(value: Any, clazz: type, path: str):
    # § wcxge63vj@ddznn
    if isinstance(value, time):
        return value
    raw = __parse_type(value, clazz, path, isinstance(value, str))
    # § one wcxge63vj.a@8qxke
    try:
        # Python reads the day 20000101 as the time 20:00:01.01.
        # § one wcxge63vj.c@7qxvw
        if re.match(r"T?\d{7}", raw):
            raise ValueError(f"{raw!r} has more digits than a time")
        # § one wcxge63vj.d@r29vg
        return time.fromisoformat(raw)
    except ValueError as e:
        # § n5qb359q3.g@38syr
        raise ParseException(
            f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
        )


def _parse_datetime(value: Any, clazz: type, path: str):
    # § wcxge63vj@en9b7
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        # § wcxge63vj.b@sf61x
        return datetime.combine(value, datetime.min.time())
    dt = __parse_type(value, clazz, path, isinstance(value, str))
    # § one wcxge63vj.a@c377f
    try:
        # § one wcxge63vj.d@24pw7
        return isoparse(_with_day(dt))
    except (ValueError, OverflowError) as e:
        # § n5qb359q3.g@r9p8s
        raise ParseException(
            f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
        )


def _parse_date(value: Any, clazz: type, path: str):
    # § wcxge63vj@rnbez
    # § one wcxge63vj.c@e3m26
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    dt = __parse_type(value, clazz, path, isinstance(value, str))
    # § one wcxge63vj.a@5tqjn
    try:
        # § one wcxge63vj.c@mf44t
        return isoparser().parse_isodate(_with_day(dt))
    except (ValueError, OverflowError) as e:
        # § n5qb359q3.g@hgvwd
        raise ParseException(
            f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
        )


def _parse_timedelta(value: Any, clazz: type, path: str):
    # § gjwywnjqq@g1475
    if isinstance(value, timedelta) and not isinstance(value, relativedelta):
        return value
    # § one gjwywnjqq.a@82b68
    try:
        # The text form of a relativedelta fails on a number that no float holds.
        calendar_units = f"expected type {clazz} at {path_to_str(path)}, the duration can not contain years or months, got {value!r}"
        if isinstance(value, relativedelta):
            # § one syv390wdh@ncq44
            if value.years or value.months:
                # § n5qb359q3.g@jstd4
                raise ParseException(calendar_units)
            return timedelta(
                days=value.days,
                hours=value.hours,
                minutes=value.minutes,
                seconds=value.seconds,
                microseconds=value.microseconds,
            )
        # § one gjwywnjqq.b@fv23f
        dt = __parse_type(value, clazz, path, isinstance(value, str))
        duration = parse_duration(dt)
    except (ValueError, OverflowError) as e:
        # § n5qb359q3.g@5p5p7
        raise ParseException(
            f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
        )
    # § one syv390wdh@1zv8d
    if isinstance(duration, Duration):
        # § n5qb359q3.g@424e1
        raise ParseException(calendar_units)
    return duration


def _parse_bytes(value: Any, clazz: type, path: str):
    # § jtrwqnx3s.c@j2wac
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        try:
            return value.encode()
        except ValueError as e:
            # § n5qb359q3.g@4apg8
            raise ParseException(
                f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
            )
    return __parse_type(value, clazz, path, False)


def _parse_uuid(value: Any, clazz: type, path: str):
    # § jtrwqnx3s.b@17pyv
    if isinstance(value, UUID):
        return value
    if isinstance(value, str):
        try:
            return UUID(value)
        except ValueError as e:
            # § n5qb359q3.g@ka7rq
            raise ParseException(
                f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
            )
    return __parse_type(value, clazz, path, False)


def _parse_relativedelta(value: Any, clazz: type, path: str):
    # § gjwywnjqq@kfqeg
    # § one syv390wdh@04red
    if isinstance(value, relativedelta):
        return value
    if isinstance(value, timedelta):
        duration = value
    else:
        # § one gjwywnjqq.b@4bghx
        dt = __parse_type(value, clazz, path, isinstance(value, str))
        # § one gjwywnjqq.a@npbhq
        try:
            duration = parse_duration(dt)
        except (ValueError, OverflowError) as e:
            # § n5qb359q3.g@42ch8
            raise ParseException(
                f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
            )
    if isinstance(duration, Duration):
        # § one syv390wdh.a@4tqym
        if any(n != int(n) for n in (duration.years, duration.months)):
            # § n5qb359q3.g@nx3hq
            raise ParseException(
                f"expected type {clazz} at {path_to_str(path)}, years and months must be whole numbers, got {value!r}"
            )
        extra = duration.tdelta
        # § one syv390wdh@rrgs4
        return relativedelta(
            years=int(duration.years),
            months=int(duration.months),
            days=extra.days,
            seconds=extra.seconds,
            microseconds=extra.microseconds,
        )
    return relativedelta(
        days=duration.days,
        seconds=duration.seconds,
        microseconds=duration.microseconds,
    )


def _parse_interface(
    value: Any, clazz: type, path: str, strict: bool, ignore_unexpected: bool
):
    # § one cw5wwagxy.a@jxh0r
    if not _is_mapping(value):
        return __parse_type(value, clazz, path, False)
    levels = _dataclass_children(clazz)
    subtype = value.get("_type", None)
    # § one gvq8v43gc.c@94ypd
    if subtype is not None and subtype != "":
        # § gvq8v43gc@6p5jv
        levels = [[c for c in level if _is_named(c, subtype)] for level in levels]
        if not any(levels):
            # § gvq8v43gc.b@zpbqe
            raise TypeConfigException(
                f"expected type {clazz} at {path_to_str(path)}, no subclass is named {subtype!r}"
            )

    ignore_flags = (False, True) if ignore_unexpected else (False,)
    child_failures = {}
    child_successes = []
    # § one cw5wwagxy.b@c2tvq
    for ignore_flag, level in product(ignore_flags, levels):
        # § one cw5wwagxy@f5eny
        for child_clazz in level:
            # § one cw5wwagxy.d@jjw55, svmphfmwn.a@bv9jj, jkkcpx44y@6bs8v
            try:
                child_successes.append(
                    (
                        child_clazz,
                        __parse(value, child_clazz, path, strict, ignore_flag),
                    )
                )
            except _REFUSALS as e:
                child_failures[child_clazz] = e
        # § one cw5wwagxy.e@0pj57
        if child_successes:
            break

    if len(child_successes) == 1:
        # § cw5wwagxy@jcsw4
        return child_successes[0][1]
    elif len(child_successes) > 1:
        # § svmphfmwn@523cq
        matching_classes = "\n- ".join(x[0].__name__ for x in child_successes)
        # § one n5qb359q3.e@znvh5
        raise AmbiguousSubclassException(
            f"""multiple subtypes of {clazz} matched at {path_to_str(path)}, use '_type' to disambiguate:\n- {matching_classes}"""
        )

    # no need to check length; false if empty
    if child_failures:
        # § cw5wwagxy.c@n6kjk
        failures = "\n- ".join(map(str, child_failures.values()))
        # § one n5qb359q3.b@mw6a0
        raise TypeConfigException(
            f"expected type {clazz} at {path_to_str(path)}, failed subclasses:\n- {failures}"
        )

    # § one n5qb359q3@pkwk4
    return __parse_type(value, clazz, path, False)


# silcrow:functional
def _reads_back(text: str, tree: object) -> bool:
    # § vrzeva34k@k6s9b
    try:
        return _parse_hocon(text) == tree
    except (ParseException, pyparsing.ParseBaseException, *_HOCON_ERRORS):
        return False


def _absent_is_none(f: dataclasses.Field, ftype: Any) -> bool:
    # § csmn0mg07.a@8pxyb
    if f.default_factory is not MISSING:
        return f.default_factory() is None
    if f.default is not MISSING:
        return f.default is None
    return is_optional(ftype)


def __generate(value: object, path: str, out: str, kinds: Sequence[Any] = ()):
    # § zhqjzbth0@f7j40
    if is_dataclass(value) and not isinstance(value, type):
        return _generate_dataclass(value, path, out, kinds)

    if isinstance(value, dict):
        return _generate_mapping(value, path, out, kinds)

    if isinstance(value, (list, tuple)):
        return [
            __generate(e, f"{path}[]", out, _item_kinds(kinds, i))
            for i, e in enumerate(value)
        ]

    # § kphmn82k8@rpae1
    if isinstance(value, PurePath):
        # § kphmn82k8.e@gkzsj
        return str(value)

    if isinstance(value, Enum):
        # § kphmn82k8.c@v9mf1
        try:
            # silcrow:skip
            by_value = __parse(value.value, type(value), path, True, False) is value
        except TypeConfigException:
            by_value = False
        return __generate(value.value if by_value else value.name, path, out)

    # § kphmn82k8.a@4z1re
    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, time):
        return value.isoformat()

    if isinstance(value, date):
        return value.isoformat()
    # § end kphmn82k8.a

    if isinstance(value, bytes):
        # § kphmn82k8.d@nntse
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError as e:
            # § vrzeva34k.c@f08dy
            raise ParseException(
                f"bytes that are not UTF-8 text at {path_to_str(path)}"
            ) from e

    if isinstance(value, relativedelta):
        return _relativedelta_iso(value, path)

    if isinstance(value, timedelta):
        # § kphmn82k8.b@c1xeg
        return duration_isoformat(value)

    if isinstance(value, UUID):
        # § kphmn82k8.e@edxex
        return str(value)
    # § end kphmn82k8

    if value is None and out in ("toml", "properties"):
        # § vrzeva34k.a@r6381
        kind = "list items" if path.endswith("[]") else "dict values"
        # § one vrzeva34k.j@zbzkq
        raise ParseException(f"{out} cannot encode null {kind} at {path_to_str(path)}")

    if isinstance(value, set) and out == "yaml":
        # PyYAML writes the items of a set itself.
        try:
            safe_dump(value)
        except YAMLError as e:
            # § vrzeva34k.f@jwjk2
            raise ParseException(
                f"YAML cannot hold an item of the set at {path_to_str(path)}: {e}"
            ) from e

    # § one vrzeva34k.f@s8gj4
    if value is None or isinstance(value, (bool, _OWN_TYPES.get(out, bool))):
        return value

    # A subclass is written as its base, since PyYAML refuses it.
    if isinstance(value, str):
        return str.__str__(value)

    if isinstance(value, int):
        return int(value)

    if isinstance(value, float):
        return float(value)

    # § one vrzeva34k.f@965mg
    raise ParseException(f"cannot dump {type(value)} at {path_to_str(path)}")


def _generate_dataclass(value: object, path: str, out: str, kinds: Sequence[Any]):
    tree = {}
    name = _type_name(type(value), kinds)
    # § one hryhec8mm.c@fpq05
    if name is not None and not _has_type_field(type(value)):
        tree["_type"] = name
    hints = _type_hints(type(value))
    # § one csmn0mg07@714xa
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
        # § one kphmn82k8.f@m47jw
        text = _key_text(k, path)
        if text in texts:
            # § vrzeva34k.e@0chja
            raise ParseException(
                f"two keys have the text form {text!r} at {path_to_str(path)}"
            )
        if out == "properties" and "." in text:
            # § vrzeva34k.b@3fm3y
            raise ParseException(
                f"properties cannot encode dict keys that contain '.', got {text!r} at {path_to_str(path)}"
            )
        texts.add(text)
        # § one kphmn82k8.g@xbzp0
        key = k if out == "yaml" and type(k) in _YAML_KEYS else text
        tree[key] = __generate(v, f"{path}.{text}", out, _item_kinds(kinds, None))
    return tree


def _leaves(value: Any, keys: tuple = ()) -> Iterator[tuple[tuple, Any]]:
    """Each value that holds no other, after the keys and the indexes that lead there."""
    if isinstance(value, (dict, list)) and value:
        for k, v in value.items() if isinstance(value, dict) else enumerate(value):
            yield from _leaves(v, (*keys, k))
    else:
        yield keys, value


def _leaf_place(keys: tuple) -> str:
    # § vrzeva34k.j@9pq7x
    return path_to_str(
        "".join("[]" if isinstance(key, int) else f".{key}" for key in keys)
    )


def __to_hocon(value: object) -> str:
    # § zhqjzbth0.a@ane5w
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


def __to_properties(value: object) -> str:
    leaves = [] if value == {} else list(_leaves(value))
    text = "".join(_property(keys, leaf) for keys, leaf in leaves)
    # § one vrzeva34k.b@4h04p
    if _reads_back(text, _indexed(value)):
        return text
    place = ()
    for keys, leaf in leaves:
        tree = _indexed(leaf)
        for key in reversed(keys):
            tree = {str(key): tree}
        if not _reads_back(_property(keys, leaf), tree):
            place = keys
            break
    raise ParseException(
        f"properties cannot encode a key or a value that would not read back the same at {_leaf_place(place)}"
    )


def _shape(value: Any) -> str:
    # § b70k7h571.a@23amc
    if isinstance(value, dict):
        return "an object"
    if isinstance(value, (list, tuple)):
        return "a list"
    return "a plain value"


def _flat_name(name: str) -> str:
    # § one vtfkg2srx@2kess
    name = name.lower()
    # Two underscores at the end announce a nested config as one does.
    return name[:-1] if name.endswith("__") and name[-3:] != "___" else name


def _focus_key(focus, key):
    # § xpr80p7gs.a@7h96f
    if isinstance(focus, list):
        return key
    return str(key) if isinstance(key, int) else key


def _give(givers, focus, key, v, giver):
    givers[id(focus), key] = giver
    if isinstance(v, (dict, list)):
        givers[id(v), None] = giver
        for k, item in v.items() if isinstance(v, dict) else enumerate(v):
            _give(givers, v, k, item, giver)


def _append(focus, index, v, label):
    if not isinstance(index, int):
        # § g9wsj5dx8.h@j2k49
        raise EnvListFormatException(
            f"{label} gives the key {index!r} to a list, which takes indexes"
        )
    if index != len(focus):
        # § g9wsj5dx8.g@0k6tn
        raise EnvListOrderException(
            f"{label} gives the index {index} to a list that expects {len(focus)}"
        )
    focus.append(v)


def _put(givers, focus, key, v, giver):
    rank, label, _ = giver
    if not _has_index(focus, key):
        if isinstance(focus, list):
            _append(focus, key, v, label)
        else:
            focus[key] = v
        _give(givers, focus, key, v, giver)
    elif _shape(focus[key]) != _shape(v):
        # § b70k7h571@znark
        raise ParseException(
            f"{label} makes {key!r} {_shape(v)}, and it already is {_shape(focus[key])}"
        )
    else:
        prior, prior_label, whole = givers[id(focus), key]
        if rank == prior or not (whole or isinstance(v, dict)):
            # § qwqkb130c.b@gxz37
            raise ParseException(f"{prior_label} and {label} give the same key")
        if isinstance(v, dict):
            # § qwqkb130c.c@bsecs
            for k, item in v.items():
                _put(givers, focus[key], k, item, giver)
        elif rank > prior:
            # § qwqkb130c@00e7p
            focus[key] = v
            _give(givers, focus, key, v, giver)


def _set_lens(givers, p, focus, v, giver):
    rank, label, _ = giver
    opener = (rank, label, False)
    key = _focus_key(focus, p[0])
    after = p[1] if len(p) > 1 else None

    # A word right after an index is a mistake, which the list refuses below.
    word = isinstance(after, str) and after != ""
    if isinstance(focus, list) and isinstance(key, int) and not word:
        # § qwqkb130c.e@34se3
        list_rank, _, whole = givers[id(focus), None]
        if whole and list_rank > rank:
            return

    # list (only if the focus/value is already a list or if it starts with element 0)
    # § one g9wsj5dx8.b@hbfnf
    parent_is_list = _has_index(focus, key) and isinstance(focus[key], list)
    # § one g9wsj5dx8.c@6mfv4
    is_index = isinstance(after, int) and (after == 0 or parent_is_list)

    # compose path
    if after and not is_index:
        # § one xpr80p7gs@dr8sa
        return _set_lens(givers, [f"{p[0]}_{after}", *p[2:]], focus, v, giver)

    # value
    if after is None:
        _put(givers, focus, key, v, giver)
        return

    # dict
    if after == "":
        # § xpr80p7gs@400tf
        # []{x} and {}{x}
        if not _has_index(focus, key):
            # § g9wsj5dx8.e@dz3xs
            _put(givers, focus, key, {}, opener)
        elif not isinstance(focus[key], (dict, list)):
            # § b70k7h571@xvckz
            raise ParseException(
                f"{label} cannot nest under {key!r}, which is {_shape(focus[key])}"
            )
        return _set_lens(givers, p[2:], focus[key], v, giver)

    # [][x] and {}[x]
    # § one g9wsj5dx8.a@x2e6s
    if not _has_index(focus, key):
        # § g9wsj5dx8.e@h74jd
        _put(givers, focus, key, [], opener)
    elif not parent_is_list:
        # § b70k7h571@ww9ba
        raise ParseException(
            f"{label} cannot nest under {key!r}, which is {_shape(focus[key])}"
        )
    # § one g9wsj5dx8@n0c4k
    return _set_lens(givers, p[1:], focus[key], v, giver)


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
    ret = {}
    # The rank and the label of the name that gave each value, each list under the key
    # None too, and whether it gave the value itself or a part of it.
    givers = {}

    # § one qwqkb130c.a@r093y
    for name, v, label, rank in sorted(names, key=lambda x: _env_sort_key(x[0])):
        if name.endswith("_"):
            # § gs5et5wak@c1g9y
            try:
                # § one gs5et5wak.a@6j94d
                v = _parse_hocon(v)
            except (ParseException, pyparsing.ParseBaseException, *_HOCON_ERRORS) as e:
                # § gs5et5wak.b@46ghq
                raise ParseException(
                    f"{label} ends with `{label[-1]}` and expects a nested config, got: {e}"
                ) from e
            name = name[:-1]

        # The added underscores make three in a row of an empty first or last part too.
        if "___" in f"__{name}_":
            # § xpr80p7gs.b@z4kxz
            raise ParseException(f"{label} has an empty key")

        # § one xpr80p7gs@9v567
        path = [_int_or_string(e) for e in name.split("_")]
        # silcrow:skip
        _set_lens(givers, path, ret, v, (rank, label, True))

    return ret


def __env_vars_parse(prefix: str, obj: dict[str, str]):
    unprefixed = prefix == UNPREFIXED
    if unprefixed:
        # § br20pb9cj@xdaf1
        prefix = ""
    elif not prefix.endswith("_") and prefix != "":
        # § cxt66n395.a@gvca8
        prefix = f"{prefix}_"

    names = {}
    # Capitals sort first, so HTTP_PROXY comes before http_proxy.
    # § one cxt66n395@bvdj1
    for k in sorted(k for k in obj if k.startswith(prefix)):
        name = _flat_name(k[len(prefix) :])
        if unprefixed and _NO_ENV_NAME.search(name):
            # § br20pb9cj.a@0kwmj
            continue
        if unprefixed and names.get(name) == k.upper():
            # § br20pb9cj.b@8ktbg
            continue
        if name in names:
            # § qwqkb130c.b@kjsg0
            raise ParseException(
                f"env var {names[name]} and env var {k} give the same key"
            )
        names[name] = k
    entries = []
    for name, k in names.items():
        # A name that goes on inside another is longer, and two names of one item differ
        # by a doubled underscore alone.
        # § one qwqkb130c.a@2mrvy
        rank = len(name.replace("__", "_"))
        # § one ky5cfc0qb.c@m72vb
        entries.append((name, obj[k], f"env var {k}", rank))
    # silcrow:skip
    return __names_parse(entries)


def path_to_str(path: str) -> str:
    # § ky5cfc0qb.d@196p5
    return path if len(path) > 0 else "root"


def __cli_parse(argv: list[str]):
    names = {}
    i = 0

    # § one h6bk22erb.b@pqdw0
    if argv and not argv[0].startswith("--"):
        # § h6bk22erb.a@371j1
        i += 1

    # § h6bk22erb@8n1er
    while i < len(argv):
        curr = argv[i]
        if not curr.startswith("--"):
            # § h6bk22erb.c@gz2gy
            raise ParseException(f"cli argument {curr} is misplaced")

        if i + 1 == len(argv):
            # § h6bk22erb.c@s7632
            raise ParseException(f"cli argument {curr} has no value")

        name = _flat_name(curr[2:].replace("-", "_"))
        # § one ky5cfc0qb.c@xa4yw
        label = f"cli argument {curr}"
        # The name takes the place of its last value.
        # § one qwqkb130c.d@yw8et
        names.pop(name, None)
        # § one qwqkb130c@xc073
        names[name] = (name, argv[i + 1], label, i)
        i += 2

    # silcrow:skip
    return __names_parse(list(names.values()))
