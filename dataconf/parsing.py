"""From a config tree to the declared type."""

import copy
import dataclasses
import typing
from collections.abc import Sequence
from dataclasses import MISSING
from dataclasses import is_dataclass
from enum import Enum
from inspect import getargs
from inspect import isabstract
from inspect import isclass
from itertools import product
from pathlib import Path
from typing import Any
from typing import ForwardRef
from typing import Literal
from typing import get_args
from typing import get_origin

from dataconf.annotations import _DICT_ORIGINS
from dataconf.annotations import _VALUE_CLASSES
from dataconf.annotations import NoneType
from dataconf.annotations import _constructor_args
from dataconf.annotations import _dataclass_children
from dataconf.annotations import _has_type_field
from dataconf.annotations import _is_named
from dataconf.annotations import _kinds
from dataconf.annotations import _unwrap_type
from dataconf.annotations import is_optional
from dataconf.annotations import is_union
from dataconf.exceptions import AmbiguousSubclassException
from dataconf.exceptions import MalformedConfigException
from dataconf.exceptions import MissingTypeException
from dataconf.exceptions import ParseException
from dataconf.exceptions import TypeConfigException
from dataconf.exceptions import UnexpectedKeysException
from dataconf.exceptions import path_to_str
from dataconf.trees import _default_tree
from dataconf.trees import _Instance
from dataconf.trees import _one_spelling
from dataconf.values import _READERS
from dataconf.values import __parse_bool
from dataconf.values import __parse_type
from dataconf.values import _given_type
from dataconf.values import _parse_enum
from dataconf.values import _parse_literal
from dataconf.values import _parse_number
from dataconf.values import _parse_written

# What the load says when a type does not take a value, and another may.
_REFUSALS = (
    TypeConfigException,
    MalformedConfigException,
    UnexpectedKeysException,
    ParseException,
)


_UNREAD = ", and dataconf does not read this type from text"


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
        # § n5qb359q3.c@3050d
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
    # § one gj88bxsaa.d@3tyhx
    return __parse_type(value, clazz, path, False)


def _absent_section(owners: tuple[type, ...], name: str, clazz: type, path: str) -> Any:
    """Build the dataclass that the last owner requires under the absent name."""
    if isabstract(clazz):
        # § g7fzegeny.b@b4whr
        raise TypeConfigException(
            f"abstract type {clazz} cannot be built at {path_to_str(f'{path}.{name}')}"
        )
    refusal = f'expected type {owners[-1]} at {path_to_str(path)}, no field "{name}" found and {clazz} cannot be implicitly created'
    if clazz in owners:
        # § dmv805kg4.g@9q0q9
        raise MalformedConfigException(f"{refusal}, since it requires itself")
    # § dmv805kg4.c@78tf8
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


# silcrow:technical
def __parse(value: any, clazz: type, path: str, strict: bool, ignore_unexpected: bool):
    # § one wk8bykfnm@a0zyc
    clazz = _unwrap_type(clazz)

    if isinstance(clazz, (str, ForwardRef)):
        # § knmj28401.a@14xh1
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
            # § x1frjcha0.b@fwvc1
            value = dict(value)
        elif code and set(getargs(code).args[1:]) == set(value):
            # § x1frjcha0@12zrg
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
        # § s0phjzxr2.c@fvhgy
        parsed = __parse_bool(value)
        if parsed is not None:
            return parsed
        return __parse_type(value, clazz, path, False)

    if clazz in (int, float):
        return _parse_number(value, clazz, path, strict)

    if clazz is str:
        return __parse_type(value, clazz, path, isinstance(value, str))

    # § one hbvzby4d3@q7xw3
    if clazz is Any:
        return _plain(value)

    if isclass(clazz) and issubclass(clazz, Enum):
        return _parse_enum(value, clazz, path, strict)

    if isclass(clazz) and issubclass(clazz, Path):
        # § jtrwqnx3s.a@5e3fj
        if isinstance(value, (str, Path)):
            return clazz(value)
        return __parse_type(value, clazz, path, False)

    if get_origin(clazz) is (Literal):
        return _parse_literal(value, args, path, strict)

    if clazz in _READERS:
        return _parse_written(value, clazz, path)

    if not isclass(clazz):
        # § bzb4axdr8@a2m1z
        return __parse_type(value, clazz, path, False, _UNREAD)
    return _parse_interface(value, clazz, path, strict, ignore_unexpected)


