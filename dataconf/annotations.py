"""What a type annotation says: its members, its fields, its classes."""

import dataclasses
import sys
import typing
from collections.abc import Mapping as MappingAbc
from collections.abc import MutableMapping
from dataclasses import is_dataclass
from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from enum import Enum
from inspect import isclass
from operator import attrgetter
from pathlib import PurePath
from types import UnionType
from typing import Annotated
from typing import Any
from typing import Final
from typing import Union
from typing import get_args
from typing import get_origin
from typing import get_type_hints
from uuid import UUID

from dateutil.relativedelta import relativedelta

NoneType = type(None)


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
        # § one hje7mp07j@d3nr5
        if f._field_type is dataclasses._FIELD_CLASSVAR or not f.init:
            continue
        ftype = hints.get(f.name, f.type)
        # § one hje7mp07j.a@8ffmc
        if isinstance(ftype, dataclasses.InitVar):
            ftype = ftype.type
        # § one wk8bykfnm.a@v1s3n
        yield f, _unwrap_type(ftype)


def _unwrap_type(clazz: Any) -> Any:
    # § wk8bykfnm@3r08t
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
            # § knmj28401.a@xfq9a
            return clazz.__name__
    return clazz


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
