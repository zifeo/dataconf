import json
import math
import os
import re
import subprocess
import sys
from collections.abc import Mapping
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
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from typing import Final
from typing import Literal
from typing import NewType
from uuid import UUID

import pytest
from dateutil.relativedelta import MO
from dateutil.relativedelta import relativedelta
from pyhocon import ConfigFactory
from pytest_httpserver import HTTPServer

import dataconf
from dataconf import dumps
from dataconf import loads
from dataconf.exceptions import MalformedConfigException
from dataconf.exceptions import ParseException
from dataconf.exceptions import TypeConfigException
from dataconf.exceptions import UnexpectedKeysException
from dataconf.main import parse
from dataconf.utils import __cli_parse as cli_parse
from dataconf.utils import __env_vars_parse as env_parse
from tests.conftest import file_handler
from tests.test_parse import Base
from tests.test_parse import First
from tests.test_parse import InputType
from tests.test_parse import Leaf
from tests.test_parse import Second
from tests.test_parse import StringImpl

UserId = NewType("UserId", int)


class Color(Enum):
    RED = "red"
    GREEN = 2


@dataclass
class Simple:
    hello: str
    foo: list[str]


class TestFuzzFixes:
    def test_optional_does_not_swallow(self) -> None:
        @dataclass
        class A:
            x: str | None

        with pytest.raises(TypeConfigException):
            dataconf.dict({"x": 1.5}, A)

    def test_list_none_union(self) -> None:
        @dataclass
        class A:
            xs: list[str] | None = None

        assert dataconf.dict({}, A) == A(xs=None)
        assert dataconf.dict({"xs": None}, A) == A(xs=None)
        assert loads("xs = null", A) == A(xs=None)

    def test_str_not_a_list(self) -> None:
        @dataclass
        class A:
            x: list[str]

        with pytest.raises(TypeConfigException):
            dataconf.dict({"x": "ab"}, A)

    def test_empty_fixed_tuple(self) -> None:
        @dataclass
        class A:
            x: tuple[int, str]

        with pytest.raises(MalformedConfigException):
            dataconf.dict({"x": []}, A)

    def test_dict_none_required(self) -> None:
        @dataclass
        class A:
            x: dict[str, int]

        with pytest.raises(MalformedConfigException):
            dataconf.dict({"x": None}, A)

    def test_empty_yaml_defaults(self) -> None:
        @dataclass
        class A:
            a: str = "x"

        assert loads("", A, loader=dataconf.YAML) == A()
        assert loads("", A, loader="yaml") == A()

    def test_strict_false_hocon(self) -> None:
        @dataclass
        class A:
            n: int

        assert loads('n = "1"', A, strict=False) == A(n=1)

    def test_date_field(self) -> None:
        @dataclass
        class A:
            d: date

        assert dataconf.dict({"d": "2000-01-01"}, A) == A(d=date(2000, 1, 1))
        assert loads("d = 2000-01-01", A, loader=dataconf.TOML) == A(d=date(2000, 1, 1))

    def test_timedelta_native(self) -> None:
        @dataclass
        class A:
            d: timedelta

        assert dataconf.dict({"d": timedelta(milliseconds=2)}, A) == A(
            d=timedelta(milliseconds=2)
        )
        assert loads("d = 2s", A) == A(d=timedelta(seconds=2))

    def test_enum_name_and_value(self) -> None:
        @dataclass
        class A:
            c: Color

        assert dataconf.dict({"c": "RED"}, A) == A(c=Color.RED)
        assert dataconf.dict({"c": "red"}, A) == A(c=Color.RED)
        assert dataconf.dict({"c": 2}, A) == A(c=Color.GREEN)

    def test_properties_list_indexes(self) -> None:
        text = "hello = bonjour\nfoo.0 = bar\n"
        assert loads(text, Simple) == Simple(hello="bonjour", foo=["bar"])

    def test_env_nested_list_no_spare(self) -> None:
        assert env_parse("P", {"P_LSLS_0_0": "f", "P_LSLS_0_1": "g"}) == {
            "lsls": [["f", "g"]]
        }

    def test_env_list_10(self) -> None:
        data = env_parse("P", {f"P_LS_{i}": str(i) for i in range(11)})
        assert data == {"ls": [str(i) for i in range(11)]}

    def test_env_compose_without_parent(self) -> None:
        assert env_parse("P", {"P_A_80": "2"}) == {"a_80": "2"}

    def test_env_nest_under_scalar(self) -> None:
        with pytest.raises(ParseException):
            env_parse("P", {"P_A": "1", "P_A__B": "2"})

    def test_implicit_optional_keeps_default(self) -> None:
        @dataclass
        class Nested:
            c: str | None = "hello"
            a: str = "a"

        @dataclass
        class Outer:
            n: Nested

        assert loads("", Outer) == Outer(n=Nested())

    def test_init_false(self) -> None:
        @dataclass
        class A:
            a: str
            b: int = field(init=False, default=9)

        assert dataconf.dict({"a": "x"}, A) == A(a="x")

    def test_initvar_default(self) -> None:
        @dataclass
        class A:
            a: str
            x: InitVar[int] = 0

            def __post_init__(self, x: int):
                self.x = x

        got = dataconf.dict({"a": "x"}, A)
        assert got.a == "x"
        assert got.x == 0
        assert dataconf.dict({"a": "x", "x": 1}, A).x == 1

    def test_union_dataclasses(self) -> None:
        @dataclass
        class A:
            x: int

        @dataclass
        class B:
            y: str

        @dataclass
        class C:
            v: A | B

        assert dataconf.dict({"v": {"y": "hello"}}, C) == C(v=B(y="hello"))

    def test_newtype_uuid_bytes(self) -> None:
        @dataclass
        class A:
            u: UserId
            id: UUID
            raw: bytes

        got = dataconf.dict(
            {"u": 7, "id": "12345678-1234-5678-1234-567812345678", "raw": "hi"},
            A,
        )
        assert got.u == 7
        assert got.id.int
        assert got.raw == b"hi"

    def test_dump_tuple_json_yaml(self) -> None:
        @dataclass
        class A:
            v: tuple[str, int]
            p: Path
            when: datetime
            d: timedelta

        original = A(
            v=("a", 1),
            p=Path("/tmp/x"),
            when=datetime(2000, 1, 1, 20, tzinfo=UTC),
            d=timedelta(days=1, hours=2),
        )
        for fmt in ("hocon", "yaml", "json", "toml"):
            text = dumps(original, out=fmt)
            loader = {
                "hocon": dataconf.HOCON,
                "yaml": dataconf.YAML,
                "json": dataconf.HOCON,
                "toml": dataconf.TOML,
            }[fmt]
            assert loads(text, A, loader=loader) == original

    def test_yaml_keeps_list_null(self) -> None:
        @dataclass
        class A:
            xs: list[str | None]

        text = dumps(A(xs=["a", None, "b"]), out="yaml")
        assert loads(text, A, loader=dataconf.YAML) == A(xs=["a", None, "b"])

    def test_unknown_dump_format(self) -> None:
        @dataclass
        class A:
            a: str

        with pytest.raises(ParseException, match="hocon, yaml, json, properties, toml"):
            dumps(A(a="x"), out="xml")
        with pytest.raises(ParseException, match="out format"):
            dumps(A(a={1j}), out="")
        for out in (9, None, b"json", ["json"], 1.5):
            with pytest.raises(ParseException, match="hocon, yaml, json"):
                dumps(A(a="x"), out=out)

    def test_dump_format_in_any_case(self) -> None:
        original = Simple(hello="bonjour", foo=["bar"])
        assert dumps(original, out="JSON") == dumps(original, out="json")

    def test_dump_format_by_constant(self, tmp_path: Path) -> None:
        original = Simple(hello="bonjour", foo=["bar"])
        for name in ("hocon", "yaml", "toml"):
            constant = getattr(dataconf, name.upper())
            assert dumps(original, out=constant) == dumps(original, out=name)
        path = tmp_path / "conf.yaml"
        dataconf.dump(path, original, out=dataconf.YAML)
        assert dataconf.load(path, Simple) == original

    def test_empty_multi(self) -> None:
        @dataclass
        class A:
            a: str = "x"

        assert dataconf.multi.on(A) == A()

    def test_ignore_unexpected_persists(self) -> None:
        @dataclass
        class A:
            a: str

        assert dataconf.multi.string(
            "a = hello\nb = extra", ignore_unexpected=True
        ).string("a = later").on(A) == A(a="later")

    def test_multi_does_not_mutate(self) -> None:
        @dataclass
        class A:
            n: int

        base = dataconf.multi.string("n = 1")
        assert base.dict({"n": 2}).on(A) == A(n=2)
        assert base.on(A) == A(n=1)

    def test_relativedelta_hocon_dump(self) -> None:
        @dataclass
        class A:
            a: relativedelta

        original = A(a=relativedelta(years=1, months=2, days=3, hours=4))
        text = dumps(original, out="hocon")
        assert loads(text, A) == original

    def test_empty_tuple_type(self) -> None:
        @dataclass
        class A:
            x: tuple[()]

        assert dataconf.dict({"x": []}, A) == A(x=())
        with pytest.raises(MalformedConfigException):
            dataconf.dict({"x": [1]}, A)

    def test_literal_rejects_bool_for_int(self) -> None:
        @dataclass
        class A:
            x: Literal[1]

        with pytest.raises(TypeConfigException):
            dataconf.dict({"x": True}, A)

    def test_union_list_or_str(self) -> None:
        @dataclass
        class A:
            x: list[str] | str

        assert dataconf.dict({"x": "ab"}, A) == A(x="ab")
        assert dataconf.dict({"x": ["a", "b"]}, A) == A(x=["a", "b"])

    def test_yaml_suffix_case(self, tmp_path: Path) -> None:
        dest = tmp_path / "simple.YAML"
        dest.write_text(Path("confs/simple.yaml").read_text())
        assert dataconf.file(str(dest), Simple) == Simple(hello="bonjour", foo=["bar"])

    def test_url_loader_override(self, httpserver: HTTPServer) -> None:
        httpserver.expect_request("/simple.hocon").respond_with_handler(
            file_handler("confs/simple.yaml")
        )
        assert dataconf.url(
            httpserver.url_for("/simple.hocon"), Simple, loader=dataconf.YAML
        ) == Simple(hello="bonjour", foo=["bar"])

    def test_python_module_entrypoint(self) -> None:
        env = {
            **os.environ,
            "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
        }
        help_result = subprocess.run(
            [sys.executable, "-m", "dataconf", "-h"],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        assert help_result.returncode == 0
        assert "--out" in help_result.stdout

        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "dataconf",
                "-c",
                "confs/simple.yaml",
                "-m",
                "tests.test_fuzz_fixes",
                "-d",
                "Simple",
            ],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        assert result.returncode == 0
        assert "bonjour" in result.stdout

    def test_mapping_annotation(self) -> None:
        @dataclass
        class A:
            m: Mapping[str, int]

        assert dataconf.dict({"m": {"a": 1}}, A) == A(m={"a": 1})

    def test_default_factory_dataclass_list(self) -> None:
        @dataclass
        class Nested:
            a: int = 1

        @dataclass
        class A:
            xs: list[Nested] = field(default_factory=lambda: [Nested()])

        assert dataconf.dict({}, A) == A(xs=[Nested()])

    def test_type_does_not_mutate_config(self) -> None:
        conf = ConfigFactory.from_dict(
            {"_type": "StringImpl", "name": "ada", "age": "1"}
        )
        got = parse(conf, InputType)
        assert got == StringImpl(name="ada", age="1")
        assert conf["_type"] == "StringImpl"

    def test_time_value(self) -> None:
        @dataclass
        class A:
            t: time

        assert dataconf.dict({"t": time(1, 2, 3)}, A) == A(t=time(1, 2, 3))
        assert loads('t = "01:02:03"', A) == A(t=time(1, 2, 3))

    def test_ignore_unexpected_does_not_flip_union(self) -> None:
        @dataclass
        class A:
            x: int

        @dataclass
        class B:
            x: int
            y: str

        @dataclass
        class C:
            v: A | B

        assert dataconf.dict({"v": {"x": 1, "y": "z"}}, C, ignore_unexpected=True) == C(
            v=B(x=1, y="z")
        )

    def test_bool_str_union_keeps_string(self) -> None:
        @dataclass
        class A:
            v: bool | str

        assert dataconf.dict({"v": "true"}, A) == A(v="true")
        assert dataconf.dict({"v": True}, A) == A(v=True)

    def test_empty_mapping_is_not_a_list(self) -> None:
        @dataclass
        class A:
            xs: list[str]

        with pytest.raises(TypeConfigException):
            dataconf.dict({"xs": {}}, A)

    def test_final_int(self) -> None:
        @dataclass
        class A:
            x: Final[int]

        assert dataconf.dict({"x": 3}, A) == A(x=3)

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="PEP 695")
    def test_pep695_alias(self) -> None:
        from typing import TypeAliasType

        AliasId = TypeAliasType("AliasId", int)

        @dataclass
        class A:
            u: AliasId

        assert dataconf.dict({"u": 7}, A).u == 7

    def test_env_scalar_then_index(self) -> None:
        with pytest.raises(ParseException, match="P_A_0 "):
            env_parse("P", {"P_A": "hello", "P_A_0": "world"})

    def test_empty_env_and_cli_key(self) -> None:
        with pytest.raises(ParseException, match="EMP_ .*empty"):
            env_parse("EMP", {"EMP_": "{}"})
        with pytest.raises(ParseException, match="P_A___B .*empty"):
            env_parse("P", {"P_A___B": "1"})
        with pytest.raises(ParseException, match="-- .*empty"):
            cli_parse(["--", "x"])

    def test_env_int_dict_keys_are_strings(self) -> None:
        assert env_parse("P", {"P_0": "1"}) == {"0": "1"}

    def test_env_leading_zeros_and_unicode_digits(self) -> None:
        assert env_parse("P", {"P_A_01": "x"}) == {"a_01": "x"}
        assert env_parse("P", {"P_A_\u0661": "x"}) == {"a_\u0661": "x"}

    def test_env_missing_substitution_is_parse_exception(self) -> None:
        with pytest.raises(ParseException):
            env_parse("P", {"P_NESTED_": "${MISSING_DATACONF_VAR}"})

    def test_yaml_non_str_keys(self) -> None:
        @dataclass
        class A:
            m: dict[str, int]

        assert loads("m:\n  1: 2\n", A, loader=dataconf.YAML) == A(m={"1": 2})
        assert loads("m:\n  true: 2\n", A, loader=dataconf.YAML) == A(m={"True": 2})

    def test_json_unicode_escape(self) -> None:
        @dataclass
        class A:
            s: str

        assert loads('{"s": "\\u00e9"}', A) == A(s="é")

    def test_yaml_and_toml_errors_are_parse_exception(self) -> None:
        @dataclass
        class A:
            s: str

        with pytest.raises(ParseException):
            loads(":\n:", A, loader=dataconf.YAML)
        with pytest.raises(ParseException):
            loads("s = [", A, loader=dataconf.TOML)

    def test_url_trailing_slash_yaml(self, httpserver: HTTPServer) -> None:
        @dataclass
        class A:
            hello: str
            foo: list[str]

        httpserver.expect_request("/simple.yaml/").respond_with_handler(
            file_handler("confs/simple.yaml")
        )
        got = dataconf.url(httpserver.url_for("/simple.yaml/"), A)
        assert got == A(hello="bonjour", foo=["bar"])

    def test_file_url_query_rejected(self) -> None:
        @dataclass
        class A:
            hello: str

        with pytest.raises(ParseException, match="query"):
            dataconf.url("file:///tmp/missing.yaml?x=1", A)

    def test_bytes_dump_roundtrip(self) -> None:
        @dataclass
        class A:
            raw: bytes

        original = A(raw=b"hi")
        text = dumps(original, out="json")
        assert loads(text, A) == original

    def test_dotted_dict_keys_dump(self) -> None:
        @dataclass
        class A:
            m: dict[str, int]

        original = A(m={"a.b": 1})
        text = dumps(original, out="json")
        assert json.loads(text) == {"m": {"a.b": 1}}
        hocon = dumps(original, out="hocon")
        assert "a.b" in hocon
        dumps(original, out="yaml")
        with pytest.raises(ParseException, match="cannot encode dict keys"):
            dumps(original, out="properties")

    def test_init_false_not_dumped(self) -> None:
        @dataclass
        class A:
            a: str
            b: int = field(init=False, default=9)

        text = dumps(A(a="x"), out="hocon")
        assert "b" not in text
        assert loads(text, A) == A(a="x")

    def test_toml_none_dict_value_raises(self) -> None:
        @dataclass
        class A:
            m: dict[str, str | None]

        with pytest.raises(ParseException, match="null dict values"):
            dumps(A(m={"a": None}), out="toml")

    def test_properties_quotes_and_empty_list(self) -> None:
        @dataclass
        class A:
            p: Path
            xs: list[str]
            s: str

        text = dumps(
            A(p=Path("/tmp/\tx"), xs=[], s="a=b"),
            out="properties",
        )
        assert 's = "a=b"' in text
        assert "xs = []" in text
        with pytest.raises(ParseException, match="null list items"):
            dumps(A(p=Path("x"), xs=["a", None], s="s"), out="properties")  # type: ignore[list-item]

    def test_parse_does_not_leave_type_error_from_subclasses(self) -> None:
        @dataclass
        class A:
            extra: str

        with pytest.raises(UnexpectedKeysException):
            dataconf.dict({"extra": "x", "nope": 1}, A)


