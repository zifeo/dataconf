"""Config trees: plain objects and lists, and how those of several sources combine."""

import copy
from collections.abc import Iterable
from dataclasses import fields
from dataclasses import is_dataclass
from enum import Enum
from typing import Any

from dataconf.exceptions import ParseException
from dataconf.exceptions import path_to_str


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
                # § one cd16kcq1b.d@nbe44, n5qb359q3.h@ezjfb
                raise ParseException(
                    f"one source gives both {dash!r} and {name!r} at {path_to_str(path)}"
                )
        # § one hxnwcjcys@bb2yz
        parts.append({dashed.get(k, k): v for k, v in part.items()})
    # § one cd16kcq1b.b@29q9g
    return _merge(parts)


def _pairs(value: dict | list) -> Iterable[tuple[Any, Any]]:
    return value.items() if isinstance(value, dict) else enumerate(value)


def _shape(value: Any) -> str:
    # § b70k7h571.a@a8de6
    if isinstance(value, (list, tuple, _Item)):
        return "a list"
    return "an object" if isinstance(value, dict) else "a plain value"


class _Item(dict):
    """One item of a list under its index, as a name gives it."""
