"""HOCON and properties text, checked by reading it back."""

import json
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pyparsing
from pyhocon import ConfigFactory
from pyhocon import HOCONConverter

from dataconf.exceptions import ParseException
from dataconf.exceptions import path_to_str
from dataconf.hocon import _HOCON_ERRORS
from dataconf.hocon import _parse_hocon
from dataconf.trees import _layer
from dataconf.trees import _pairs


# silcrow:functional
def _reads_back(text: str, tree: object) -> bool:
    # § vrzeva34k@6c26g
    try:
        return _parse_hocon(text) == tree
    except (ParseException, pyparsing.ParseBaseException, *_HOCON_ERRORS):
        return False


def _leaves(value: Any, keys: tuple = ()) -> Iterator[tuple[tuple, Any]]:
    """Each value that holds no other, after the keys and the indexes that lead there."""
    if isinstance(value, (dict, list)) and value:
        for k, v in _pairs(value):
            yield from _leaves(v, (*keys, k))
    else:
        yield keys, value


def _leaf_place(keys: tuple) -> str:
    # § vrzeva34k.j@tqav9
    return path_to_str(
        "".join(f"[{key}]" if isinstance(key, int) else f".{key}" for key in keys)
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
        # § one vrzeva34k.b@g1mev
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
