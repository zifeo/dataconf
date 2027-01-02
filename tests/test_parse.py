import copy
import logging
import math
import os
import re
import sys
import threading
import typing
from abc import ABC
from abc import abstractmethod
from argparse import Namespace
from collections.abc import Callable
from collections.abc import Hashable
from collections.abc import Mapping
from collections.abc import MutableMapping
from collections.abc import Sequence
from dataclasses import InitVar
from dataclasses import dataclass
from dataclasses import field
from dataclasses import make_dataclass
from datetime import UTC
from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from decimal import Decimal
from enum import Enum
from enum import IntEnum
from pathlib import Path
from types import ModuleType
from typing import Annotated
from typing import Any
from typing import Final
from typing import Literal
from typing import NamedTuple
from typing import NewType
from typing import Protocol
from typing import Union
from uuid import UUID

import pytest
from dateutil.relativedelta import relativedelta
from pytest_httpserver import HTTPServer

import dataconf
from dataconf import load
from dataconf import loads
from dataconf import multi
from dataconf.exceptions import AmbiguousSubclassException
from dataconf.exceptions import MalformedConfigException
from dataconf.exceptions import MissingTypeException
from dataconf.exceptions import ParseException
from dataconf.exceptions import TypeConfigException
from dataconf.exceptions import UnexpectedKeysException
from dataconf.main import file
from dataconf.main import url
from tests.conftest import file_handler

PARENT_DIR = os.path.normpath(
    os.path.dirname(os.path.realpath(__file__)) + os.sep + os.pardir
)


class InputType:
    pass


@dataclass(init=True, repr=True)
class StringImpl(InputType):
    name: str
    age: str

    def test_method(self):
        return f"{self.name} is {self.age} years old."

    def test_complex(self):
        return int(self.age) * 3


@dataclass(init=True, repr=True)
class IntImpl(InputType):
    area_code: int
    phone_num: str

    def test_method(self):
        return f"The area code for {self.phone_num} is {self.area_code!s}"

    def test_complex(self):
        return self.area_code - 10


class AmbigImplBase:
    pass


@dataclass(init=True, repr=True)
class AmbigImplOne(AmbigImplBase):
    bar: str


@dataclass(init=True, repr=True)
class AmbigImplTwo(AmbigImplBase):
    bar: str


@dataclass
class Twice:
    a: int
    left: "Twice | None" = field(default_factory=dict)
    right: "Twice | None" = field(default_factory=dict)


@dataclass
class Endless:
    a: int = 0
    left: "Endless | None" = field(
        default_factory=lambda: {"a": "x", "left": {}, "right": {}}
    )
    right: "Endless | None" = None


