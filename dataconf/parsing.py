"""From a config tree to the declared type."""

import copy
import dataclasses
import typing
from collections.abc import Iterable
from collections.abc import Sequence
from dataclasses import MISSING
from dataclasses import is_dataclass
from enum import Enum
from inspect import getargs
from inspect import isabstract
from inspect import isclass
from itertools import chain
from itertools import product
from pathlib import Path
from typing import Any
from typing import ForwardRef
from typing import Literal
from typing import NamedTuple
from typing import get_args
from typing import get_origin

from dataconf.annotations import _DICT_ORIGINS
from dataconf.annotations import _VALUE_CLASSES
from dataconf.annotations import NoneType
from dataconf.annotations import _constructor_args
from dataconf.annotations import _dataclass_children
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


# The mistakes that one refusal may list. An exception that the class made itself, even
# from one of these, reaches the caller as it was raised.
_MISTAKES = (*_REFUSALS, AmbiguousSubclassException, MissingTypeException)


# A person corrects the first ones, and a long list may repeat one of them for each item.
_MOST_MISTAKES = 100


def _listed(mistakes: Iterable[str]) -> str:
    return "\n- ".join(text.replace("\n", "\n  ") for text in mistakes)


class _Several(Exception):
    """Several mistakes of one value, in the order in which the load met them."""

    def __init__(self, mistakes: list[Exception]) -> None:
        super().__init__(mistakes)
        self.mistakes = mistakes

    def as_one(self) -> Exception:
        # § hbq9eyf6r.a@hm23c
        return type(self.mistakes[0])(
            f"several mistakes:\n- {_listed(map(str, self.mistakes))}"
        )


def _reasons(e: Exception) -> list[str]:
    """Why a candidate does not take a value, where the next one may."""
    mistakes = e.mistakes if isinstance(e, _Several) else [e]
    if not isinstance(mistakes[0], _REFUSALS):
        raise e
    return [str(mistake) for mistake in mistakes]


class _Load(NamedTuple):
    strict: bool
    ignore_unexpected: bool
    first_only: bool
    # Kept for one load: a name that an annotation could not find may exist at the next
    # one, and a cache of the module would keep the classes of the caller alive.
    fields: dict[int, tuple[type, list]]
    # One item for each mistake of the load, whatever the value that holds it.
    met: list[None]

    def fields_of(self, clazz: type) -> list:
        # A metaclass may compare its classes, or leave them without a hash. Holding the
        # class keeps its id from being given to another one.
        if id(clazz) not in self.fields:
            self.fields[id(clazz)] = clazz, list(_constructor_args(clazz))
        return self.fields[id(clazz)][1]

    def to_first(self) -> "_Load":
        """The load that leaves a value at its first mistake."""
        return self if self.first_only else self._replace(first_only=True)

    def passes(self, several: bool) -> "list[_Load]":
        """The loads that try the candidates for a value, one after the other."""
        if not several:
            return [self]
        # § one hbq9eyf6r.b@q2jrj
        last = self.to_first()
        if not self.ignore_unexpected:
            return [last]
        return [last._replace(ignore_unexpected=False), last]


class _Parts:
    """Reads each part of a value in a `with`, and refuses their mistakes together."""

    def __init__(self, load: _Load) -> None:
        self.load = load
        self.mistakes = []

    def __enter__(self) -> None:
        self.met_before = len(self.load.met)

    def __exit__(self, _kind, e: BaseException | None, _traceback) -> bool:
        if isinstance(e, _Several):
            self.mistakes += e.mistakes
        elif type(e) in _MISTAKES and not self.load.first_only:
            self.mistakes.append(e)
            # The refusal of an optional section only carries the mistakes met in it.
            if len(self.load.met) == self.met_before:
                self._count()
        # § one hbq9eyf6r.d@vtds2
        if self.mistakes and len(self.load.met) >= _MOST_MISTAKES:
            self.end()
        # § one hbq9eyf6r.c@m3j51, jkkcpx44y.a@98m3d
        return bool(self.mistakes) and isinstance(e, (Exception, SystemExit))

    def _count(self) -> None:
        # § hbq9eyf6r.d@pxqkg
        self.load.met.append(None)
        if len(self.load.met) == _MOST_MISTAKES:
            text = f"more may follow, the load stops after {_MOST_MISTAKES} mistakes"
            self.mistakes.append(TypeConfigException(text))

    def end(self) -> None:
        # § hbq9eyf6r@4x107
        if len(self.mistakes) > 1:
            raise _Several(self.mistakes)
        if self.mistakes:
            raise self.mistakes[0]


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