class Swapped(Enum):
    A = "B"
    B = "A"
    EMPTY = None
    PAIR = (1, 2)
    HALF = 0.5
    PLAIN = "plain"


@dataclass
class Defaults:
    required: str | None
    none: str | None = None
    text: str | None = "x"
    built: list[str] | None = field(default_factory=lambda: ["x"])


NO_NULL = ["toml", "properties"]
WITH_NULL = ["hocon", "json", "yaml"]
FORMATS = WITH_NULL + NO_NULL


def through(value: object, clazz: Any, out: str) -> Any:
    return loads(dumps(value, out=out), clazz, loader=out)


class TestDump:
    @pytest.mark.parametrize("out", FORMATS)
    def test_null_that_absence_gives_is_left_out(self, out: str) -> None:
        original = Defaults(required=None)
        text = dumps(original, out=out)
        assert "required" not in text
        assert "none" not in text
        assert loads(text, Defaults, loader=out) == original

    @pytest.mark.parametrize("name", ["text", "built"])
    def test_null_over_another_default(self, name: str) -> None:
        original = Defaults(**{"required": "a", name: None})
        for out in WITH_NULL:
            assert through(original, Defaults, out) == original
        for out in NO_NULL:
            with pytest.raises(ParseException, match=f"null.*{name}"):
                dumps(original, out=out)

    @pytest.mark.parametrize(
        "value", [["a", ""], "\x01", math.inf, 'line\n"""quoted"""']
    )
    def test_hocon_reads_back(self, value: Any) -> None:
        assert through({"v": value}, dict[str, Any], "hocon") == {"v": value}

    def test_hocon_reads_back_nan(self) -> None:
        got = through({"v": math.nan}, dict[str, float], "hocon")
        assert math.isnan(got["v"])

    def test_hocon_stays_hocon_where_it_reads_back(self) -> None:
        assert dumps({"v": 1, "s": "a=${b}"}, out="hocon") == 'v = 1\ns = "a=${b}"'

    def test_properties_empty_object(self) -> None:
        for value in ({}, [{"a": 1}, {}]):
            assert through({"v": value}, dict[str, Any], "properties") == {
                "v": value if value == {} else {"0": {"a": 1}, "1": {}}
            }

    def test_properties_of_many_entries(self) -> None:
        value = {"m": {f"k{i}": i for i in range(120)}, "l": [["a"] * 60, {"b": ""}]}
        text = dumps(value, out="properties")
        assert text.splitlines()[:2] == ["m.k0 = 0", "m.k1 = 1"]
        got = loads(text, Any)
        assert got["m"] == value["m"]
        assert got["l"]["1"] == {"b": ""}
        value["m"]["k110"] = math.inf
        with pytest.raises(ParseException, match=r" at \.m\.k110$"):
            dumps(value, out="properties")

    @pytest.mark.parametrize("value", [{"a=b": 1}, {"v": math.inf}, {"v": "\x01"}])
    def test_properties_refuse_what_does_not_read_back(self, value: Any) -> None:
        with pytest.raises(ParseException):
            dumps(value, out="properties")

    @pytest.mark.parametrize(
        "out,value,place",
        [
            ("json", {"a": [b"\xff"]}, ".a[]"),
            ("json", {"a": {b"\xff": 1}}, ".a"),
            ("toml", {"a": {"b": [1, None]}}, ".a.b[]"),
            ("toml", {"a": [{"b": None}]}, ".a[].b"),
            ("properties", {"a": {"b": [1, None]}}, ".a.b[]"),
            ("properties", {"a": [{"b": None}]}, ".a[].b"),
            ("properties", {"a": {"b.c": 1}}, ".a"),
            ("properties", {"n": 1, "a": [{"b": math.inf}]}, ".a[].b"),
            ("properties", {"n": 1, "a": {"b:c": 1}}, ".a.b:c"),
            ("properties", 1, "root"),
            ("hocon", {"n": "\x01", "a": [Decimal("1E+400")]}, ".a[]"),
            ("yaml", {"a": [{1j}]}, ".a[]"),
        ],
    )
    def test_refusal_names_the_place(self, out: str, value: Any, place: str) -> None:
        with pytest.raises(ParseException, match=re.escape(f" at {place}") + "(,|:|$)"):
            dumps(value, out=out)

    @pytest.mark.parametrize("out", FORMATS)
    @pytest.mark.parametrize("member", list(Swapped))
    def test_enum_member(self, out: str, member: Swapped) -> None:
        assert through({"v": member}, dict[str, Swapped], out) == {"v": member}

    @pytest.mark.parametrize("out", FORMATS)
    def test_enum_member_of_another_type(self, out: str) -> None:
        class Root(PurePosixPath, Enum):
            DATA = "/srv/data"

        class Pair(tuple, Enum):
            ONE = (1, 2)

        for member in (Root.DATA, Pair.ONE):
            clazz = type(member)
            assert through({"v": member}, dict[str, clazz], out) == {"v": member}
            assert through({member: 1}, dict[clazz, int], out) == {member: 1}

    def test_enum_member_is_written_by_value(self) -> None:
        assert dumps({"v": Swapped.PLAIN}, out="json") == '{\n  "v": "plain"\n}\n'

    @pytest.mark.parametrize("out", FORMATS)
    @pytest.mark.parametrize(
        "value",
        [
            relativedelta(months=1, days=-1),
            relativedelta(day=1),
            relativedelta(weekday=MO),
            relativedelta(leapdays=1),
            relativedelta(days=99999999999999),
            relativedelta(days=math.nan),
            1j,
        ],
    )
    def test_value_without_text_form(self, out: str, value: Any) -> None:
        with pytest.raises(ParseException, match=r"at \.v"):
            dumps({"v": value}, out=out)

    def test_types_that_some_formats_hold(self) -> None:
        for value, held in (
            ({1}, {"yaml": "v: !!set\n  1: null\n"}),
            (
                Decimal("0.10"),
                {
                    "hocon": "v = 0.10",
                    "toml": "v = 0.10\n",
                    "properties": 'v = "0.10"\n',
                },
            ),
        ):
            for out in FORMATS:
                if out in held:
                    assert dumps({"v": value}, out=out) == held[out]
                else:
                    with pytest.raises(ParseException, match=r"at \.v"):
                        dumps({"v": value}, out=out)
        with pytest.raises(ParseException, match="set"):
            dumps({"v": {1j}}, out="yaml")

    def test_decimal_beside_text_that_needs_json(self) -> None:
        value = {"v": Decimal("0.1"), "l": ["a", ""]}
        assert through(value, Any, "hocon") == {"v": 0.1, "l": ["a", ""]}

        for digits in ("0.1234567890123456789012345", "1E+400"):
            assert dumps({"v": Decimal(digits)}, out="hocon") == f"v = {digits}"
            with pytest.raises(ParseException, match="whole"):
                dumps({"v": Decimal(digits), "l": ["a", ""]}, out="hocon")

    @pytest.mark.parametrize("out", FORMATS)
    def test_subclasses_are_written_as_their_base(self, out: str) -> None:
        class Secret(str):
            def __str__(self) -> str:
                return "***"

        class Count(int):
            pass

        class Ratio(float):
            pass

        value = {"s": Secret("a"), "n": Count(3), "r": Ratio(0.5), "b": True}
        plain = {"s": "a", "n": 3, "r": 0.5, "b": True}
        assert dumps(value, out=out) == dumps(plain, out=out)
        path = {"p": PurePosixPath("/a")}
        assert dumps(path, out=out) == dumps({"p": "/a"}, out=out)

    @pytest.mark.parametrize("value", [[1, 2], None, "text"])
    def test_toml_root_is_an_object(self, value: Any) -> None:
        with pytest.raises(ParseException, match="root"):
            dumps(value, out="toml")

    @pytest.mark.parametrize("out", FORMATS)
    def test_class_of_a_choice_loads_back(self, out: str) -> None:
        for ftype, value in (
            (Base, Second(1)),
            (Base | None, Second(1)),
            (First | Second, Second(1)),
            (First | Second | None, First(1)),
            (list[Base], [Second(1), First(1)]),
            (list[First] | list[Second], [Second(1)]),
            (dict[str, Base], {"k": Second(1)}),
            (tuple[Base, First | Second], (First(1), Second(1))),
            (tuple[Base, ...], (First(1), Second(1))),
        ):
            A = make_dataclass("A", [("v", ftype)])
            assert through(A(value), A, out) == A(value)

    def test_type_is_written_where_there_is_a_choice(self) -> None:
        full = "tests.test_parse.First"
        for ftype, value, names in (
            (First, First(1), []),
            (First | None, First(1), []),
            (First | int, First(1), []),
            (dict[str, int] | First, First(1), []),
            (Any, First(1), []),
            (tuple[First, Second], (First(1), Second(1)), []),
            (First | Second, First(1), ["First"]),
            (Base, First(1), [full]),
            (Leaf | Base, Leaf(1), ["tests.test_parse.Leaf"]),
            (Base | First, First(1), [full]),
        ):
            A = make_dataclass("A", [("v", ftype)])
            text = dumps(A(value), out="json")
            assert re.findall('"_type": "(.*)"', text) == names
        assert "_type" not in dumps([First(1)], out="json")

    def test_type_tells_two_classes_of_one_name_apart(self) -> None:
        classes = [make_dataclass("Same", [("x", int)]) for _ in range(2)]
        classes[0].__module__, classes[1].__module__ = "app.one", "app.two"
        A = make_dataclass("A", [("v", classes[0] | classes[1])])
        for clazz, name in zip(classes, ("one.Same", "two.Same")):
            text = dumps(A(clazz(1)), out="json")
            assert f'"_type": "{name}"' in text
            assert type(loads(text, A).v) is clazz

    def test_field_named_type_is_dumped_as_data(self) -> None:
        fields = [("_type", str | None, None)]
        One, Two = (make_dataclass(name, fields) for name in ("One", "Two"))
        A = make_dataclass("A", [("v", One | Two)])
        for value in ("text", None):
            assert through(A(One(value)), A, "json") == A(One(value))

    def test_failed_dump_leaves_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / "conf"
        for out, value in (("toml", [1, None]), ("json", "\ud800")):
            path.write_text("kept")
            with pytest.raises(ParseException):
                dataconf.dump(str(path), {"v": value}, out=out)
            assert path.read_text() == "kept"

    def test_text_that_utf8_cannot_hold(self, tmp_path: Path) -> None:
        path = str(tmp_path / "conf")
        for out in FORMATS:
            if out == "yaml":
                dataconf.dump(path, {"v": "\ud800"}, out=out)
                assert dataconf.load(path, Any, loader=out) == {"v": "\ud800"}
            else:
                with pytest.raises(ParseException, match="UTF-8"):
                    dataconf.dump(path, {"v": "\ud800"}, out=out)

    @pytest.mark.parametrize("out", FORMATS)
    def test_duration_keeps_its_length(self, out: str) -> None:
        for value in (
            relativedelta(years=-1, months=-2),
            relativedelta(days=1, microseconds=3),
            relativedelta(hours=-5),
        ):
            got = through({"v": value}, dict[str, relativedelta], out)["v"]
            start = datetime(2001, 1, 1)
            assert start + got == start + value

    @pytest.mark.parametrize("out", FORMATS)
    def test_keys_that_are_not_text(self, out: str) -> None:
        assert through({1: 2, None: 4}, dict[str, int], out) == {"1": 2, "None": 4}
        with pytest.raises(ParseException, match="'1'"):
            dumps({1: 1, "1": 2}, out=out)

    def test_yaml_keeps_its_own_keys(self) -> None:
        value = {2: 1, True: 1, None: 1, date(2000, 1, 1): 1}
        text = "2: 1\ntrue: 1\nnull: 1\n2000-01-01: 1\n"
        assert dumps(value, out="yaml") == text
        assert through(value, dict[str, int], "yaml") == {str(k): 1 for k in value}
        assert dumps({UUID(int=0): 1}, out="yaml") == f"{UUID(int=0)}: 1\n"

    def test_text_enum_key_keeps_its_text(self) -> None:
        class Name(str, Enum):
            A = "a"

        for out in FORMATS:
            assert through({Name.A: 1}, dict[str, int], out) == {"a": 1}

    @pytest.mark.parametrize("out", FORMATS)
    def test_keys_load_back(self, out: str) -> None:
        class Mixed(Enum):
            ONE = 1
            TEXT = "1"
            HALF = 0.5
            PAIR = (1, 2)
            NO = False

        class Name(str, Enum):
            A = "B"
            B = "A"
            C = "c"

        for ftype, keys in {
            int: [1, -2],
            bool: [True, False],
            Path: [Path("a/b")],
            UUID: [UUID(int=1)],
            bytes: [b"a"],
            date: [date(2000, 1, 1)],
            datetime: [datetime(2000, 1, 1, 20, tzinfo=UTC)],
            time: [time(20, 1)],
            timedelta: [timedelta(days=1, hours=2)],
            relativedelta: [relativedelta(months=1)],
            Color: list(Color),
            Swapped: list(Swapped),
            Mixed: list(Mixed),
            Name: list(Name),
        }.items():
            original = {k: 1 for k in keys}
            try:
                text = dumps(original, out=out)
            except ParseException:
                assert out == "properties"
                continue
            assert loads(text, dict[ftype, int], loader=out) == original

    @pytest.mark.parametrize("out", WITH_NULL + ["toml"])
    def test_key_with_a_sign_loads_back(self, out: str) -> None:
        original = {"a.b": 1, "a": 2, 'q"q': 3, "$x": 4, "a b": 5, "é": 6}
        assert through(original, dict[str, int], out) == original

    def test_encoding_does_not_follow_the_locale(self, tmp_path: Path) -> None:
        source = tmp_path / "source.yaml"
        source.write_bytes("hello: é\nfoo: [x]\n".encode())
        script = (
            "import sys, dataconf\n"
            "from tests.test_fuzz_fixes import Simple, FORMATS\n"
            "folder = sys.argv[1]\n"
            "original = Simple(hello='\\u00e9', foo=['x'])\n"
            "assert dataconf.load(folder + '/source.yaml', Simple) == original\n"
            "for out in FORMATS:\n"
            "    path = f'{folder}/dumped.{out}'\n"
            "    dataconf.dump(path, original, out=out)\n"
            "    assert dataconf.load(path, Simple) == original\n"
        )
        env = {**os.environ, "LC_ALL": "C", "PYTHONUTF8": "0"}
        env["PYTHONCOERCECLOCALE"] = "0"
        result = subprocess.run(
            [sys.executable, "-c", script, str(tmp_path)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        assert result.returncode == 0, result.stderr
        assert "é" in (tmp_path / "dumped.json").read_bytes().decode()