class TestParser:
    def test_simple(self) -> None:
        @dataclass
        class A:
            a: str

        conf = """
        a = test
        """
        assert loads(conf, A) == A(a="test")

    def test_relativedelta(self) -> None:
        @dataclass
        class A:
            a: relativedelta

        conf = """
        a = 2d
        """
        assert loads(conf, A) == A(a=relativedelta(days=2))

    def test_list(self) -> None:
        @dataclass
        class A:
            b: list[str]

        conf = """
        b = [
            test
        ]
        """
        assert loads(conf, A) == A(b=["test"])

        with pytest.raises(MalformedConfigException):
            loads("b = null", A)

    def test_tuple(self) -> None:
        @dataclass
        class A:
            b: tuple[str, timedelta]

        conf = """
        b = [
            test,
            P1D
        ]
        """
        assert loads(conf, A) == A(b=("test", timedelta(days=1)))
        with pytest.raises(MalformedConfigException):
            loads("b = null", A)

    def test_boolean(self) -> None:
        @dataclass
        class A:
            a: bool

        conf = """
        a = false
        """
        assert loads(conf, A) == A(a=False)

        conf = """
        a = "false"
        """
        assert loads(conf, A) == A(a=False)

    def test_bool_not_accepted_as_int(self) -> None:
        @dataclass
        class A:
            n: int

        with pytest.raises(TypeConfigException):
            loads("n = true", A)

        with pytest.raises(TypeConfigException):
            loads("n: true", A, loader=dataconf.YAML)

        with pytest.raises(TypeConfigException):
            dataconf.dict({"n": True}, A)

        with pytest.raises(TypeConfigException):
            dataconf.dict({"n": False}, A)

        assert loads("n = 1", A) == A(n=1)

    def test_bool_not_accepted_as_float(self) -> None:
        @dataclass
        class A:
            n: float

        with pytest.raises(TypeConfigException):
            loads("n = true", A)

        assert loads("n = 1", A) == A(n=1)
        assert loads("n = 1.5", A) == A(n=1.5)

    def test_bool_not_accepted_in_int_list(self) -> None:
        @dataclass
        class A:
            ns: list[int]

        with pytest.raises(TypeConfigException):
            loads("ns = [true, 2]", A)

    def test_dict(self) -> None:
        @dataclass
        class A:
            a: dict[str, str]

        conf = """
        a {
            b = test
        }
        """
        assert loads(conf, A) == A(a={"b": "test"})

    def test_nested(self) -> None:
        @dataclass
        class B:
            a: str

        @dataclass
        class A:
            b: B

        conf = """
        b {
            a = test
        }
        """
        assert loads(conf, A) == A(b=B(a="test"))

    def test_union(self) -> None:
        @dataclass
        class B:
            a: str

        @dataclass
        class A:
            b: B | str | int

        conf = """
        b {
            a = test
        }
        """
        assert loads(conf, A) == A(b=B(a="test"))

        conf = """
        b = test
        """
        assert loads(conf, A) == A(b="test")

        conf = """
        b = 1
        """
        assert loads(conf, A) == A(b=1)

        conf = """
        b = 1.1
        """
        with pytest.raises(TypeConfigException) as e:
            loads(conf, A)

        assert e.value.args[0] == (
            "expected one of <class 'tests.test_parse.TestParser.test_union.<locals>.B'>, <class 'str'>, <class 'int'> at .b, got <class 'float'>"
        )

    def test_optional(self) -> None:
        @dataclass
        class A:
            b: str | None = None

        conf = ""
        assert loads(conf, A) == A(b=None)

        conf = """
        b = test
        """
        assert loads(conf, A) == A(b="test")

    def test_str_enum(self) -> None:
        class Color(str, Enum):
            RED = "red"
            GREEN = "green"
            BLUE = "blue"

        @dataclass
        class A:
            b: Color

        conf_value = """
        b = red
        """
        assert loads(conf_value, A) == A(b=Color.RED)

    def test_strenum_class(self) -> None:
        from enum import StrEnum

        class Color(StrEnum):
            RED = "red"
            GREEN = "green"
            BLUE = "blue"

        @dataclass
        class A:
            b: Color

        conf_value = """
        b = red
        """
        assert loads(conf_value, A) == A(b=Color.RED)

    def test_enum(self) -> None:
        class Color(Enum):
            RED = 1
            GREEN = 2
            BLUE = 3

        @dataclass
        class A:
            b: Color

        conf_name = """
        b = RED
        """
        assert loads(conf_name, A) == A(b=Color.RED)

        conf_value = """
        b = 2
        """
        assert loads(conf_value, A) == A(b=Color.GREEN)

    def test_int_num(self) -> None:
        class IntColor(IntEnum):
            RED = 1
            GREEN = 2
            BLUE = 3

        @dataclass
        class A:
            b: IntColor

        conf_name = """
        b = RED
        """
        assert loads(conf_name, A) == A(b=IntColor.RED)

        conf_value = """
        b = 2
        """
        assert loads(conf_value, A) == A(b=IntColor.GREEN)

        with pytest.raises(TypeConfigException):
            loads("b = true", A)

    def test_path(self) -> None:
        @dataclass
        class P:
            p: Path

        conf_name = """
        p = /tmp/test.yaml
        """
        assert loads(conf_name, P) == P(p=Path("/tmp/test.yaml"))

    def test_datetime(self) -> None:
        @dataclass
        class A:
            b: datetime

        conf = """
        b = "1997-07-16T19:20:07+01:00"
        """
        assert loads(conf, A) == A(b=datetime(1997, 7, 16, 18, 20, 7, tzinfo=UTC))

    def test_bad_datetime(self) -> None:
        @dataclass
        class A:
            b: datetime

        conf = """
        b = "1997-07-16 19:20:0701:00"
        """
        with pytest.raises(ParseException):
            assert loads(conf, A)

    def test_duration(self) -> None:
        @dataclass
        class A:
            b: timedelta

        conf = """
        b = "P123DT4H5M6S"
        """
        assert loads(conf, A) == A(b=timedelta(days=123, hours=4, minutes=5, seconds=6))

    def test_bad_duration(self) -> None:
        @dataclass
        class A:
            b: timedelta

        conf = """
        b = "P123D4H5M6S"
        """
        with pytest.raises(ParseException):
            assert loads(conf, A)

    def test_unsupported_duration_with_year(self) -> None:
        @dataclass
        class A:
            b: timedelta

        conf = """
        b = "P1Y"
        """
        with pytest.raises(ParseException):
            assert loads(conf, A)

    def test_unsupported_duration_with_month(self) -> None:
        @dataclass
        class A:
            b: timedelta

        conf = """
        b = "P1M"
        """
        with pytest.raises(ParseException):
            assert loads(conf, A)

    def test_optional_with_default(self) -> None:
        @dataclass
        class A:
            b: str | None

        conf = ""
        assert loads(conf, A) == A(b=None)

        conf = """
        b = test
        """
        assert loads(conf, A) == A(b="test")

    def test_empty_list(self) -> None:
        @dataclass
        class A:
            b: list[str] = field(default_factory=list)

        conf = ""
        assert loads(conf, A) == A(b=[])

    def test_empty_tuple(self) -> None:
        @dataclass
        class A:
            b: tuple[str, ...] = field(default_factory=tuple)

        conf = ""
        assert loads(conf, A) == A(b=())

    def test_fixed_length_tuple(self) -> None:
        @dataclass
        class A:
            b: tuple[int, str, timedelta]

        conf = """
        {
            "b": [1, "2", "P1D"]
        }
        """
        assert loads(conf, A) == A(b=(1, "2", timedelta(days=1)))

    def test_fixed_length_mismatch(self) -> None:
        @dataclass
        class A:
            b: tuple[int, str, timedelta]

        conf = """
        {
            "b": [1, "2"]
        }
        """
        with pytest.raises(MalformedConfigException):
            loads(conf, A)

    def test_json(self) -> None:
        @dataclass
        class A:
            b: str

        conf = """
        {
            "b": "c"
        }
        """
        assert loads(conf, A) == A(b="c")

    def test_default_value(self) -> None:
        @dataclass
        class A:
            b: str = "c"

        assert loads("", A) == A(b="c")

    def test_default_implicit(self) -> None:
        @dataclass
        class NestedOpt:
            c: str | None
            a: str = "a"

        @dataclass
        class Implicit:
            n: NestedOpt

        assert loads("", Implicit) == Implicit(n=NestedOpt(c=None, a="a"))

        @dataclass
        class Nested:
            b: str
            a: str = "a"

        @dataclass
        class ExplicitRequired:
            n: Nested

        with pytest.raises(MalformedConfigException) as e:
            assert loads("", ExplicitRequired)

        assert (
            e.value.args[0]
            == "expected type <class 'tests.test_parse.TestParser.test_default_implicit.<locals>.ExplicitRequired'> at root, no field \"n\" found and <class 'tests.test_parse.TestParser.test_default_implicit.<locals>.Nested'> cannot be implicitly created"
        )

    def test_root_dict(self) -> None:
        conf = """
        b: c
        """
        assert loads(conf, dict[str, str]) == dict(b="c")

    def test_missing_type(self) -> None:
        with pytest.raises(MissingTypeException):
            loads("", dict)

        with pytest.raises(MissingTypeException):
            loads("", list)

        with pytest.raises(MissingTypeException):
            loads("", tuple)

    def test_missing_field(self) -> None:
        @dataclass
        class A:
            b: str

        conf = """
        {
            "typo": "c"
        }
        """
        with pytest.raises(MalformedConfigException):
            assert loads(conf, A) == A(b="c")

    def test_misformat(self) -> None:
        conf = """
        b {}
        c {
            f {
        }
        d {}
        }
        """

        @dataclass
        class Clazz:
            f: dict[str, str] = field(default_factory=dict)

        with pytest.raises(UnexpectedKeysException):
            loads(conf, dict[str, Clazz])

    def test_ignore_unexpected(self) -> None:
        conf = """
        a = "hello"
        b = "world"
        """

        @dataclass
        class A:
            a: str

        with pytest.raises(UnexpectedKeysException):
            loads(conf, A)

        assert loads(conf, A, ignore_unexpected=True) == A(a="hello")

    def test_complex_hocon(self) -> None:
        @dataclass
        class Conn:
            host: str
            port: int
            ssl: dict[str, str] | None = field(default_factory=dict)

        @dataclass
        class Base:
            data_root: str
            pipeline_name: str
            data_type: str
            production: bool
            conn: Conn | None = None
            data_split: dict[str, int] | None = None
            tfx_root: str | None = None
            metadata_root: str | None = None
            beam_args: list[str] | None = field(
                default_factory=lambda: [
                    "--direct_running_mode=multi_processing",
                    "--direct_num_workers=0",
                ]
            )

        conf = load(os.path.join(PARENT_DIR, "confs", "complex.hocon"), Base)

        assert conf == Base(
            data_root="/some/path/here",
            pipeline_name="Penguin-Config",
            data_type="tfrecord",
            production=True,
            conn=Conn(host="test.server.io", port=443),
        )

    def test_traits_string_impl(self) -> None:
        @dataclass
        class Base:
            location: str
            input_source: InputType

        str_conf = """
        {
            location: Europe
            input_source {
                name: Thailand
                age: "12"
            }
        }
        """

        conf = loads(str_conf, Base)
        assert conf == Base(
            location="Europe",
            input_source=StringImpl(name="Thailand", age="12"),
        )
        assert conf.input_source.test_method() == "Thailand is 12 years old."
        assert conf.input_source.test_complex() == 36

    def test_traits_int_impl(self) -> None:
        @dataclass
        class Base:
            location: str
            input_source: InputType

        str_conf = """
        {
            location: Europe
            input_source {
                area_code: 94
                phone_num: "1234567"
            }
        }
        """

        conf = loads(str_conf, Base)
        assert conf == Base(
            location="Europe",
            input_source=IntImpl(area_code=94, phone_num="1234567"),
        )
        assert conf.input_source.test_method() == "The area code for 1234567 is 94"
        assert conf.input_source.test_complex() == 84

    def test_traits_failure(self) -> None:
        @dataclass
        class Base:
            location: str
            input_source: InputType

        str_conf = """
        {
            location: Europe
            input_source {
                name: Thailand
                age: "12"
                city: Paris
            }
        }
        """

        with pytest.raises(TypeConfigException) as e:
            loads(str_conf, Base)

        assert e.value.args[0] == (
            "expected type <class 'tests.test_parse.InputType'> at .input_source, failed subclasses:\n"
            "- expected type <class 'tests.test_parse.IntImpl'> at .input_source, no field \"area_code\" found\n"
            "- unexpected key(s) \"city\" detected for type <class 'tests.test_parse.StringImpl'> at .input_source"
        )

    def test_traits_ambiguous(self) -> None:
        @dataclass
        class Base:
            a: str
            foo: AmbigImplBase

        str_conf = """
        {
            a: Europe
            foo {
                bar: Baz
            }
        }
        """
        with pytest.raises(AmbiguousSubclassException) as e:
            loads(str_conf, Base)

        assert e.value.args[0] == (
            "multiple subtypes of <class 'tests.test_parse.AmbigImplBase'> matched at .foo, use '_type' to disambiguate:\n"
            "- AmbigImplOne\n"
            "- AmbigImplTwo"
        )

        unambig_str_conf = """
        {
            a: Europe
            foo {
                _type: AmbigImplTwo
                bar: Baz
            }
        }
        """
        conf = loads(unambig_str_conf, Base)
        assert isinstance(conf.foo, AmbigImplTwo)

    def test_any(self) -> None:
        @dataclass
        class Base:
            foo: Any

        conf = """
        {
            foo: [1, 2]
        }
        """
        assert loads(conf, Base).foo == [1, 2]

        conf = """
        {
            foo: {a: 1}
        }
        """
        assert loads(conf, Base).foo == {"a": 1}

        conf = """
        {
            foo: 1
        }
        """
        assert loads(conf, Base).foo == 1

        conf = """
        {
            foo: test
        }
        """
        assert loads(conf, Base).foo == "test"

    def test_nested_any(self) -> None:
        @dataclass
        class Base:
            foo: dict[str, Any]

        conf = """
        {
            foo: {a: 1}
        }
        """
        assert loads(conf, Base).foo == {"a": 1}

        conf = """
        {
            foo: {a: {b: c}}
        }
        """
        assert loads(conf, Base).foo == {"a": {"b": "c"}}

        conf = """
        {
            foo: {a: {b: {d: 1}}}
        }
        """
        assert loads(conf, Base).foo == {"a": {"b": {"d": 1}}}

        conf = """
        {
            foo: {a: {b: [c, {d: 1}]}}
        }
        """
        assert loads(conf, Base).foo == {"a": {"b": ["c", {"d": 1}]}}

    def test_list_any(self) -> None:
        @dataclass
        class Base:
            foo: list[Any]

        conf = """
        {
            foo: [
                1
                "b"
            ]
        }
        """
        assert loads(conf, Base).foo == [1, "b"]

        conf = """
        {
            foo: [
                {a: 1}
                [
                    2
                ]
            ]
        }
        """
        assert loads(conf, Base).foo == [{"a": 1}, [2]]

    def test_tuple_any(self) -> None:
        @dataclass
        class Base:
            foo: tuple[Any, ...]

        conf = """
        {
            foo: [
                1
                "b"
            ]
        }
        """
        assert loads(conf, Base).foo == (1, "b")

        conf = """
        {
            foo: [
                {a: 1}
                [
                    2
                ]
            ]
        }
        """
        assert loads(conf, Base).foo == ({"a": 1}, [2])

    def test_yaml(self) -> None:
        @dataclass
        class B:
            c: str

        @dataclass
        class A:
            b: B

        conf = """
        b:
          c: test
        """
        assert loads(conf, A, loader=dataconf.YAML) == A(b=B(c="test"))

    def test_yaml_file(self) -> None:
        @dataclass
        class A:
            hello: str
            foo: list[str]

        expected = A(hello="bonjour", foo=["bar"])
        assert file("confs/simple.yaml", A) == expected
        assert load("confs/simple.yaml", A) == expected
        assert load("confs/simple.yaml", A, loader=dataconf.YAML) == expected

    def test_yaml_url(self, httpserver: HTTPServer) -> None:
        @dataclass
        class A:
            hello: str
            foo: list[str]

        httpserver.expect_request("/simple.yaml").respond_with_handler(
            file_handler("confs/simple.yaml")
        )

        assert url(
            httpserver.url_for("/simple.yaml"),
            A,
        ) == A(hello="bonjour", foo=["bar"])

    def test_json_file(self) -> None:
        @dataclass
        class A:
            hello: str
            foo: list[str]

        assert file("confs/simple.json", A) == A(hello="bonjour", foo=["bar"])

    def test_json_url(self, httpserver: HTTPServer) -> None:
        @dataclass
        class A:
            hello: str
            foo: list[str]

        httpserver.expect_request("/simple.json").respond_with_handler(
            file_handler("confs/simple.json")
        )

        assert url(httpserver.url_for("/simple.json"), A) == A(
            hello="bonjour", foo=["bar"]
        )

    def test_nested_with_defaults(self):
        @dataclass
        class Nested:
            nested_a: bool = False
            nested_b: str = field(default="some default value")

        @dataclass
        class TopLevel:
            top_a: str
            top_b: str = field(default="some other value")
            top_c: Nested = field(
                default_factory=Nested
            )  # nested dataclass with a default factory

        config_string = """
        top_a: "some value"
        """

        assert loads(config_string, TopLevel, loader=dataconf.YAML) == TopLevel(
            top_a="some value",
            top_b="some other value",
            top_c=Nested(nested_a=False, nested_b="some default value"),
        )

    def test_deeply_nested_with_defaults(self):
        @dataclass
        class L2Nested:
            nested_l2_a: bool = False
            nested_l2_b: str = field(default="default value")

        @dataclass
        class L1Nested:
            nested_l1_a: bool = False
            nested_l1_b: L2Nested = field(default_factory=L2Nested)

        @dataclass
        class TopLevel:
            top_a: str
            top_b: str = field(default="some other value")
            top_c: L1Nested = field(
                default_factory=L1Nested
            )  # nested dataclass with a default factory

        config_string = """
        top_a: "some value"
        """

        assert loads(config_string, TopLevel, loader=dataconf.YAML) == TopLevel(
            top_a="some value",
            top_b="some other value",
            top_c=L1Nested(
                nested_l1_a=False,
                nested_l1_b=L2Nested(nested_l2_a=False, nested_l2_b="default value"),
            ),
        )
        config_string = """
        top_a: "some value"
        top_c:
            nested_l1_a: true
        """

        assert loads(config_string, TopLevel, loader=dataconf.YAML) == TopLevel(
            top_a="some value",
            top_b="some other value",
            top_c=L1Nested(
                nested_l1_a=True,
                nested_l1_b=L2Nested(nested_l2_a=False, nested_l2_b="default value"),
            ),
        )
        config_string = """
        top_a: "some value"
        top_c: 
            nested_l1_b: 
                nested_l2_a: true
                nested_l2_b: "value on l2"
        """

        assert loads(config_string, TopLevel, loader=dataconf.YAML) == TopLevel(
            top_a="some value",
            top_b="some other value",
            top_c=L1Nested(
                nested_l1_a=False,
                nested_l1_b=L2Nested(nested_l2_a=True, nested_l2_b="value on l2"),
            ),
        )

    def test_literals(self):
        @dataclass
        class Something:
            literal: Literal["a", "b", 3] = field(default="a")

        config_string = """
        literal: "a"
        """

        assert loads(config_string, Something, loader=dataconf.YAML) == Something(
            literal="a"
        )

        config_string = """
        literal: "b"
        """

        assert loads(config_string, Something, loader=dataconf.YAML) == Something(
            literal="b"
        )

        config_string = """
        literal: 3
        """

        assert loads(config_string, Something, loader=dataconf.YAML) == Something(
            literal=3
        )

        with pytest.raises(TypeConfigException):
            config_string = """
            literal: "d"
            """
            loads(config_string, Something, loader=dataconf.YAML)