def _absent_section(
    owners: tuple[type, ...], name: str, clazz: type, path: str, load: _Load
) -> Any:
    """Build the dataclass that the last owner requires under the absent name."""
    if isabstract(clazz):
        # § g7fzegeny.b@98wsq
        raise TypeConfigException(
            f"abstract type {clazz} cannot be built at {path_to_str(f'{path}.{name}')}"
        )
    refusal = f'expected type {owners[-1]} at {path_to_str(path)}, no field "{name}" found and {clazz} cannot be implicitly created'
    if clazz in owners:
        # § dmv805kg4.g@z8mn2
        raise MalformedConfigException(f"{refusal}, since it requires itself")
    # § dmv805kg4.c@mfwta
    args = {}
    for f, ftype in load.fields_of(clazz):
        if f.default is not MISSING or f.default_factory is not MISSING:
            continue
        if is_optional(ftype):
            args[f.name] = None
        elif is_dataclass(ftype):
            args[f.name] = _absent_section(
                (*owners, clazz), f.name, ftype, f"{path}.{name}", load
            )
        else:
            # § one dmv805kg4.d@jtg1v, n5qb359q3.c@g2nb2
            raise MalformedConfigException(refusal)
    return clazz(**args)


# silcrow:technical
def __parse(value: any, clazz: type, path: str, load: _Load):
    # § one wk8bykfnm@dh93e
    clazz = _unwrap_type(clazz)

    if isinstance(clazz, (str, ForwardRef)):
        # § knmj28401.a@hc2fc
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
            # § x1frjcha0.b@h70y1
            value = dict(value)
        elif code and set(getargs(code).args[1:]) == set(value):
            # § x1frjcha0@njnyq
            clazz = own
        else:
            return _copy_instance(value, own, path, load)

    if is_dataclass(clazz):
        return _parse_dataclass(value, clazz, path, load)

    origin = get_origin(clazz)
    args = get_args(clazz)

    if clazz is list or origin is list:
        return _parse_list(value, args, path, load)

    if clazz is tuple or origin is tuple:
        return _parse_tuple(value, clazz, args, path, load)

    if clazz in _DICT_ORIGINS or origin in _DICT_ORIGINS:
        return _parse_mapping(value, clazz, args, path, load)

    if is_union(origin):
        return _parse_union(value, clazz, args, path, load)

    if clazz is bool:
        # § s0phjzxr2.c@3vesm
        parsed = __parse_bool(value)
        if parsed is not None:
            return parsed
        return __parse_type(value, clazz, path, False)

    if clazz in (int, float):
        return _parse_number(value, clazz, path, load.strict)

    if clazz is str:
        return __parse_type(value, clazz, path, isinstance(value, str))

    # § one hbvzby4d3@fcfmr
    if clazz is Any:
        return _plain(value)

    if isclass(clazz) and issubclass(clazz, Enum):
        return _parse_enum(value, clazz, path, load.strict)

    if isclass(clazz) and issubclass(clazz, Path):
        # § jtrwqnx3s.a@aq3sz
        if isinstance(value, (str, Path)):
            return clazz(value)
        return __parse_type(value, clazz, path, False)

    if get_origin(clazz) is (Literal):
        return _parse_literal(value, args, path, load.strict)

    if clazz in _READERS:
        return _parse_written(value, clazz, path)

    if not isclass(clazz):
        # § bzb4axdr8@fjet7
        return __parse_type(value, clazz, path, False, _UNREAD)
    return _parse_interface(value, clazz, path, load)