def _copy_instance(
    value: _Instance, own: type, path: str, strict: bool, ignore_unexpected: bool
):
    # § x1frjcha0.a@6j9bk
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
    # § one g7fzegeny.a@trc7c
    if not isinstance(value, dict):
        return __parse_type(value, clazz, path, False)
    if isabstract(clazz):
        # § g7fzegeny.b@psdg8
        raise TypeConfigException(
            f"abstract type {clazz} cannot be built at {path_to_str(path)}"
        )

    fs = {}
    given = []
    constructor_args = list(_constructor_args(clazz))
    value = _one_spelling(value, [f.name for f, _ in constructor_args], path)

    # § one gvq8v43gc.e@a18nq
    name = None if _has_type_field(clazz) else value.get("_type")
    # § one gvq8v43gc.c@mvazy
    if name not in (None, "") and not _is_named(clazz, name):
        # § one gvq8v43gc.d@fvmvp, n5qb359q3.a@rd5f3
        raise TypeConfigException(
            f"expected type {clazz} at {path_to_str(path)}, and '_type' names {name!r}"
        )

    for f, ftype in constructor_args:
        # § one ky5cfc0qb.d@4rg59
        fpath = f"{path}.{f.name}"
        # § one dmv805kg4@k3nsr
        if f.name in value:
            # § one hxnwcjcys@r96zs, dmv805kg4.f@j6dxz
            val = value[f.name]
        elif f._field_type is dataclasses._FIELD_INITVAR and f.default is not MISSING:
            # § hje7mp07j.b@eqxys
            continue
        elif f.default_factory is not MISSING or f.default is not MISSING:
            # § dmv805kg4.a@r9gde
            val = _default_tree(
                f.default_factory() if f.default is MISSING else f.default
            )

        elif isinstance(ftype, (str, ForwardRef)):
            # Refused below: the type would say whether the field may be absent.
            val = None

        elif is_optional(ftype):
            # Optional not found
            # § dmv805kg4.b@xjwrc
            fs[f.name] = None
            continue

        elif is_dataclass(ftype):
            fs[f.name] = _absent_section((clazz,), f.name, ftype, path)
            continue

        else:
            # § dmv805kg4.e@mwd8f
            raise MalformedConfigException(
                f'expected type {clazz} at {path_to_str(path)}, no field "{f.name}" found'
            )

        # A tree would otherwise be read once per candidate class at each of its levels.
        # § one hy1a8pc0m.b@m1ec5
        given.append((f.name, val, ftype, fpath))

    # § hy1a8pc0m@x4q3e
    known = {"_type", *(f.name for f, _ in constructor_args)}
    # § one hy1a8pc0m.c@hgdhx
    unexpected_keys = [str(k) for k in value if k not in known]
    # § one hy1a8pc0m.a@xqhgy
    if unexpected_keys and not ignore_unexpected:
        # § n5qb359q3.d@d6hs6
        raise UnexpectedKeysException(
            f'unexpected key(s) "{", ".join(unexpected_keys)}" detected for type {clazz} at {path_to_str(path)}'
        )
    # § end hy1a8pc0m

    # A kind declared after the children rules the class out before they are read.
    # § one hy1a8pc0m.d@0xzys
    given.sort(key=lambda field: isinstance(field[1], (dict, list, tuple)))
    for name, val, ftype, fpath in given:
        # § one ky5cfc0qb@g7e0c
        fs[name] = __parse(val, ftype, fpath, strict, ignore_unexpected)

    # § one g7fzegeny@da6gj
    return clazz(**fs)