@dataclass
class Leaf:
    a: int = 1


@dataclass
class Shape:
    """Loads in every case where its default instance is kept as it is."""

    a: str
    computed: int = field(init=False, default=9)
    numbers: dict[int, int] = field(default_factory=lambda: {1: 2})
    dotted: dict[str, int] = field(default_factory=lambda: {"a.b": 1})
    seed: InitVar[int] = 0


class Base:
    pass


@dataclass
class First(Base):
    x: int


@dataclass
class Second(Base):
    x: int


class Coded:
    pass


@dataclass
class Area(Coded):
    area_code: int


@dataclass
class SubLeaf(Leaf):
    b: int = 2


@dataclass
class TwinLeaf(Leaf):
    pass


@dataclass
class Holder:
    held: Leaf


@dataclass
class Chicken:
    egg: "Egg"


@dataclass
class Egg:
    chicken: Chicken


class TestDataclasses:
    @pytest.mark.parametrize(
        "ftype,value",
        [
            (Shape, Shape("x")),
            (Leaf, SubLeaf()),
            (Base, First(1)),
            (list[Base], [First(1)]),
            (dict[str, Base], {"k": First(1)}),
            (Base | None, First(1)),
        ],
    )
    def test_default_instance_is_kept(self, ftype: Any, value: Any) -> None:
        A = make_dataclass(
            "A", [("v", ftype, field(default_factory=lambda: copy.deepcopy(value)))]
        )
        assert loads("", A).v == value

    @pytest.mark.parametrize("ftype", [Any, dict[str, int], dict[str, int] | None])
    def test_default_instance_of_another_type_is_read_as_data(self, ftype: Any) -> None:
        A = make_dataclass("A", [("v", ftype, field(default_factory=Leaf))])
        assert loads("", A).v == {"a": 1}

    def test_default_instance_is_read_as_data(self) -> None:
        @dataclass(frozen=True)
        class Every:
            d: timedelta = "P1D"

        @dataclass
        class Nested:
            every: Every = Every()
            items: list[Every] = field(default_factory=lambda: [Every()])
            named: dict[str, Every] = field(default_factory=lambda: {"k": Every()})
            data: dict[str, int] = field(default_factory=Leaf)
            other: Any = field(default_factory=Leaf)

        @dataclass
        class A:
            n: Nested = field(default_factory=Nested)

        day = Every(timedelta(days=1))
        expected = Nested(day, [day], {"k": day}, {"a": 1}, {"a": 1})
        assert loads("", A) == A(expected)
        assert Every().d == "P1D"

    def test_default_instance_that_cannot_be_copied(self) -> None:
        class Part:
            pass

        @dataclass
        class Client(Part):
            a: int = 1

            def __post_init__(self) -> None:
                self.lock = threading.Lock()

        for ftype in (Client, Part):
            A = make_dataclass("A", [("v", ftype, field(default_factory=Client))])
            assert loads("", A).v == Client()

    def test_default_instance_with_an_init_var(self) -> None:
        @dataclass
        class Conn:
            secret: InitVar[str]
            token: str = ""

            def __post_init__(self, secret: str) -> None:
                self.token = secret.upper()

        A = make_dataclass("A", [("v", Conn, field(default_factory=lambda: Conn("x")))])
        assert loads("", A).v.token == "X"

    def test_default_instance_with_an_untyped_collection(self) -> None:
        Bare = make_dataclass("Bare", [("xs", list, field(default_factory=list))])
        A = make_dataclass("A", [("v", Bare, field(default_factory=Bare))])
        with pytest.raises(MissingTypeException, match=r"\.v\.xs"):
            loads("", A)

    def test_default_instance_is_not_shared(self) -> None:
        @dataclass(frozen=True)
        class Read:
            tags: list[str]

        @dataclass(frozen=True)
        class Kept:
            tags: list[str]
            computed: int = field(init=False, default=1)

        @dataclass
        class A:
            read: Read = Read(["a"])
            kept: Kept = Kept(["a"])

        got = loads("", A)
        got.read.tags.append("changed")
        got.kept.tags.append("changed")
        assert loads("", A) == A(Read(["a"]), Kept(["a"]))

        Held = make_dataclass("Held", [("v", tuple[Read, ...], (Read(["a"]),))])
        loads("", Held).v[0].tags.append("changed")
        assert loads("", Held).v == (Read(["a"]),)

    @pytest.mark.parametrize(
        "ftype,value,place",
        [
            (Leaf, Leaf("8080"), ".v.a"),
            (Leaf | None, Leaf("8080"), ".v.a"),
            (Base, First("8080"), ".v.x"),
            (list[Leaf], [Leaf("8080")], ".v[0].a"),
            (dict[str, Base], {"k": First("8080")}, ".v.k.x"),
            (Shape, Shape(8080), ".v.a"),
            (Holder, Holder(Leaf("8080")), ".v.held.a"),
            (Holder, Holder(Leaf(None)), ".v.held.a"),
        ],
    )
    def test_default_instance_with_a_wrong_value(
        self, ftype: Any, value: Any, place: str
    ) -> None:
        A = make_dataclass("A", [("v", ftype, field(default_factory=lambda: value))])
        with pytest.raises(TypeConfigException, match=re.escape(f" at {place}, got")):
            loads("", A)

    @pytest.mark.parametrize(
        "ftype,value",
        [
            (Leaf, TwinLeaf()),
            (Leaf | None, TwinLeaf()),
            (Holder, Holder(TwinLeaf())),
            (Holder, Holder(SubLeaf())),
            (list[Leaf], [TwinLeaf()]),
            (First | Second, Second(1)),
            (dict[str, int] | First, First(1)),
        ],
    )
    def test_default_instance_keeps_its_class(self, ftype: Any, value: Any) -> None:
        A = make_dataclass("A", [("v", ftype, field(default_factory=lambda: value))])
        for ignore_unexpected in (False, True):
            got = loads("", A, ignore_unexpected=ignore_unexpected).v
            assert got == value
            assert repr(got) == repr(value)

    def test_default_instance_that_its_constructor_cannot_rebuild(self) -> None:
        @dataclass
        class Conn:
            secret: InitVar[str] = ""
            every: timedelta = "P1D"
            token: str = field(init=False)

            def __post_init__(self, secret: str) -> None:
                self.token = secret.upper()

        A = make_dataclass("A", [("v", Conn, field(default_factory=lambda: Conn("x")))])
        got = loads("", A).v
        assert (got.token, got.every) == ("X", timedelta(days=1))

    def test_default_instance_of_a_class_with_its_own_constructor(self) -> None:
        @dataclass
        class Own(Coded):
            every: timedelta

            def __init__(self, text: Any) -> None:
                self.every = text

        for ftype in (Own, Coded, Own | None):
            fields = [("v", ftype, field(default_factory=lambda: Own("P1D")))]
            got = loads("", make_dataclass("A", fields)).v
            assert (type(got), got.every) == (Own, timedelta(days=1))

        A = make_dataclass("A", [("v", Own, field(default_factory=lambda: Own(1)))])
        with pytest.raises(TypeConfigException, match=r" at \.v\.every, got"):
            loads("", A)

    def test_default_instance_read_as_data_keeps_computed_fields(self) -> None:
        @dataclass
        class Part:
            a: int = 1
            computed: int = field(init=False, default=9)

        @dataclass
        class Whole:
            part: Part = field(default_factory=Part)

        data = {"a": 1, "computed": 9}
        for ftype, factory, expected in (
            (Any, Part, data),
            (dict[str, int], Part, data),
            (Any, Whole, {"part": data}),
            (Any, lambda: [Part()], [data]),
        ):
            A = make_dataclass("A", [("v", ftype, field(default_factory=factory))])
            assert loads("", A).v == expected

    @pytest.mark.parametrize("ftype", [Base, First, First | None])
    def test_instance_given_through_dict(self, ftype: Any) -> None:
        assert dataconf.dict({"v": First(1)}, dict[str, ftype]) == {"v": First(1)}

    def test_initvar_follows_the_rules_of_a_field(self) -> None:
        @dataclass
        class A:
            a_b: InitVar[int]
            opt: InitVar[int | None]
            seen: list = field(init=False, default_factory=list)

            def __post_init__(self, a_b: int, opt: int | None) -> None:
                self.seen = [a_b, opt]

        assert dataconf.dict({"a_b": 1, "opt": 2}, A).seen == [1, 2]
        assert dataconf.dict({"a-b": 1}, A).seen == [1, None]
        with pytest.raises(TypeConfigException, match=r"\.a_b"):
            dataconf.dict({"a_b": "text"}, A)
        with pytest.raises(MalformedConfigException, match='"a_b"'):
            dataconf.dict({}, A)

        @dataclass
        class Holder:
            n: A

        with pytest.raises(MalformedConfigException, match="implicitly created"):
            dataconf.dict({}, Holder)

    def test_absent_initvar_takes_its_default_as_written(self) -> None:
        @dataclass
        class A:
            x: InitVar[Leaf] = None
            d: InitVar[timedelta] = "P1D"
            seen: list = field(init=False, default_factory=list)

            def __post_init__(self, x: Any, d: Any) -> None:
                self.seen = [x, d]

        assert loads("", A).seen == [None, "P1D"]
        with pytest.raises(TypeConfigException, match=r"\.x"):
            loads("x = null", A)

    def test_absent_dataclass_is_built_from_its_defaults(self) -> None:
        @dataclass
        class Nested:
            opt: int | None
            a: int = None

        @dataclass
        class A:
            b: Nested

        assert loads("", A) == A(b=Nested(opt=None, a=None))
        with pytest.raises(TypeConfigException, match=r"\.b\.a"):
            loads("b {}", A)

    def test_absent_sections_at_any_depth(self) -> None:
        @dataclass
        class Db:
            pool: Leaf
            name: str | None

        App = make_dataclass("App", [("db", Db)])
        Top = make_dataclass("Top", [("app", App)])
        assert loads("", Top) == Top(App(Db(Leaf(), None)))

        Deep = make_dataclass("Deep", [("held", make_dataclass("H", [("f", First)]))])
        with pytest.raises(
            MalformedConfigException, match=r'at \.held, no field "f" .*First'
        ):
            loads("", Deep)

    def test_class_that_requires_itself(self) -> None:
        with pytest.raises(MalformedConfigException, match="requires itself"):
            loads("", Chicken)
        with pytest.raises(MalformedConfigException, match=r"at \.egg.*itself"):
            loads("egg {}", Chicken)

    def test_null_is_present(self) -> None:
        @dataclass
        class A:
            v: str | None = "x"

        @dataclass
        class B:
            a: int = 1

        assert loads("", A) == A(v="x")
        assert loads("v = null", A) == A(v=None)
        with pytest.raises(TypeConfigException, match=r"\.a"):
            loads("a = null", B)

    def test_list_root(self) -> None:
        assert loads("[{a = 1}]", list[Leaf]) == [Leaf(1)]
        assert loads("- 1\n- 2", list[int], loader=dataconf.YAML) == [1, 2]

    @pytest.mark.parametrize(
        "ftype,expected",
        [
            (Final[int | None], None),
            (NewType("Opt", int | None), None),
            (Final[Leaf], Leaf()),
            (NewType("LeafName", Leaf), Leaf()),
        ],
    )
    def test_absent_field_with_wrapped_type(self, ftype: Any, expected: Any) -> None:
        A = make_dataclass("A", [("v", ftype)])
        assert loads("", A).v == expected

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="PEP 695")
    def test_absent_field_with_alias(self) -> None:
        from typing import TypeAliasType

        Opt = TypeAliasType("Opt", int | None)
        A = make_dataclass(
            "A",
            [
                ("opt", Opt),
                ("nested", Union[Opt, str]),  # noqa: UP007
                ("leaf", TypeAliasType("LeafName", Leaf)),
            ],
        )
        assert loads("", A) == A(opt=None, nested=None, leaf=Leaf())

    def test_annotated_type_behind_another_name(self) -> None:
        Port = NewType("Port", Annotated[int, "a port"])

        @dataclass
        class A:
            port: Port
            ports: list[Port]
            given: InitVar[Annotated[int, "x"]]
            absent: InitVar[Annotated[int | None, "x"]]
            seen: list = field(init=False, default_factory=list)

            def __post_init__(self, given: int, absent: int | None) -> None:
                self.seen = [given, absent]

        got = dataconf.dict({"port": 1, "ports": [2], "given": 3}, A)
        assert (got.port, got.ports, got.seen) == (1, [2], [3, None])

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="PEP 695")
    def test_annotated_type_behind_an_alias(self) -> None:
        from typing import TypeAliasType

        Port = TypeAliasType("Port", Annotated[int, "a port"])
        A = make_dataclass("A", [("port", Port), ("ports", list[Port])])
        assert dataconf.dict({"port": 1, "ports": [2]}, A) == A(1, [2])