def _copy_instance(value: _Instance, own: type, path: str, load: _Load):
    # § x1frjcha0.a@sx7jm
    kept = copy.deepcopy(value.of)
    parts = _Parts(load)
    for f, ftype in load.fields_of(own):
        if f.name in value:
            fpath = f"{path}.{f.name}"
            with parts:
                item = __parse(value[f.name], ftype, fpath, load)
                object.__setattr__(kept, f.name, item)
    parts.end()
    return kept


def _parse_dataclass(value: Any, clazz: type, path: str, load: _Load):
    # § one g7fzegeny.a@102vb
    if not isinstance(value, dict):
        return __parse_type(value, clazz, path, False)
    if isabstract(clazz):
        # § g7fzegeny.b@1vqx8
        raise TypeConfigException(
            f"abstract type {clazz} cannot be built at {path_to_str(path)}"
        )

    fs = {}
    given = []
    parts = _Parts(load)
    constructor_args = load.fields_of(clazz)
    # § one hbq9eyf6r.e@zsyns
    value = _one_spelling(value, [f.name for f, _ in constructor_args], path)

    # § one gvq8v43gc.e@s0wqm
    is_data = any(f.name == "_type" for f, _ in constructor_args)
    name = None if is_data else value.get("_type")
    # § one gvq8v43gc.c@06fpb
    if name not in (None, "") and not _is_named(clazz, name):
        # § one gvq8v43gc.d@2v9xf, n5qb359q3.a@7jfdb
        raise TypeConfigException(
            f"expected type {clazz} at {path_to_str(path)}, and '_type' names {name!r}"
        )

    for f, ftype in constructor_args:
        with parts:
            # § one ky5cfc0qb.d@pbvx3
            fpath = f"{path}.{f.name}"
            # § one dmv805kg4@c0vj2
            if f.name in value:
                # § one hxnwcjcys@q282t, dmv805kg4.f@hgkts
                val = value[f.name]
            elif (
                f._field_type is dataclasses._FIELD_INITVAR and f.default is not MISSING
            ):
                # § hje7mp07j.b@vn9rw
                continue
            elif f.default_factory is not MISSING or f.default is not MISSING:
                # § dmv805kg4.a@fg7dr
                val = _default_tree(
                    f.default_factory() if f.default is MISSING else f.default
                )

            elif isinstance(ftype, (str, ForwardRef)):
                # Refused below: the type would say whether the field may be absent.
                val = None

            elif is_optional(ftype):
                # Optional not found
                # § dmv805kg4.b@rvrka
                fs[f.name] = None
                continue

            elif is_dataclass(ftype):
                fs[f.name] = _absent_section((clazz,), f.name, ftype, path, load)
                continue

            else:
                # § dmv805kg4.e@4epta
                raise MalformedConfigException(
                    f'expected type {clazz} at {path_to_str(path)}, no field "{f.name}" found'
                )

            # A tree would otherwise be read once per candidate class at each of its levels.
            # § one hy1a8pc0m.b@92pcm
            given.append((f.name, val, ftype, fpath))

    # § hy1a8pc0m@bxm6n
    known = {"_type", *(f.name for f, _ in constructor_args)}
    # § one hy1a8pc0m.c@fv5ye
    unexpected_keys = [str(k) for k in value if k not in known]
    # § one hy1a8pc0m.a@fm7mz
    if unexpected_keys and not load.ignore_unexpected:
        # § n5qb359q3.d@refc5
        with parts:
            raise UnexpectedKeysException(
                f'unexpected key(s) "{", ".join(unexpected_keys)}" detected for type {clazz} at {path_to_str(path)}'
            )
    # § end hy1a8pc0m

    # A kind declared after the children rules the class out before they are read.
    # § one hy1a8pc0m.d@nh338
    given.sort(key=lambda field: isinstance(field[1], (dict, list, tuple)))
    for name, val, ftype, fpath in given:
        # The defaults of a class that holds itself have no end.
        # § one hbq9eyf6r.f@10jh4
        reading = load if name in value else load.to_first()
        # § one ky5cfc0qb@rvxa1
        with parts:
            fs[name] = __parse(val, ftype, fpath, reading)
    parts.end()

    # § one g7fzegeny@nr3dm
    return clazz(**fs)