def _parse_list(
    value: Any, args: tuple, path: str, strict: bool, ignore_unexpected: bool
):
    # § one c3y22kjv3@n7n9c
    if len(args) != 1 and _is_collection(value):
        # § n5qb359q3.f@an2yh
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
    # § one c3y22kjv3@2at7b
    if clazz in (tuple, typing.Tuple) and _is_collection(value):  # noqa: UP006
        # § n5qb359q3.f@ab7xc
        raise MissingTypeException(
            f"expected tuple with type information at {path_to_str(path)}: Tuple[?]"
        )

    seq = _sequence_from(value, path, tuple)
    has_ellipsis = args[-1:] == (Ellipsis,)
    if has_ellipsis and len(args) != 2:
        # § n5qb359q3.f@67cz1
        raise MissingTypeException(
            f"expected one type since ellipsis is used at {path_to_str(path)}: Tuple[?, ...]"
        )
    # § ey2zmpjbj@vdfr0
    # § one ey2zmpjbj.a@rpg6n
    _args = args if not has_ellipsis else [args[0]] * len(seq)
    # § one ey2zmpjbj.b@b8km0
    if len(seq) != len(_args):
        # § n5qb359q3.c@tjhfz
        raise MalformedConfigException(
            f"expected {len(_args)} values for tuple at {path_to_str(path)}, got {len(seq)}"
        )
    # § one c3y22kjv3.a@h346j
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
    # § one jx2wqqx3h.a@0e5ge
    if not isinstance(value, dict):
        if value is None:
            # § n5qb359q3.c@n8mm6
            raise MalformedConfigException(
                f"expected dict at {path_to_str(path)} but received None"
            )
        return __parse_type(value, clazz, path, False)
    # § one c3y22kjv3@9ctp0
    if len(args) != 2:
        # § n5qb359q3.f@ybcr8
        raise MissingTypeException(
            f"expected dict with type information at {path_to_str(path)}: Dict[?, ?]"
        )
    key_type, parse_candidate = args
    parsed = {}
    for k, v in value.items():
        # A source has text keys alone, so a number is always spelled as text.
        # § one jx2wqqx3h.b@gctd1
        key = __parse(k, key_type, f"key {k!r} of {path_to_str(path)}", False, False)
        if key in parsed:
            # § one jx2wqqx3h.c@wt4xa, n5qb359q3.h@xsmsx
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
    # § one q7872nfx3.d@8x1cv
    for ignore_flag in ignore_flags:
        failures = []
        # § one q7872nfx3@b02xk
        for parse_candidate in candidates:
            # § one q7872nfx3.c@cffqa
            if parse_candidate is bool and str in members and isinstance(value, str):
                continue
            # § one svmphfmwn.a@b2abd, jkkcpx44y@5epvx
            try:
                return __parse(value, parse_candidate, path, strict, ignore_flag)
            except _REFUSALS as e:
                # § q7872nfx3.g@y49cs
                failures += [str(e)]

    if has_none and value is None:
        # § q7872nfx3.b@q3tkb
        return None

    expected = f"expected one of {', '.join(map(str, args))}"
    wrong_type = f" at {path_to_str(path)}, got {_given_type(value)}"
    # § q7872nfx3.f@wz31w
    reasons = [f for f in failures if not f.endswith(wrong_type)]
    if reasons and value is not None:
        listed = "\n- ".join(reasons)
        # § one n5qb359q3.b@ryz0q
        raise TypeConfigException(
            f"{expected} at {path_to_str(path)}, failed members:\n- {listed}"
        )
    # § end q7872nfx3.f

    # § one q7872nfx3.e@8wkc0
    raise TypeConfigException(f"{expected}{wrong_type}")


def _is_held(value: Any, clazz: type) -> bool:
    """Whether the value already is an instance of a class that no text spells."""
    # § bca5y78ez.a@343rp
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
        # § bca5y78ez.c@3ghgj
        return __parse_type(
            value, clazz, path, False, ": declare `Any` to take any value"
        )
    levels = _dataclass_children(clazz)
    # § one cw5wwagxy.f@vykmh
    if not isinstance(value, dict):
        # § one bca5y78ez.b@abn30
        hint = "" if any(levels) else _UNREAD
        return __parse_type(value, clazz, path, False, hint)
    subtype = value.get("_type", None)
    # § one gvq8v43gc.c@03b77
    if subtype is not None and subtype != "":
        # § gvq8v43gc@81rke
        levels = [[c for c in level if _is_named(c, subtype)] for level in levels]
        if not any(levels):
            # § gvq8v43gc.b@emad7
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
        # § one n5qb359q3.e@fft46
        raise AmbiguousSubclassException(
            f"""multiple subtypes of {clazz} matched at {path_to_str(path)}, use '_type' to disambiguate:\n- {matching_classes}"""
        )

    # no need to check length; false if empty
    if child_failures:
        # § cw5wwagxy.c@9v250
        failures = "\n- ".join(map(str, child_failures.values()))
        # § one n5qb359q3.b@4mxma
        raise TypeConfigException(
            f"expected type {clazz} at {path_to_str(path)}, failed subclasses:\n- {failures}"
        )

    # § one n5qb359q3@82fz9
    return __parse_type(value, clazz, path, False, _UNREAD)