class Named(Protocol):
    name: str


class Service(Named):
    """A class that only the program builds, without an `__eq__`."""

    name = "service"


class PlainCoded(Coded):
    pass


class Level(Enum):
    LOW = 1
    HIGH = 2


class TestValues:
    def test_milliseconds(self) -> None:
        for ftype in (timedelta, relativedelta):
            assert loads("x = 100ms", dict[str, ftype]) == {
                "x": ftype(microseconds=100_000)
            }
        assert dataconf.dict(
            {"x": timedelta(days=1, hours=2)}, dict[str, relativedelta]
        ) == {"x": relativedelta(days=1, hours=2)}

    @pytest.mark.parametrize("text", ["P1.5Y", "P0.5M"])
    def test_fractional_calendar_units(self, text: str) -> None:
        with pytest.raises(ParseException, match=rf"\.x.*{text}"):
            dataconf.dict({"x": text}, dict[str, relativedelta])

    def test_offset_is_kept(self) -> None:
        offset = timedelta(hours=1)
        text = "2000-01-01T20:00:00"
        for conf, loader in (
            ('v = "{}"', dataconf.HOCON),
            ("v = {}", dataconf.TOML),
            ("v: {}", dataconf.YAML),
        ):
            aware = loads(
                conf.format(f"{text}+01:00"), dict[str, datetime], loader=loader
            )
            assert aware["v"].replace(tzinfo=None) == datetime(2000, 1, 1, 20)
            assert aware["v"].utcoffset() == offset
            naive = loads(conf.format(text), dict[str, datetime], loader=loader)
            assert naive == {"v": datetime(2000, 1, 1, 20)}

        aware = loads('v = "20:00:00+01:00"', dict[str, time])["v"]
        assert aware.replace(tzinfo=None) == time(20)
        assert aware.utcoffset() == offset
        assert loads('v = "20:00:00"', dict[str, time]) == {"v": time(20)}

    def test_fractional_days(self) -> None:
        assert dataconf.dict({"x": "P1.5D"}, dict[str, relativedelta]) == {
            "x": relativedelta(days=1, hours=12)
        }

    @pytest.mark.parametrize(
        "clazz",
        [list, typing.List, tuple, typing.Tuple, dict, typing.Dict]  # noqa: UP006
        + [Mapping, typing.Mapping, MutableMapping, typing.MutableMapping],
    )
    def test_bare_collection(self, clazz: Any) -> None:
        for ftype in (clazz, Union[clazz, str]):  # noqa: UP007
            for value in ({}, {"a": 1}):
                with pytest.raises(MissingTypeException, match=r"at \.v"):
                    dataconf.dict({"v": value}, dict[str, ftype])

        A = make_dataclass("A", [("v", Union[clazz, str, None], None)])  # noqa: UP007
        assert loads("", A).v is None
        assert loads("v = null", A).v is None
        assert loads("v = text", A).v == "text"

    def test_bare_sequence(self) -> None:
        for ftype in (list, tuple, typing.Tuple, list | None):  # noqa: UP006
            for value in ([], [1], (1,)):
                with pytest.raises(MissingTypeException, match=r"at \.v"):
                    dataconf.dict({"v": value}, dict[str, ftype])
        assert dataconf.dict({"v": [1]}, dict[str, Mapping | list[int]]) == {"v": [1]}

    @pytest.mark.parametrize(
        "ftype,text",
        [
            (date, "nope"),
            (time, "nope"),
            (time, "20000230"),
            (time, "1275"),
            (time, "2561"),
            (UUID, "nope"),
            (bytes, "\ud800"),
            (date, "9999-12-31T24:00:00"),
            (time, "9999-12-31T24:00:00"),
            (datetime, "9999-12-31T24:00:00"),
            (timedelta, "P99999999999D"),
            (relativedelta, "P99999999999D"),
        ],
    )
    def test_text_that_spells_no_value(self, ftype: Any, text: str) -> None:
        with pytest.raises(ParseException, match=r"at \.v"):
            dataconf.dict({"v": text}, dict[str, ftype])

    def test_digits_of_a_time_and_of_a_day(self) -> None:
        for text, expected in (
            ("200001", time(20, 0, 1)),
            ("T200001.5", time(20, 0, 1, 500_000)),
        ):
            assert dataconf.dict({"v": text}, dict[str, time]) == {"v": expected}

    @pytest.mark.parametrize(
        "ftype,text",
        [
            (date, "2000-01-01T20:00:00"),
            (date, "2000-01-01T00:00:00"),
            (time, "20000101"),
            (time, "2000-01-01"),
            (time, "20000101T203000"),
            (time, "2000-01-01T20:30:00"),
        ],
    )
    def test_date_or_time_that_holds_more(self, ftype: Any, text: str) -> None:
        with pytest.raises(ParseException, match=r"at \.v"):
            dataconf.dict({"v": text}, dict[str, ftype])
        if "-" in text:
            with pytest.raises(TypeConfigException, match=r"at \.v"):
                loads(f"v = {text}", dict[str, ftype], loader=dataconf.TOML)

    def test_date_or_datetime(self) -> None:
        for loader, conf in (
            (dataconf.TOML, "v = [2000-01-01, 2000-01-01T20:00:00]"),
            (dataconf.HOCON, 'v = ["2000-01-01", "2000-01-01T20:00:00"]'),
        ):
            assert loads(conf, dict[str, list[date | datetime]], loader=loader) == {
                "v": [date(2000, 1, 1), datetime(2000, 1, 1, 20)]
            }

    @pytest.mark.parametrize("ftype", [date, datetime])
    def test_date_names_its_day(self, ftype: Any) -> None:
        for text in ("2000", "2000-02", "2000-W02", "2000W02"):
            with pytest.raises(ParseException, match=r"at \.v.* names no day"):
                dataconf.dict({"v": text}, dict[str, ftype])
        for text in ("20000110", "2000-W02-1", "2000W021", "2000-010", "2000010"):
            got = dataconf.dict({"v": text}, dict[str, ftype])["v"]
            assert (got.month, got.day) == (1, 10)

    def test_hocon_duration_out_of_range(self) -> None:
        with pytest.raises(ParseException, match=r"at \.v"):
            loads("v = 99999999999999 days", dict[str, timedelta])
        for conf in ("v = 99999999999999999999 ms", f"v = 9{'9' * 400} days"):
            with pytest.raises(ParseException, match="too large"):
                loads(conf, dict[str, timedelta])

    @pytest.mark.parametrize("ftype", [timedelta, relativedelta])
    def test_duration_without_unit(self, ftype: Any) -> None:
        with pytest.raises(TypeConfigException):
            loads("v = 3", dict[str, ftype])

    def test_bytes_are_utf8(self) -> None:
        assert dataconf.dict({"v": "é"}, dict[str, bytes]) == {"v": b"\xc3\xa9"}

    def test_text_that_is_no_number(self) -> None:
        for ftype in (int, float):
            with pytest.raises(TypeConfigException):
                dataconf.dict({"v": "text"}, dict[str, ftype], strict=False)

    def test_numbered_object(self) -> None:
        for numbered in ({"0": 1, "2": 1}, {"1": 1}):
            with pytest.raises(TypeConfigException):
                dataconf.dict({"v": numbered}, dict[str, list[int]])

        shuffled = {str(i): i for i in (10, 2, 0, 1, 9, 3, 8, 4, 7, 5, 6)}
        assert dataconf.dict({"v": shuffled}, dict[str, list[int]]) == {
            "v": list(range(11))
        }

        in_tuple = {"v": ({"0": 1},)}
        assert dataconf.dict(in_tuple, dict[str, list[list[int]]]) == {"v": [[1]]}

    def test_mapping_refuses_other_values(self) -> None:
        for value in ([1], "text"):
            with pytest.raises(TypeConfigException):
                dataconf.dict({"v": value}, dict[str, dict[str, int]])
        with pytest.raises(MalformedConfigException):
            dataconf.dict({"v": None}, dict[str, Mapping[str, int]])

    @pytest.mark.parametrize(
        "ftype,text,key",
        [
            (int, "01", 1),
            (float, "1.5", 1.5),
            (bool, "yes", True),
            (Path, "a.txt", Path("a.txt")),
            (date, "2000-01-01", date(2000, 1, 1)),
            (Level, "HIGH", Level.HIGH),
            (Level, "2", Level.HIGH),
            (Literal[1, 2], "1", 1),
            (int | str, "x", "x"),
            (str, "1", "1"),
            (Any, "1", "1"),
        ],
    )
    def test_mapping_keys_have_their_type(
        self, ftype: Any, text: str, key: Any
    ) -> None:
        for strict in (True, False):
            got = dataconf.dict({text: 1}, dict[ftype, int], strict=strict)
            assert got == {key: 1}
            assert type(next(iter(got))) is type(key)

    def test_mapping_key_that_does_not_fit(self) -> None:
        for ftype in (int, Level, date):
            with pytest.raises(
                (TypeConfigException, ParseException), match=r"key 'x' of \.m"
            ):
                dataconf.dict({"m": {"x": 1}}, dict[str, dict[ftype, int]])
        with pytest.raises(ParseException, match=r"'01' .* at \.m$"):
            dataconf.dict({"m": {"1": 1, "01": 2}}, dict[str, dict[int, int]])

    def test_mapping_keys_given_through_dict(self) -> None:
        value = {Level.HIGH: 1, Level.LOW: 2}
        assert dataconf.dict(value, dict[Level, int]) == value
        assert dataconf.dict({1: 2}, dict[int, int]) == {1: 2}

    def test_listed_value_from_text(self) -> None:
        listed = Literal[1, 3, True, "on"]
        for text, expected in {"3": 3, "1": 1, "true": True, "on": "on"}.items():
            got = dataconf.dict({"v": text}, dict[str, listed], strict=False)["v"]
            assert got == expected
            assert type(got) is type(expected)
        for text in ("4", "x", "false"):
            with pytest.raises(TypeConfigException):
                dataconf.dict({"v": text}, dict[str, listed], strict=False)
        with pytest.raises(TypeConfigException):
            dataconf.dict({"v": "3"}, dict[str, listed])
        assert dataconf.dict({"v": "3"}, dict[str, Literal[3, "3"]], strict=False) == {
            "v": "3"
        }

    def test_enum_name_in_any_letter_case(self) -> None:
        class Mixed(Enum):
            RED = 1
            Green = 2
            GREEN = 3
            BLUE = "green"
            ALIAS = RED
            WHITE = "red"

        for text, expected in {
            "red": Mixed.WHITE,
            "Red": Mixed.RED,
            "Green": Mixed.Green,
            "GREEN": Mixed.GREEN,
            "green": Mixed.BLUE,
            "blue": Mixed.BLUE,
            "Alias": Mixed.RED,
        }.items():
            for strict in (True, False):
                got = dataconf.dict({"v": text}, dict[str, Mixed], strict=strict)
                assert got == {"v": expected}
        with pytest.raises(TypeConfigException, match=r"\.v.*Green, GREEN"):
            dataconf.dict({"v": "gREEN"}, dict[str, Mixed])
        assert dataconf.dict({"high": 1}, dict[Level, int]) == {Level.HIGH: 1}

    def test_enum_whose_lookup_raises_a_key_error(self) -> None:
        class Coded(Enum):
            LOW = 1

            @classmethod
            def _missing_(cls, value: object) -> "Coded":
                return {"small": cls.LOW}[value]

        assert dataconf.dict({"v": "small"}, dict[str, Coded]) == {"v": Coded.LOW}
        assert dataconf.dict({"v": "low"}, dict[str, Coded]) == {"v": Coded.LOW}
        with pytest.raises(TypeConfigException, match=r"\.v.*huge"):
            dataconf.dict({"v": "huge"}, dict[str, Coded])

    def test_enum_number_from_text(self) -> None:
        class Mixed(Enum):
            ONE = 1
            TEXT = "2"
            TWO = 2
            HALF = 0.5
            NO = False

        for text, expected in {
            "1": Mixed.ONE,
            "2": Mixed.TEXT,
            "0.5": Mixed.HALF,
            "no": Mixed.NO,
        }.items():
            got = dataconf.dict({"v": text}, dict[str, Mixed], strict=False)
            assert got == {"v": expected}
        for text in ("3", "yes"):
            with pytest.raises(TypeConfigException):
                dataconf.dict({"v": text}, dict[str, Mixed], strict=False)
        with pytest.raises(TypeConfigException):
            dataconf.dict({"v": "1"}, dict[str, Mixed])

    def test_any_tuple_and_null(self) -> None:
        assert dataconf.dict({"v": (1, {"a": None})}, dict[str, Any]) == {
            "v": [1, {"a": None}]
        }
        assert loads("v = [1, [2, null]] # no JSON", Any) == {"v": [1, [2, None]]}

    def test_unsupported_annotation(self) -> None:
        for value in ([1], {1}):
            with pytest.raises(TypeConfigException, match="does not read this type"):
                dataconf.dict({"v": value}, dict[str, set[int]])

    @pytest.mark.parametrize(
        "ftype,value",
        [
            (Decimal, Decimal("1.5")),
            (logging.Logger, logging.getLogger("dataconf.test")),
            (type(threading.Lock()), threading.Lock()),
            (Service, Service()),
            (Callable, print),
            (object, Service()),
            (Named, Service()),
            (Coded, PlainCoded()),
        ],
    )
    def test_instance_of_a_class_without_text(self, ftype: Any, value: Any) -> None:
        for held in (ftype, ftype | None):
            A = make_dataclass("A", [("v", held, field(default_factory=lambda: value))])
            assert loads("", A).v is value
            chain = multi.dict({"v": value}).dict({"n": 1}).dict({"l": [{"v": value}]})
            got = chain.on(dict[str, held | int | list[dict[str, held]]])
            assert type(got["v"]) is type(got["l"][0]["v"]) is type(value)
            assert got["n"] == 1
        Outer = make_dataclass("Outer", [("a", A, field(default_factory=A))])
        assert type(loads("", Outer).a.v) is type(value)

    def test_object_is_copied_where_python_can(self) -> None:
        """Except a lock, a module or a generator, and a dataclass that holds one."""

        @dataclass
        class Client:
            n: int = 1

            def __post_init__(self) -> None:
                self.lock = threading.Lock()

        plain = Namespace(v=[1])
        kept = [threading.Lock(), math, (i for i in [1]), Client()]
        chain = multi.dict({"a": plain, "l": [{"b": plain}, *kept]})
        for _ in range(2):
            got = chain.on(Any)
            assert got["a"] == got["l"][0]["b"] == Namespace(v=[1])
            assert all(x is y for x, y in zip(got["l"][1:], kept, strict=True))
            got["a"].v.append(2)
            got["l"][0]["b"].v.append(2)
        whole = multi.dict({"a": plain, "b": plain}).on(Any)
        assert whole["a"] is whole["b"] is not plain

        held = dataconf.dict({"v": kept[3]}, dict[str, Client])
        assert held["v"] is kept[3]

        default = Service()
        default.tags = [1]

        @dataclass(frozen=True)
        class Frozen:
            plain: Service = default
            module: ModuleType = math

        A = make_dataclass("A", [("f", Frozen, Frozen())])
        loads("", A).f.plain.tags.append(2)
        got = loads("", A).f
        assert (got.plain.tags, got.module) == ([1], math)

    def test_enum_member_that_is_a_tuple(self) -> None:
        class Size(NamedTuple):
            x: int

        class Pair(tuple, Enum):
            ONE = (1, 2)

        class Sized(Size, Enum):
            ONE = (1,)

        for clazz in (Pair, Sized):
            one = clazz.ONE
            A = make_dataclass(
                "A",
                [
                    ("c", clazz, one),
                    ("l", list[clazz], field(default_factory=lambda one=one: [one])),
                ],
            )
            Outer = make_dataclass("Outer", [("a", A, field(default_factory=A))])
            assert loads("", Outer).a == A(one, [one])
            assert dataconf.dict({"c": one, "l": [one]}, A) == A(one, [one])

    @pytest.mark.parametrize("ftype", [Decimal, Service, Hashable, Sequence])
    def test_text_for_a_class_without_text(self, ftype: Any) -> None:
        for value in ("1.5", 1.5, None, [1], {"a": 1}):
            for declared in (ftype, ftype | int):
                with pytest.raises(TypeConfigException, match=r" at \.v, got") as e:
                    dataconf.dict({"v": value}, dict[str, declared])
                if value is not None:
                    assert "does not read this type from text" in str(e.value)

    def test_object_points_to_any(self) -> None:
        text = "v { _type = tests.test_parse.Leaf, a = 2 }"
        for conf in (text, "v = text", "v = 1", "v = null", "v = []"):
            with pytest.raises(TypeConfigException, match=r" at \.v, got .*`Any`"):
                loads(conf, dict[str, object])
        A = make_dataclass("A", [("v", object, field(default_factory=Leaf))])
        assert loads("", A) == A(Leaf())
        assert "_type" not in dataconf.dumps(A(Leaf()), out="json")