def _parse_list(value: Any, args: tuple, path: str, load: _Load):
    # § one c3y22kjv3@rf2z1
    if len(args) != 1 and _is_collection(value):
        # § n5qb359q3.f@g0zea
        raise MissingTypeException(
            f"expected list with type information at {path_to_str(path)}: List[?]"
        )

    # § one c3y22kjv3.a@x28pr, rmpjdhqng.b@b0a9x
    items = []
    parts = _Parts(load)
    for i, v in enumerate(_sequence_from(value, path, list)):
        # § one ky5cfc0qb.e@48w5w
        with parts:
            items.append(__parse(v, args[0], f"{path}[{i}]", load))
    parts.end()
    return items


def _parse_tuple(
    value: Any,
    clazz: type,
    args: tuple,
    path: str,
    load: _Load,
):
    # typing.Tuple has the origin and the arguments of tuple[()].
    # § one c3y22kjv3@gh2w2
    if clazz in (tuple, typing.Tuple) and _is_collection(value):  # noqa: UP006
        # § n5qb359q3.f@nxdqf
        raise MissingTypeException(
            f"expected tuple with type information at {path_to_str(path)}: Tuple[?]"
        )

    seq = _sequence_from(value, path, tuple)
    has_ellipsis = args[-1:] == (Ellipsis,)
    if has_ellipsis and len(args) != 2:
        # § n5qb359q3.f@hcp1z
        raise MissingTypeException(
            f"expected one type since ellipsis is used at {path_to_str(path)}: Tuple[?, ...]"
        )
    # § ey2zmpjbj@4zghb
    # § one ey2zmpjbj.a@r7tdw
    _args = args if not has_ellipsis else [args[0]] * len(seq)
    # § one ey2zmpjbj.b@dgbxf
    if len(seq) != len(_args):
        # § one n5qb359q3.c@hrvnd, hbq9eyf6r.e@aeyhr
        raise MalformedConfigException(
            f"expected {len(_args)} values for tuple at {path_to_str(path)}, got {len(seq)}"
        )
    # § one c3y22kjv3.a@wrk8b
    items = []
    parts = _Parts(load)
    for i, (v, arg) in enumerate(zip(seq, _args)):
        # § one ky5cfc0qb.e@afjda
        with parts:
            items.append(__parse(v, arg, f"{path}[{i}]", load))
    parts.end()
    return tuple(items)


def _parse_mapping(
    value: Any,
    clazz: type,
    args: tuple,
    path: str,
    load: _Load,
):
    # § jx2wqqx3h@xbe3y
    # § one jx2wqqx3h.a@38x76
    if not isinstance(value, dict):
        if value is None:
            # § n5qb359q3.c@skvg4
            raise MalformedConfigException(
                f"expected dict at {path_to_str(path)} but received None"
            )
        return __parse_type(value, clazz, path, False)
    # § one c3y22kjv3@rdehj
    if len(args) != 2:
        # § n5qb359q3.f@z46ya
        raise MissingTypeException(
            f"expected dict with type information at {path_to_str(path)}: Dict[?, ?]"
        )
    key_type, parse_candidate = args
    # A source has text keys alone, so a number is always spelled as text.
    key_load = load._replace(strict=False, ignore_unexpected=False)
    parsed = {}
    parts = _Parts(load)
    for k, v in value.items():
        key = k
        with parts:
            # § one jx2wqqx3h.b@43cwt
            key = __parse(k, key_type, f"key {k!r} of {path_to_str(path)}", key_load)
            if key in parsed:
                # § one jx2wqqx3h.c@avqtw, n5qb359q3.h@2ep93
                raise ParseException(
                    f"the key {k!r} equals another key once read as {key_type} at {path_to_str(path)}"
                )
        # A later key may equal this one, whether the value is refused or not.
        parsed[key] = None
        with parts:
            # § one c3y22kjv3.a@31ask, rmpjdhqng.b@24kve
            parsed[key] = __parse(
                v,
                parse_candidate,
                # § one ky5cfc0qb.d@tjzds
                f"{path}.{k}",
                load,
            )
    parts.end()
    return parsed


