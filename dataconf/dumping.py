"""From an instance to a tree that a format can hold."""

import dataclasses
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
from inspect import isclass
from pathlib import PurePath
from typing import Any
from typing import get_args
from typing import get_origin
from uuid import UUID

from dateutil.relativedelta import relativedelta
from isodate import Duration
from isodate import duration_isoformat
from isodate import parse_duration
from yaml import YAMLError
from yaml import safe_dump

from dataconf.annotations import _DICT_ORIGINS
from dataconf.annotations import _VALUE_CLASSES
from dataconf.annotations import NoneType
from dataconf.annotations import _has_type_field
from dataconf.annotations import _is_named
from dataconf.annotations import _kinds
from dataconf.annotations import _type_hints
from dataconf.annotations import is_optional
from dataconf.exceptions import ParseException
from dataconf.exceptions import TypeConfigException
from dataconf.exceptions import path_to_str
from dataconf.parsing import __parse
from dataconf.parsing import _Load


def _item_kinds(kinds: list[Any], place: int | None) -> list[Any]:
    """The same for an item, or for the value of a mapping when it has no place."""
    # § hryhec8mm@hnk3w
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


# What a format writes beside text, numbers, booleans and null.
_OWN_TYPES = {"yaml": set, "hocon": Decimal, "toml": Decimal, "properties": Decimal}


_YAML_KEYS = {bool, int, float, NoneType, date, datetime}


def _loads_as(value: Any, member: Enum, strict: bool) -> bool:
    try:
        # silcrow:skip
        load = _Load(
            strict, ignore_unexpected=False, first_only=True, fields={}, met=[]
        )
        return __parse(value, type(member), "", load) is member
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
        # § vrzeva34k.d@0w55v
        raise ParseException(
            f"no ISO 8601 duration expresses {value!r} at {path_to_str(path)}"
        )
    return text


def _type_name(clazz: type, kinds: Sequence[Any]) -> str | None:
    """What `_type` holds where these types leave a choice of class."""
    classes = {kind for kind in kinds if is_dataclass(kind)}
    parts = f"{clazz.__module__}.{clazz.__name__}".split(".")
    names = [".".join(parts[i:]) for i in reversed(range(len(parts)))]
    # A module imported later may add a subclass of any name to an interface.
    # § one hryhec8mm.b@pdx4j
    if any(
        isclass(kind)
        and kind not in (Any, object)
        and not is_dataclass(kind)
        and not issubclass(kind, _VALUE_CLASSES)
        for kind in kinds
    ):
        return names[-1]
    # § one hryhec8mm@n21ra
    if len(classes) < 2:
        return None
    # § one hryhec8mm.a@6mmdr
    for name in names:
        if not any(_is_named(other, name) for other in classes - {clazz}):
            return name
    return names[-1]


def _absent_is_none(f: dataclasses.Field, ftype: Any) -> bool:
    # § csmn0mg07.a@mqp26
    if f.default_factory is not MISSING:
        return f.default_factory() is None
    if f.default is not MISSING:
        return f.default is None
    return is_optional(ftype)


def __generate(value: object, path: str, out: str, kinds: Sequence[Any] = ()):
    # § zhqjzbth0@h6rm0
    # A member may also be a path, whose own `name` hides the one of the member.
    if isinstance(value, Enum):
        # § kphmn82k8.c@tp44d
        by_value = _loads_as(value._value_, value, strict=True)
        return __generate(value._value_ if by_value else value._name_, path, out)

    if is_dataclass(value) and not isinstance(value, type):
        return _generate_dataclass(value, path, out, kinds)

    if isinstance(value, dict):
        return _generate_mapping(value, path, out, kinds)

    if isinstance(value, (list, tuple)):
        return [
            __generate(e, f"{path}[{i}]", out, _item_kinds(kinds, i))
            for i, e in enumerate(value)
        ]

    # § kphmn82k8@zkve3
    if isinstance(value, (PurePath, UUID)):
        # § kphmn82k8.e@y04ws
        return str(value)

    # § one kphmn82k8.a@b3wmt
    if isinstance(value, (date, time)):
        return value.isoformat()

    if isinstance(value, bytes):
        # § kphmn82k8.d@wf7bx
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError as e:
            # § vrzeva34k.c@j0vzz
            raise ParseException(
                f"bytes that are not UTF-8 text at {path_to_str(path)}"
            ) from e

    if isinstance(value, relativedelta):
        return _relativedelta_iso(value, path)

    if isinstance(value, timedelta):
        # § kphmn82k8.b@8wqab
        return duration_isoformat(value)
    # § end kphmn82k8

    if value is None and out in ("toml", "properties"):
        # § one vrzeva34k.a@ny24z, vrzeva34k.j@fvsg6
        raise ParseException(f"{out} cannot encode null at {path_to_str(path)}")

    if isinstance(value, set) and out == "yaml":
        # PyYAML writes the items of a set itself.
        try:
            safe_dump(value)
        except YAMLError as e:
            # § vrzeva34k.f@v2py8
            raise ParseException(
                f"YAML cannot hold an item of the set at {path_to_str(path)}: {e}"
            ) from e

    # § one vrzeva34k.f@4746a
    if value is None or isinstance(value, (bool, _OWN_TYPES.get(out, bool))):
        return value

    # A subclass is written as its base, since PyYAML refuses it.
    if isinstance(value, str):
        return str.__str__(value)

    if isinstance(value, int):
        return int(value)

    if isinstance(value, float):
        return float(value)

    # § one vrzeva34k.f@rbzmk
    raise ParseException(f"cannot dump {type(value)} at {path_to_str(path)}")


def _generate_dataclass(value: object, path: str, out: str, kinds: Sequence[Any]):
    tree = {}
    name = _type_name(type(value), kinds)
    # § one hryhec8mm.c@asm17, zhqjzbth0.c@cva4v
    if name is not None and not _has_type_field(type(value)):
        tree["_type"] = name
    hints = _type_hints(type(value))
    # § one csmn0mg07@er8a4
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
        # § one kphmn82k8.f@ae98p
        text = _key_text(k, path)
        if text in texts:
            # § vrzeva34k.e@wr5ke
            raise ParseException(
                f"two keys have the text form {text!r} at {path_to_str(path)}"
            )
        if out == "properties" and "." in text:
            # § vrzeva34k.b@6b3x7
            raise ParseException(
                f"properties cannot encode dict keys that contain '.', got {text!r} at {path_to_str(path)}"
            )
        texts.add(text)
        # § one kphmn82k8.g@r6m6c
        key = k if out == "yaml" and type(k) in _YAML_KEYS else text
        tree[key] = __generate(v, f"{path}.{text}", out, _item_kinds(kinds, None))
    return tree
