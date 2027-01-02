from __future__ import annotations

import sys
from dataclasses import InitVar
from dataclasses import dataclass
from dataclasses import field
from dataclasses import make_dataclass
from typing import ClassVar

import pytest

import dataconf
from dataconf import loads
from dataconf import multi
from dataconf.exceptions import TypeConfigException


@dataclass
class Nested:
    value: str


@dataclass
class Config:
    name: str
    count: int
    nested: Nested
    tags: list[str]
    maybe: str | None = None


@dataclass
class NestedOpt:
    c: str | None
    a: str = "a"


@dataclass
class Implicit:
    n: NestedOpt


@dataclass
class ForwardHolder:
    child: ForwardChild


@dataclass
class ForwardChild:
    x: int


class TestPostponedAnnotations:
    def test_simple(self) -> None:
        conf = """
        name = hello
        count = 1
        nested { value = x }
        tags = [a, b]
        """
        assert loads(conf, Config) == Config(
            name="hello",
            count=1,
            nested=Nested(value="x"),
            tags=["a", "b"],
            maybe=None,
        )

    def test_optional_present(self) -> None:
        conf = """
        name = hello
        count = 1
        nested { value = x }
        tags = []
        maybe = y
        """
        assert loads(conf, Config).maybe == "y"

    def test_implicit_optional_nested(self) -> None:
        assert loads("", Implicit) == Implicit(n=NestedOpt(c=None, a="a"))

    def test_forward_ref(self) -> None:
        assert loads("child { x = 1 }", ForwardHolder) == ForwardHolder(
            child=ForwardChild(x=1)
        )

    def test_cli(self) -> None:
        @dataclass
        class BasicClass:
            qwer: str

        assert multi.cli(["prog", "--qwer", "one"]).on(BasicClass) == BasicClass(
            qwer="one"
        )
        assert dataconf.dict({"qwer": "one"}, BasicClass) == BasicClass(qwer="one")

    def test_unknown_annotation_blames_its_own_field(self) -> None:
        @dataclass
        class Local:
            x: int

        @dataclass
        class A:
            name: str
            nested: Nested
            child: Local

        conf = {"name": "a", "nested": {"value": "x"}, "child": {"x": 1}}
        with pytest.raises(TypeConfigException, match=r"'Local' at \.child$"):
            dataconf.dict(conf, A)

    def test_unknown_annotation_in_a_list(self) -> None:
        @dataclass
        class A:
            xs: list["Unknown"]  # noqa: F821, UP037

        with pytest.raises(TypeConfigException, match=r"Unknown.* at \.xs$"):
            dataconf.dict({"xs": [1]}, A)

    def test_annotation_that_is_no_expression(self) -> None:
        @dataclass
        class A:
            a: int
            x: "some text" = None

        with pytest.raises(TypeConfigException, match=r"some text.* at \.x$"):
            dataconf.dict({"a": 1, "x": 2}, A)

    def test_annotation_that_raises(self) -> None:
        for text in ("{}['port']", "[][0]", "1 / 0"):
            A = make_dataclass("A", [("a", "int"), ("x", text)])
            with pytest.raises(TypeConfigException, match=r"unresolved.* at \.x$"):
                dataconf.dict({"a": 1, "x": 2}, A)

    def test_annotation_of_any_class(self) -> None:
        @dataclass
        class A:
            a: type

        with pytest.raises(TypeConfigException, match=r"at \.a, got"):
            dataconf.dict({"a": {"b": 1}}, A)

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="PEP 695")
    def test_alias_of_an_unknown_name(self) -> None:
        scope = {}
        exec("type Bad = Missing", scope)  # noqa: S102
        for ftype in (scope["Bad"], scope["Bad"] | None):
            with pytest.raises(TypeConfigException, match=r"'Bad' at \.a"):
                dataconf.dict({"a": 1}, make_dataclass("A", [("a", ftype)]))

    def test_unknown_annotation_on_a_field_never_read(self) -> None:
        @dataclass
        class A:
            name: str
            shared: ClassVar[Unknown] = None  # noqa: F821
            computed: Unknown = field(init=False, default=None)  # noqa: F821

        assert dataconf.dict({"name": "a"}, A) == A(name="a")

    def test_absent_initvar_with_an_unknown_annotation(self) -> None:
        @dataclass
        class A:
            port: int
            db: InitVar[Missing] = None  # noqa: F821
            seen: list = field(init=False, default_factory=list)

            def __post_init__(self, db: object) -> None:
                self.seen = [db]

        assert dataconf.dict({"port": 1}, A).seen == [None]
        with pytest.raises(TypeConfigException, match=r"unresolved .* at \.db$"):
            dataconf.dict({"port": 1, "db": 2}, A)

    def test_initvar(self) -> None:
        @dataclass
        class A:
            x: InitVar[int]
            y: int = field(init=False)

            def __post_init__(self, x: int) -> None:
                self.y = x

        assert dataconf.dict({"x": 1}, A).y == 1