class TestAlternatives:
    @pytest.mark.parametrize(
        "ftype",
        [
            bool | NewType("S", str),
            NewType("B", bool) | str,
            Union[NewType("N", bool | int), str],  # noqa: UP007
        ],
    )
    def test_wrapped_bool_and_str_keep_text(self, ftype: Any) -> None:
        assert dataconf.dict({"v": "true"}, dict[str, ftype]) == {"v": "true"}
        assert dataconf.dict({"v": True}, dict[str, ftype]) == {"v": True}

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="PEP 695")
    def test_aliased_bool_and_str_keep_text(self) -> None:
        from typing import TypeAliasType

        for ftype in (TypeAliasType("B", bool) | str, bool | TypeAliasType("S", str)):
            assert dataconf.dict({"v": "true"}, dict[str, ftype]) == {"v": "true"}

    def test_first_member_that_accepts(self) -> None:
        for ftype, expected in ((int | str, 1), (str | int, "1")):
            assert dataconf.dict({"v": "1"}, dict[str, ftype], strict=False) == {
                "v": expected
            }
        text = "2000-01-01"
        assert dataconf.dict({"v": text}, dict[str, datetime | str]) == {
            "v": datetime(2000, 1, 1)
        }
        assert dataconf.dict({"v": text}, dict[str, str | datetime]) == {"v": text}

    @pytest.mark.parametrize("ignore_unexpected", [False, True])
    @pytest.mark.parametrize(
        "ftype,value,reasons",
        [
            (
                list[Leaf] | None,
                [{"a": 1}, {"a": "b"}],
                [f"expected type {int} at .v[1].a, got {str}"],
            ),
            (Leaf | None, {"a": "b"}, [f"expected type {int} at .v.a, got {str}"]),
            (
                datetime | None,
                "nope",
                [f"expected type {datetime} at .v, cannot parse"],
            ),
            (
                int | Leaf | dict[str, int],
                {"a": "b"},
                [
                    f"expected type {int} at .v.a, got {str}",
                    f"expected type {int} at .v.a, got {str}",
                ],
            ),
        ],
    )
    def test_union_gives_the_reasons(
        self, ftype: Any, value: Any, reasons: list[str], ignore_unexpected: bool
    ) -> None:
        with pytest.raises(TypeConfigException) as e:
            dataconf.dict(
                {"v": value}, dict[str, ftype], ignore_unexpected=ignore_unexpected
            )

        head, *given = str(e.value).split("\n- ")
        assert head.startswith("expected one of ")
        assert head.endswith(" at .v, failed members:")
        assert len(given) == len(reasons)
        for line, reason in zip(given, reasons):
            assert line.startswith(reason)

    def test_union_names_an_unexpected_key(self) -> None:
        with pytest.raises(TypeConfigException, match=r'- unexpected key\(s\) "b"'):
            dataconf.dict({"v": {"b": 1}}, dict[str, Leaf | None])

    @pytest.mark.parametrize("value", [1.5, None])
    def test_union_of_wrong_types_has_no_reason(self, value: Any) -> None:
        with pytest.raises(TypeConfigException, match=rf"at \.v, got {type(value)}$"):
            dataconf.dict({"v": value}, dict[str, list[int] | Leaf | int])

    def test_untyped_collection_ends_a_choice(self) -> None:
        with pytest.raises(MissingTypeException):
            dataconf.dict({"v": [1]}, dict[str, list | list[int]])
        assert dataconf.dict({"v": [1]}, dict[str, list[int] | list]) == {"v": [1]}

        class P:
            pass

        @dataclass
        class Bare(P):
            xs: list

        @dataclass
        class Typed(P):
            xs: list[int]

        with pytest.raises(MissingTypeException):
            dataconf.dict({"xs": [1]}, P)

    def test_null_without_none(self) -> None:
        with pytest.raises(TypeConfigException):
            dataconf.dict({"v": None}, dict[str, int | str])

    def test_ambiguity_ends_a_union(self) -> None:
        with pytest.raises(AmbiguousSubclassException):
            dataconf.dict({"v": {"x": 1}}, dict[str, Base | dict[str, int]])

    def test_ambiguity_ends_an_interface(self) -> None:
        class P:
            pass

        @dataclass
        class One(P):
            v: Base

        @dataclass
        class Two(P):
            v: dict[str, int]

        for ftype in (P, One | Two):
            with pytest.raises(AmbiguousSubclassException, match=r"at \.p\.v"):
                dataconf.dict({"p": {"v": {"x": 1}}}, dict[str, ftype])
        conf = {"_type": "Two", "v": {"x": 1}}
        assert dataconf.dict(conf, P) == Two({"x": 1})

    def test_error_of_the_class_ends_the_load(self) -> None:
        class P:
            pass

        @dataclass
        class Positive(P):
            a: int

            def __post_init__(self) -> None:
                if self.a < 0:
                    raise ValueError("a must be positive")

        @dataclass
        class Other(P):
            a: int
            b: int = 1

        for ftype in (Positive, Positive | None, Positive | Other, P):
            with pytest.raises(ValueError, match="^a must be positive$"):
                dataconf.dict({"k": {"a": -1}}, dict[str, ftype])
        assert dataconf.dict({"k": {"a": 1}}, dict[str, Positive | None]) == {
            "k": Positive(1)
        }

    def test_type_chooses_in_a_union(self) -> None:
        for name in ("Second", "test_parse.Second"):
            conf = {"v": {"_type": name, "x": 1}}
            for ftype in (First | Second, Second, Second | None, Leaf | Base):
                assert dataconf.dict(conf, dict[str, ftype]) == {"v": Second(1)}

    @pytest.mark.parametrize("ignore_unexpected", [False, True])
    def test_type_that_names_another_class(self, ignore_unexpected: bool) -> None:
        conf = {"_type": "Zzz", "x": 1}
        for ftype in (First, First | Second, First | None):
            with pytest.raises(TypeConfigException, match="_type.*'Zzz'"):
                dataconf.dict(
                    {"v": conf}, dict[str, ftype], ignore_unexpected=ignore_unexpected
                )
        for empty in ("", None):
            assert dataconf.dict({"_type": empty, "x": 1}, First) == First(1)

    def test_field_named_type_is_data(self) -> None:
        Row = make_dataclass("Row", [("_type", str | None, None)])
        for value in ("Zzz", "", None):
            assert dataconf.dict({"_type": value}, Row) == Row(value)

    @pytest.mark.parametrize(
        "name",
        ["First", "test_parse.First", "tests.test_parse.First"],
    )
    def test_type_names_a_subclass(self, name: str) -> None:
        assert dataconf.dict({"_type": name, "x": 1}, Base) == First(x=1)

    @pytest.mark.parametrize("name", ["irst", "parse.First", "Zzz", 3])
    def test_type_names_no_subclass(self, name: Any) -> None:
        with pytest.raises(TypeConfigException, match=f"named {name!r}"):
            dataconf.dict({"_type": name, "x": 1}, Base)

    @pytest.mark.parametrize("name", ["", None])
    def test_empty_type_selects_nothing(self, name: Any) -> None:
        assert dataconf.dict({"_type": name, "area_code": 1}, Coded) == Area(1)

    def test_type_is_compared_whole(self) -> None:
        class P:
            pass

        @dataclass
        class Impl(P):
            x: int

        @dataclass
        class OtherImpl(P):
            x: int

        assert dataconf.dict({"_type": "Impl", "x": 1}, P) == Impl(x=1)

    def test_parse_failure_rules_out_one_subclass(self) -> None:
        class P:
            pass

        @dataclass
        class DA(P):
            when: datetime

        @dataclass
        class DB(P):
            when: str

        assert dataconf.dict({"when": "soon"}, P) == DB(when="soon")
        with pytest.raises(TypeConfigException, match="cannot parse"):
            dataconf.dict({"_type": "DA", "when": "soon"}, P)

    def test_ignore_unexpected_keeps_the_deciding_key(self) -> None:
        class P:
            pass

        @dataclass
        class A(P):
            file_path: str
            sep: str = ","

        @dataclass
        class B(P):
            file_path: str
            engine: str

        conf = {"file_path": "a", "engine": "auto"}
        assert dataconf.dict(conf, P, ignore_unexpected=True) == B("a", "auto")
        assert dataconf.dict(
            {"file_path": "a", "extra": 1}, P, ignore_unexpected=True
        ) == A("a")
        with pytest.raises(AmbiguousSubclassException):
            dataconf.dict({**conf, "extra": 1}, P, ignore_unexpected=True)
        with pytest.raises(AmbiguousSubclassException):
            dataconf.dict({"x": 1}, Base, ignore_unexpected=True)

    def test_tree_is_read_once(self) -> None:
        reads = []

        class Node:
            pass

        class Rule:
            pass

        @dataclass
        class Group(Node):
            children: list[Node]
            title: str

        @dataclass
        class Section(Node):
            children: list[Node]
            name: str

        @dataclass
        class And(Rule):
            children: list[Rule]
            kind: Literal["and"]

        @dataclass
        class Or(Rule):
            children: list[Rule]
            kind: Literal["or"]

        @dataclass
        class End(Node, Rule):
            end: int

            def __post_init__(self) -> None:
                reads.append(self.end)

        def tree(end: dict) -> dict:
            for i in range(12):
                end = {"children": [end], ("name", "title")[i % 2]: "n"}
            return end

        def rules(end: dict) -> dict:
            for i in range(12):
                end = {"children": [end], "kind": ("and", "or")[i % 2]}
            return end

        for ftype, build in (
            (Node, tree),
            (Group | Section | End, tree),
            (Rule, rules),
        ):
            reads.clear()
            dataconf.dict(build({"end": 1}), ftype)
            assert reads == [1]
            for end in ({"end": "x"}, {"ends": 1}):
                with pytest.raises(TypeConfigException) as e:
                    dataconf.dict(build(end), ftype)
                assert len(str(e.value)) < 15_000

    def test_keys_are_checked_before_values(self) -> None:
        for ignore_unexpected in (False, True):
            conf = {"v": {"x": "text", "zeta": 1, "alpha": 2, "mid": 3}}
            with pytest.raises(
                TypeConfigException if ignore_unexpected else UnexpectedKeysException,
                match=r"\.v\.x" if ignore_unexpected else '"zeta, alpha, mid"',
            ):
                dataconf.dict(
                    conf, dict[str, First], ignore_unexpected=ignore_unexpected
                )

    def test_class_defined_again_replaces_the_former(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        module = ModuleType("defined_again")
        monkeypatch.setitem(sys.modules, module.__name__, module)

        def run(cell: str) -> None:
            exec(f"from dataclasses import dataclass\n{cell}", vars(module))  # noqa: S102

        run("class P: ...\nclass Other(P): ...")
        for slots in (False, True):
            impl = f"@dataclass(slots={slots})\nclass Impl(P):\n    x: int = "
            under = f"@dataclass(slots={slots})\nclass Under(Impl):\n    y: int = 0"
            former = []
            run(impl + "1")
            run(under)
            former += [module.Impl, module.Under]
            run(impl + "2")
            for conf in ({}, {"_type": "Impl"}):
                assert type(dataconf.dict(conf, module.P)) is module.Impl
            # Nothing has replaced the subclass of the former definition.
            assert type(dataconf.dict({"y": 1}, module.P)) is former[1]
            run(under)
            assert type(dataconf.dict({"y": 1}, module.P)) is module.Under
            former.append(module.Impl)
            run(impl.replace("(P)", "(Other)") + "3")
            assert dataconf.dict({"_type": "Impl"}, module.P) == module.Impl(3)

    @pytest.mark.parametrize("slots", [False, True])
    def test_classes_of_one_name_made_by_a_function(self, slots: bool) -> None:
        class P:
            pass

        def define(name: str) -> type:
            @dataclass(slots=slots)
            class Impl(P):
                __annotations__ = {name: int}

            return Impl

        made = [define(name) for name in ("a", "b")]
        made += [
            make_dataclass("Made", [(name, int)], bases=(P,), slots=slots)
            for name in ("c", "d")
        ]
        for clazz, name in zip(made, "abcd"):
            assert dataconf.dict({name: 1}, P) == clazz(1)
        twins = [define("e"), define("e")]
        with pytest.raises(AmbiguousSubclassException):
            dataconf.dict({"e": 1}, P)
        assert len(twins) == 2

    def test_slots_subclass_is_one_subclass(self) -> None:
        class P:
            pass

        @dataclass(slots=True)
        class S(P):
            x: int

        assert dataconf.dict({"x": 1}, P) == S(x=1)
        assert dataconf.dict({"_type": "S", "x": 1}, P) == S(x=1)

    def test_subclass_of_a_subclass(self) -> None:
        class P:
            pass

        class Plain(P):
            pass

        @dataclass
        class Mid(P):
            x: int

        @dataclass
        class Under(Plain):
            x: int
            y: int

        @dataclass
        class Deep(Mid):
            z: int = 0

            def __post_init__(self) -> None:
                if self.x < 0:
                    raise ValueError("x must be positive")

        assert dataconf.dict({"x": 1, "y": 2}, P) == Under(1, 2)
        assert dataconf.dict({"x": 1, "z": 2}, P) == Deep(1, 2)
        # The nearest subclass that fits counts.
        assert dataconf.dict({"x": -1}, P) == Mid(-1)
        assert dataconf.dict({"_type": "Deep", "x": 1}, P) == Deep(1)
        with pytest.raises(TypeConfigException, match="(?s)Mid.*Deep.*Under"):
            dataconf.dict({"w": 1}, P)
        for value in (Mid(1), Under(1, 2), Deep(1)):
            A = make_dataclass("A", [("v", P)])
            assert loads(dataconf.dumps(A(value), out="json"), A) == A(value)

    def test_subclass_with_two_parents_is_one_subclass(self) -> None:
        class P:
            pass

        class Left(P):
            pass

        class Right(P):
            pass

        @dataclass
        class Both(Left, Right):
            x: int

        assert dataconf.dict({"x": 1}, P) == Both(1)

    def test_abstract_dataclass_is_never_built(self) -> None:
        class P:
            pass

        @dataclass
        class Abstract(P, ABC):
            x: int

            @abstractmethod
            def run(self) -> None: ...

        @dataclass
        class Concrete(Abstract):
            def run(self) -> None: ...

        conf = {"v": {"x": 1}}
        assert dataconf.dict(conf, dict[str, Abstract | First]) == {"v": First(1)}
        assert dataconf.dict(conf, dict[str, P]) == {"v": Concrete(1)}
        given = {"v": Concrete(1)}
        assert dataconf.dict(given, dict[str, Abstract | First]) == given
        for ftype in (Abstract, Abstract | None):
            with pytest.raises(TypeConfigException, match=r"abstract.* at \.v"):
                dataconf.dict(conf, dict[str, ftype])

    def test_absent_section_of_an_abstract_dataclass(self) -> None:
        @dataclass
        class Abstract(ABC):
            x: int = 1

            @abstractmethod
            def run(self) -> None: ...

        @dataclass
        class App:
            db: Abstract

        @dataclass
        class Other:
            y: int = 2

        with pytest.raises(TypeConfigException, match=r"abstract.* at \.db"):
            dataconf.dict({}, App)
        assert dataconf.dict({"u": {}}, dict[str, App | Other]) == {"u": Other()}


class TestErrors:
    @pytest.mark.parametrize(
        "ftype,value,place",
        [
            (tuple[int, int], [1], r"at \.v"),
            (tuple[()], [1], r"at \.v"),
            (tuple[int, int], None, r"tuple at \.v"),
            (timedelta, "P1Y", r"at \.v"),
            (timedelta, relativedelta(months=1), r"at \.v"),
            (tuple[int, str, ...], [1], r"at \.v"),
            (list[dict[str, int]], [{"n": "x"}], r"at \.v\[0\]\.n"),
        ],
    )
    def test_message_has_the_path(self, ftype: Any, value: Any, place: str) -> None:
        with pytest.raises(Exception, match=place):
            dataconf.dict({"v": value}, dict[str, ftype])

    def test_message_names_no_internal_class(self) -> None:
        for ftype in (int, int | str, Level, list[int]):
            with pytest.raises(TypeConfigException, match="got <class 'dict'>$"):
                dataconf.multi.string("a = 1").string("b = 1").on(ftype)

    def test_bytes_key_that_is_not_utf8(self) -> None:
        with pytest.raises(ParseException, match=r"not UTF-8 text at \.d$"):
            dataconf.dict({"d": {b"\xff": 1}}, Any)

    @pytest.mark.parametrize(
        "text",
        [
            "n: 2020-13-45",
            "n: !!int foo",
            "n: !!bool foo",
            "n: !!timestamp foo",
            "n: !!int ''",
        ],
    )
    def test_yaml_scalar_errors(self, text: str) -> None:
        with pytest.raises(ParseException):
            loads(text, Any, loader=dataconf.YAML)

    @pytest.mark.parametrize("text", ["a = [1]\na.b = 2", "a = [1]\na +="])
    def test_hocon_values_that_do_not_combine(self, text: str) -> None:
        with pytest.raises(ParseException):
            loads(text, Any)

    def test_hocon_syntax_error_has_a_position(self) -> None:
        with pytest.raises(ParseException, match="line 2 character"):
            loads("a = 1\nb = {", Any)

    @pytest.mark.parametrize("suffix", ["hocon", "json", "yaml", "toml", "properties"])
    def test_bytes_that_are_not_utf8(
        self, suffix: str, tmp_path: Path, httpserver: HTTPServer
    ) -> None:
        content = b'a = "\xe9"'
        path = tmp_path / f"conf.{suffix}"
        path.write_bytes(content)
        httpserver.expect_request(f"/conf.{suffix}").respond_with_data(content)
        with pytest.raises(ParseException):
            file(str(path), Any)
        with pytest.raises(ParseException):
            url(httpserver.url_for(f"/conf.{suffix}"), Any)

    def test_several_mistakes_are_given_at_once(self) -> None:
        @dataclass
        class Db:
            host: str
            port: int

        @dataclass
        class App:
            name: str
            db: Db
            servers: tuple[Db, ...]
            limits: dict[int, int]

        db = {"host": "a", "port": 1}
        good = {"name": "a", "db": db, "servers": [db], "limits": {"1": 1}}
        assert dataconf.dict(good, App).limits == {1: 1}
        conf = {
            "db": {"host": 1, "prot": 1},
            "servers": [db, {"host": "b", "port": "x"}, {"host": [], "port": 1}],
            "limits": {"x": "y", "1": 1},
            "extra": 1,
        }
        with pytest.raises(MalformedConfigException) as e:
            dataconf.dict(conf, App)
        assert str(e.value) == (
            "several mistakes:\n"
            f'- expected type {App} at root, no field "name" found\n'
            f'- unexpected key(s) "extra" detected for type {App} at root\n'
            f'- expected type {Db} at .db, no field "port" found\n'
            f'- unexpected key(s) "prot" detected for type {Db} at .db\n'
            "- expected type <class 'str'> at .db.host, got <class 'int'>\n"
            "- expected type <class 'int'> at .servers[1].port, got <class 'str'>\n"
            "- expected type <class 'str'> at .servers[2].host, got <class 'list'>\n"
            "- expected type <class 'int'> at key 'x' of .limits, got <class 'str'>\n"
            "- expected type <class 'int'> at .limits.x, got <class 'str'>"
        )

    def test_first_mistake_gives_the_kind(self) -> None:
        mistakes = [
            (int, "x", TypeConfigException),
            (date, "x", ParseException),
            (list[int], None, MalformedConfigException),
            (First, {"x": 1, "y": 1}, UnexpectedKeysException),
            (list, [1], MissingTypeException),
        ]
        for ftype, value, kind in mistakes:
            for other, wrong, _ in mistakes:
                conf = {"k": {"a": [value], "b": [wrong]}}
                clazz = make_dataclass("C", [("a", list[ftype]), ("b", list[other])])
                with pytest.raises(kind, match="^several mistakes:") as e:
                    dataconf.dict(conf, dict[str, clazz])
                assert type(e.value) is kind
                assert ".k.a[0]" in str(e.value)
                assert ".k.b[0]" in str(e.value)

    def test_load_stops_after_many_mistakes(self) -> None:
        last = "more may follow, the load stops after 100 mistakes"
        for ftype in (list[int], list[int] | None):
            for wrong, more in ((99, False), (100, True), (1000, True)):
                with pytest.raises(TypeConfigException) as e:
                    dataconf.dict({"a": [1, *["x"] * wrong]}, dict[str, ftype])
                text = str(e.value)
                assert " at .a[0]," not in text
                assert " at .a[1]," in text
                assert text.count(" at .a[") == min(wrong, 100)
                assert text.endswith(f"- {last}") == more
        # The limit holds for the parts of a value together.
        conf = {name: ["x"] * 60 for name in "abc"}
        with pytest.raises(TypeConfigException) as e:
            dataconf.dict(conf, dict[str, list[int]])
        assert str(e.value).count(" got ") == 100
        assert str(e.value).count(last) == 1
        # Nor does it start again in each optional section.
        conf = [[["x"] * 9] * 9] * 9
        clazz = list[list[list[int] | None] | None]
        with pytest.raises(TypeConfigException) as e:
            dataconf.dict({"a": conf}, dict[str, clazz])
        assert str(e.value).count(" got ") == 100
        assert str(e.value).endswith(last)
        assert str(e.value).count(last) == 1

    def test_several_mistakes_of_one_candidate(self) -> None:
        class P:
            pass

        @dataclass
        class Impl(P):
            a: int
            b: int

        conf = {"v": {"a": "x", "b": "y"}}
        for ftype in (Impl | None, P, Annotated[P, 1] | None):
            with pytest.raises(TypeConfigException) as e:
                dataconf.dict(conf, dict[str, ftype])
            for name in "ab":
                assert f"- expected type <class 'int'> at .v.{name}," in str(e.value)

        @dataclass
        class Other(P):
            a: int
            b: int

        for ftype in (Impl | Other, P):
            with pytest.raises(TypeConfigException) as e:
                dataconf.dict(conf, dict[str, ftype])
            assert str(e.value).count(" at .v.a,") == 2
            assert " at .v.b," not in str(e.value)
        with pytest.raises(TypeConfigException, match=r"(?s)\.v\.a,.*\.v\.b,"):
            dataconf.dict({"v": conf["v"] | {"_type": "Other"}}, dict[str, P])

    def test_mistakes_met_before_an_error_of_the_class(self) -> None:
        @dataclass
        class Positive:
            a: int

            def __post_init__(self) -> None:
                if self.a < 0:
                    raise ValueError("a must be positive")

        def fail() -> int:
            raise ValueError("no default")

        wrong = {"a": "x"}
        with pytest.raises(TypeConfigException, match=r"^expected type .* at \.k\.a,"):
            dataconf.dict({"k": wrong, "l": {"a": -1}}, dict[str, Positive])
        with pytest.raises(ValueError, match="^a must be positive$"):
            dataconf.dict({"k": {"a": -1}, "l": wrong}, dict[str, Positive])
        clazz = make_dataclass(
            "C", [("a", int), ("b", int, field(default_factory=fail))]
        )
        with pytest.raises(MalformedConfigException, match='no field "a" found$'):
            dataconf.dict({}, clazz)

        @dataclass
        class Stop:
            a: int
            p: Positive | None = None

            def __post_init__(self) -> None:
                raise SystemExit if self.a else KeyboardInterrupt

        conf = {"k": {"a": "x", "p": {"a": -1}}, "l": {"a": 1}, "m": {"a": [1]}}
        with pytest.raises(TypeConfigException, match=r"(?s) \.k\.a,.* \.m\.a,"):
            dataconf.dict(conf, dict[str, Stop])
        with pytest.raises(KeyboardInterrupt):
            dataconf.dict(conf | {"l": {"a": 0}}, dict[str, Stop])

    def test_default_is_left_at_its_first_mistake(self) -> None:
        for conf, kind in (
            ({}, MalformedConfigException),
            ({"a": "x"}, TypeConfigException),
            ({"a": 1}, TypeConfigException),
        ):
            with pytest.raises(kind) as e:
                dataconf.dict(conf, Twice)
            assert str(e.value).count(f"{Twice} at .left, ") == 1
            assert " at .left.left" not in str(e.value)
        with pytest.raises(TypeConfigException, match=r" at \.left\.a, ") as e:
            dataconf.dict({}, Endless)
        assert str(e.value).count("\n") == 1

    def test_classes_that_a_metaclass_compares(self) -> None:
        class Named(type):
            def __eq__(cls, other: object) -> bool:
                return getattr(other, "__name__", None) == cls.__name__

            __hash__ = None

        @dataclass
        class Same(metaclass=Named):
            a: int

        fields = [("x", Same)]

        @dataclass
        class Same(metaclass=Named):
            b: int

        clazz = make_dataclass("C", [*fields, ("y", Same)])
        loaded = dataconf.dict({"x": {"a": 1}, "y": {"b": 2}}, clazz)
        assert (loaded.x.a, loaded.y.b) == (1, 2)

    def test_mistakes_of_one_candidate_with_ignored_keys(self) -> None:
        clazz = make_dataclass("C", [("a", list), ("b", dict[str, int])])
        conf = {"v": {"a": [1], "b": {"p": "x"}, "c": 1}}
        with pytest.raises(MissingTypeException, match=r"(?s) \.v\.a:.* \.v\.b\.p,"):
            dataconf.dict(conf, dict[str, clazz | None], ignore_unexpected=True)

    def test_annotations_are_read_once_in_a_load(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reads = []
        hints = dataconf.annotations.get_type_hints
        monkeypatch.setattr(
            dataconf.annotations,
            "get_type_hints",
            lambda c, **kwargs: reads.append(c) or hints(c, **kwargs),
        )
        conf = {"v": [{"x": 1}] * 50}
        for _ in range(2):
            reads.clear()
            dataconf.dict(conf, dict[str, list[First]])
            assert reads == [First]

    def test_class_named_after_the_first_load(self, monkeypatch) -> None:
        module = ModuleType("named_later")
        monkeypatch.setitem(sys.modules, module.__name__, module)
        code = "from dataclasses import dataclass\n@dataclass\nclass A:\n    b: 'B'"
        exec(code, vars(module))  # noqa: S102
        with pytest.raises(TypeConfigException, match="unresolved"):
            dataconf.dict({"b": 1}, module.A)
        module.B = int
        assert dataconf.dict({"b": 1}, module.A) == module.A(1)