def _parse_union(
    value: Any,
    clazz: type,
    args: tuple,
    path: str,
    load: _Load,
):
    # Optional = Union[T, NoneType]
    members = _kinds(clazz)
    has_none = NoneType in members
    candidates = [m for m in members if m is not NoneType]

    # § one q7872nfx3.d@1145g
    for trial in load.passes(len(candidates) > 1):
        failures = []
        # § one q7872nfx3@9j2x1
        for parse_candidate in candidates:
            # § one q7872nfx3.c@hj4cf
            if parse_candidate is bool and str in members and isinstance(value, str):
                continue
            # § one svmphfmwn.a@vtdzr, jkkcpx44y@7akyf
            try:
                return __parse(value, parse_candidate, path, trial)
            except (*_REFUSALS, _Several) as e:
                # § q7872nfx3.g@r5qnh
                failures += _reasons(e)

    if has_none and value is None:
        # § q7872nfx3.b@z7axp
        return None

    expected = f"expected one of {', '.join(map(str, args))}"
    wrong_type = f" at {path_to_str(path)}, got {_given_type(value)}"
    # § q7872nfx3.f@t9wcj
    reasons = [f for f in failures if not f.endswith(wrong_type)]
    if reasons and value is not None:
        # § one n5qb359q3.b@rtj5z
        raise TypeConfigException(
            f"{expected} at {path_to_str(path)}, failed members:\n- {_listed(reasons)}"
        )
    # § end q7872nfx3.f

    # § one q7872nfx3.e@a73x9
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


def _parse_interface(value: Any, clazz: type, path: str, load: _Load):
    # § one bca5y78ez@8mdd6
    if _is_held(value, clazz):
        return value
    if clazz is object:
        # § bca5y78ez.c@ta4jq
        return __parse_type(
            value, clazz, path, False, ": declare `Any` to take any value"
        )
    levels = _dataclass_children(clazz)
    # § one cw5wwagxy.f@st1wz
    if not isinstance(value, dict):
        # § one bca5y78ez.b@xg8j0
        hint = "" if any(levels) else _UNREAD
        return __parse_type(value, clazz, path, False, hint)
    subtype = value.get("_type", None)
    # § one gvq8v43gc.c@v0d69
    if subtype is not None and subtype != "":
        # § gvq8v43gc@38504
        levels = [[c for c in level if _is_named(c, subtype)] for level in levels]
        if not any(levels):
            # § gvq8v43gc.b@593xj
            raise TypeConfigException(
                f"expected type {clazz} at {path_to_str(path)}, no subclass is named {subtype!r}"
            )

    passes = load.passes(sum(map(len, levels)) > 1)
    child_failures = {}
    child_successes = []
    # § one cw5wwagxy.b@rnfg6
    for trial, level in product(passes, levels):
        # § one cw5wwagxy@d3jwd
        for child_clazz in level:
            # § one cw5wwagxy.d@da976, svmphfmwn.a@32863, jkkcpx44y@3jf7h
            try:
                child_successes.append(
                    (
                        child_clazz,
                        __parse(value, child_clazz, path, trial),
                    )
                )
            except (*_REFUSALS, _Several) as e:
                child_failures[child_clazz] = _reasons(e)
        # § one cw5wwagxy.e@k95m8
        if child_successes:
            break

    if len(child_successes) == 1:
        # § cw5wwagxy@b7x96
        return child_successes[0][1]
    elif len(child_successes) > 1:
        # § svmphfmwn@k9n4z
        matching_classes = "\n- ".join(x[0].__name__ for x in child_successes)
        # § one n5qb359q3.e@dtqkr
        raise AmbiguousSubclassException(
            f"""multiple subtypes of {clazz} matched at {path_to_str(path)}, use '_type' to disambiguate:\n- {matching_classes}"""
        )

    # no need to check length; false if empty
    if child_failures:
        # § cw5wwagxy.c@5yn7k
        failures = _listed(chain(*child_failures.values()))
        # § one n5qb359q3.b@ebxyx
        raise TypeConfigException(
            f"expected type {clazz} at {path_to_str(path)}, failed subclasses:\n- {failures}"
        )

    # § one n5qb359q3@d4c5a
    return __parse_type(value, clazz, path, False, _UNREAD)
