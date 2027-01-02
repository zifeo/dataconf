import inspect
import os
import socket
import threading
import time
import urllib
from dataclasses import dataclass
from dataclasses import field
from datetime import timedelta
from pathlib import Path
from typing import Any
from typing import get_type_hints

import pyparsing
import pytest
from pyhocon import ConfigFactory
from pytest_httpserver import HTTPServer

import dataconf
from dataconf import multi
from dataconf.exceptions import ParseException
from dataconf.exceptions import TypeConfigException
from dataconf.exceptions import UnexpectedKeysException

EVERY_FORMAT = {
    "hocon": "text = a\nnested { n = 1 }\nratio = 1.5\nitems = [x, y]",
    "json": '{"text": "a", "nested": {"n": 1}, "ratio": 1.5, "items": ["x", "y"]}',
    "yaml": "text: a\nnested:\n  n: 1\nratio: 1.5\nitems: [x, y]",
    "toml": 'text = "a"\nratio = 1.5\nitems = ["x", "y"]\n[nested]\nn = 1',
    "properties": "text = a\nnested.n = 1\nratio = 1.5\nitems.0 = x\nitems.1 = y",
}


@dataclass
class EveryNested:
    n: int


@dataclass
class Every:
    text: str
    nested: EveryNested
    ratio: float
    items: list[str]


EVERY = Every(text="a", nested=EveryNested(n=1), ratio=1.5, items=["x", "y"])


@dataclass
class Sized:
    max_size: int


@dataclass
class SpelledInner:
    a_b: int = 0
    c_d: int = 0
    e_f: int = 0


@dataclass
class Spelled:
    in_ner: SpelledInner


@dataclass
class SpelledOptional:
    in_ner: SpelledInner | None


class TestMulti:
    def test_simple(self) -> None:
        @dataclass
        class A:
            a: str
            b: tuple[str, timedelta]
            c: tuple[int, ...]

        expected = A(a="test", b=("P1D", timedelta(days=1)), c=(1,))
        assert multi.string("a = test\nb = [P1D\nP1D]\nc = [1]").on(A) == expected
        assert (
            multi.dict({"a": "test", "b": ("P1D", "P1D"), "c": (1,)}).on(A) == expected
        )

    def test_chain(self) -> None:
        @dataclass
        class A:
            a: str
            b: int

        assert multi.string("a = test").string("b = 2").on(A) == A(a="test", b=2)

    def test_complex(self) -> None:
        @dataclass
        class N:
            b: int
            c: int
            d: int

        @dataclass
        class A:
            a: N

        assert multi.string("a { b = 1\nc = 2 }").string("a { c = 3\nd = 4 }").on(
            A
        ) == A(a=N(b=1, c=3, d=4))

    def test_multi_source(self) -> None:
        @dataclass
        class A:
            a: str
            b: int

        os.environ["DATACLASS_A"] = "1"
        assert multi.string("b = 2").env("DATACLASS").on(A) == A(a="1", b=2)
        os.environ.pop("DATACLASS_A")

        assert multi.string("b = 2").cli(["--a", "1"]).on(A) == A(a="1", b=2)

    def test_404(self) -> None:
        @dataclass
        class A:
            hello: str

        with pytest.raises(urllib.error.URLError):
            multi.url("http://doesnotexists/simple.hocon").on(A)

        with pytest.raises(urllib.error.URLError):
            multi.url("http://doesnotexists/simple.yaml").on(A)

    def test_non_existent_file(self) -> None:
        @dataclass
        class A:
            value: int = 42

        with pytest.raises(FileNotFoundError):
            multi.file("non_existent.yaml").on(A)

        result = multi.file("non_existent.yaml", allow_missing=True).on(A)
        assert result == A(value=42)

    def test_missing_toml_url(self, httpserver: HTTPServer) -> None:
        with pytest.raises(urllib.error.URLError):
            multi.url("http://doesnotexists/simple.toml").on(Any)

        for suffix in ("hocon", "yaml", "toml"):
            httpserver.expect_request(f"/error.{suffix}").respond_with_data(status=500)
            with pytest.raises(urllib.error.URLError):
                multi.url(httpserver.url_for(f"/error.{suffix}"))

    @pytest.mark.parametrize("suffix", ["hocon", "json", "yaml", "toml"])
    def test_url_silent_server(self, suffix: str) -> None:
        with socket.create_server(("127.0.0.1", 0)) as server:
            port = server.getsockname()[1]
            with pytest.raises(TimeoutError):
                multi.url(f"http://127.0.0.1:{port}/conf.{suffix}", timeout=0.1)

    def test_url_query_string(self, httpserver: HTTPServer) -> None:
        httpserver.expect_request(
            "/conf.yaml", query_string="token=a.toml"
        ).respond_with_data(EVERY_FORMAT["yaml"])
        assert dataconf.url(httpserver.url_for("/conf.yaml?token=a.toml"), Every) == (
            EVERY
        )

    def test_empty_source(self, tmp_path: Path) -> None:
        @dataclass
        class A:
            a: int = 1

        assert dataconf.string("# nothing\n", A, loader=dataconf.TOML) == A()
        for suffix in EVERY_FORMAT:
            path = tmp_path / f"empty.{suffix}"
            path.write_text("")
            assert dataconf.file(str(path), A) == A()

    def test_allow_missing_covers_absence_alone(self, tmp_path: Path) -> None:
        path = tmp_path / "malformed.yaml"
        path.write_text(":\n:")
        with pytest.raises(ParseException):
            multi.file(str(path), allow_missing=True)

    def test_allow_missing_under_a_file(self, tmp_path: Path) -> None:
        path = tmp_path / "conf.yaml"
        path.write_text("a: 1")
        under = str(path / "other.yaml")
        assert multi.file(under, allow_missing=True).on(Any) == {}
        with pytest.raises(OSError):
            multi.file(under)

    def test_allow_missing_name_that_no_file_has(self, tmp_path: Path) -> None:
        loop = tmp_path / "loop"
        loop.symlink_to(loop)
        for path in (str(loop), str(tmp_path / ("x" * 300)), f"{tmp_path}/a\0b"):
            assert multi.file(path, allow_missing=True).on(Any) == {}
            with pytest.raises((OSError, ValueError)):
                multi.file(path)
        with pytest.raises(OSError):
            multi.file(str(tmp_path), allow_missing=True)

    def test_allow_missing_path_object(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing.yaml"
        assert multi.file(missing, allow_missing=True).on(Any) == {}

    @pytest.mark.skipif(
        not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs permissions"
    )
    def test_allow_missing_forbidden_directory(self, tmp_path: Path) -> None:
        closed = tmp_path / "closed"
        closed.mkdir()
        (closed / "a.yaml").write_text("a: 1")
        closed.chmod(0)
        try:
            with pytest.raises(PermissionError):
                multi.file(str(closed / "a.yaml"), allow_missing=True)
        finally:
            closed.chmod(0o700)

    def test_loader_overrides_file_suffix(self, tmp_path: Path) -> None:
        path = tmp_path / "conf.toml"
        path.write_text(EVERY_FORMAT["yaml"])
        assert dataconf.file(str(path), Every, loader=dataconf.YAML) == EVERY

    @pytest.mark.parametrize("loader", ["xml", "", 9])
    def test_unknown_loader(
        self, loader: Any, tmp_path: Path, httpserver: HTTPServer
    ) -> None:
        names = "hocon, json, yaml, yml, toml, properties"
        path = tmp_path / "conf.yaml"
        path.write_text("a: 1")
        httpserver.expect_request("/conf.yaml").respond_with_data("a: 1")
        with pytest.raises(ParseException, match=names):
            multi.string("a: 1", loader=loader)
        with pytest.raises(ParseException, match=names):
            multi.file(str(path), loader=loader)
        with pytest.raises(ParseException, match=names):
            multi.url(httpserver.url_for("/conf.yaml"), loader=loader)

    @pytest.mark.parametrize("name", [*EVERY_FORMAT, "JSON", "YAML", "yml"])
    def test_loader_by_name(self, name: str) -> None:
        text = EVERY_FORMAT.get(name.lower(), EVERY_FORMAT["yaml"])
        assert dataconf.string(text, Every, loader=name) == EVERY

    @pytest.mark.parametrize(
        "text,expected",
        [
            ('{"s": "\\u00e9", "l": ["a", ""]}', {"s": "é", "l": ["a", ""]}),
            ('["\\u00e9", ""]', ["é", ""]),
        ],
    )
    def test_json_text_is_decoded_as_json(
        self, text: str, expected: Any, tmp_path: Path, httpserver: HTTPServer
    ) -> None:
        path = tmp_path / "conf.json"
        path.write_text(text)
        httpserver.expect_request("/conf.json").respond_with_data(text)
        assert dataconf.string(text, Any) == expected
        assert dataconf.file(str(path), Any) == expected
        assert dataconf.url(httpserver.url_for("/conf.json"), Any) == expected

    def test_json_keys(self, tmp_path: Path) -> None:
        text = '{"m": {"example.com": "\\u00e9", "@type": "x", "*": "y", "a\\"b": "z"}}'
        path = tmp_path / "conf.json"
        path.write_text(text)
        m = {"example.com": "é", "@type": "x", "*": "y", 'a"b': "z"}
        for load in (dataconf.file, dataconf.string):
            source = str(path) if load is dataconf.file else text
            assert load(source, dict[str, dict[str, str]]) == {"m": m}
        assert dataconf.string('[{"a.b": 1}]', Any) == [{"a.b": 1}]

        text = '{"a": {"x": 1}, "a": {"y": 2}, "b": 1, "b": 2}'
        path.write_text(text)
        expected = {"a": {"x": 1, "y": 2}, "b": 2}
        assert dataconf.file(str(path), Any) == expected
        assert dataconf.string(text, Any) == expected

    @pytest.mark.parametrize(
        "text,loader",
        [
            ('{"m": {"a.b": 1, "a": 2}}', "json"),
            ("m:\n  a.b: 1\n  a: 2", "yaml"),
            ('[m]\n"a.b" = 1\na = 2', "toml"),
            ('m { "a.b" = 1, a = 2 }', "hocon"),
        ],
    )
    def test_dot_in_a_key_is_part_of_the_name(self, text: str, loader: str) -> None:
        expected = {"m": {"a.b": 1, "a": 2}}
        assert dataconf.string(text, dict[str, dict[str, int]], loader=loader) == (
            expected
        )
        assert dataconf.string(text, Any, loader=loader) == expected
        assert multi.string(text, loader=loader).dict({"m": {"a.b": 3}}).on(Any) == {
            "m": {"a.b": 3, "a": 2}
        }

    def test_dot_in_a_key_of_a_dict(self) -> None:
        assert dataconf.dict({"a.b": 1, "a": 2}, dict[str, int]) == {"a.b": 1, "a": 2}
        assert dataconf.string("a.b = 1", Any) == {"a": {"b": 1}}
        with pytest.raises(UnexpectedKeysException, match="n.m"):
            dataconf.dict({"n": 1, "n.m": 2}, EveryNested)

    def test_quotes_of_a_parsed_tree(self) -> None:
        tree = ConfigFactory.parse_string('"a.b" = 1\nl = [{"c.d" = [null]}]')
        expected = {"a.b": 1, "l": [{"c.d": [None]}]}
        assert dataconf.parse(tree, Any) == expected
        assert dataconf.dict(tree, Any) == expected

    @pytest.mark.parametrize("ftype", [Any, EveryNested, dict[str, Any]])
    def test_empty_key(self, ftype: Any) -> None:
        for loader, text in {
            "json": '{"m": [{"": 1}]}',
            "yaml": "m: [{'': 1}]",
            "toml": 'm = [{"" = 1}]',
        }.items():
            with pytest.raises(ParseException, match=r"empty key at \.m\[0\]$"):
                dataconf.string(text, ftype, loader=loader)
        for text in ('a = 1\n"" = 1', "a = 1\n. = 1"):
            with pytest.raises(ParseException, match="line 2"):
                dataconf.string(text, ftype)
        with pytest.raises(ParseException, match="empty key at root$"):
            dataconf.dict({"": 1}, ftype)

    @pytest.mark.parametrize("loader", ["json", "yaml", "toml"])
    def test_number_that_python_refuses(self, loader: str) -> None:
        digits = "1" * 5000
        text = {"json": f'{{"a": {digits}}}', "yaml": f"a: {digits}"}
        with pytest.raises(ParseException, match="digits"):
            multi.string(text.get(loader, f"a = {digits}"), loader=loader)

    def test_json_empty_key(self) -> None:
        with pytest.raises(ParseException):
            multi.string('{"": 1}')

    def test_hocon_include_from_file(self, tmp_path: Path) -> None:
        (tmp_path / "base.conf").write_text("a = 1")
        path = tmp_path / "main.conf"
        path.write_text('{ include "base.conf"\nb = 2 }')
        assert dataconf.file(str(path), dict[str, int]) == {"a": 1, "b": 2}

    def test_yaml_error_names_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / "broken.yaml"
        path.write_text("a: [")
        with pytest.raises(ParseException, match="broken.yaml"):
            multi.file(str(path))

    def test_yaml_error_quotes_the_text(self) -> None:
        with pytest.raises(ParseException, match=r"b: \[1, 2\n +\^"):
            multi.string("a: 1\nb: [1, 2\nc: 3", loader=dataconf.YAML)

    @pytest.mark.parametrize(
        "text,line",
        [
            ("db:\n  host: prod\nname: x\ndb:\n  port: 1", 4),
            ("m:\n- {a: 1,\n   'a': 2}", 3),
            ("1: a\n0x1: b", 2),
            ("1: a\ntrue: b", 2),
            ("m:\n  <<: {a: 1,\n    a: 2}", 3),
        ],
    )
    def test_yaml_key_given_twice(self, text: str, line: int, tmp_path: Path) -> None:
        path = tmp_path / "conf.yaml"
        path.write_text(text)
        with pytest.raises(ParseException, match=f"key .*\n.* line {line}, "):
            multi.string(text, loader=dataconf.YAML)
        with pytest.raises(ParseException, match=rf"conf\.yaml\", line {line}, "):
            multi.file(path)

    def test_yaml_merge_keys(self) -> None:
        text = """
deep: {deeper: {base: &base {a: 1, b: 1}, more: &more {<<: *base, b: 2}}}
one: {<<: *more, a: 3}
two: {a: 3, <<: [*more, *base]}
"""
        got = dataconf.string(text, Any, loader=dataconf.YAML)
        assert got["deep"]["deeper"]["more"] == {"a": 1, "b": 2}
        assert got["one"] == got["two"] == {"a": 3, "b": 2}

    def test_yaml_keys_that_are_no_plain_value(self) -> None:
        load = multi.string
        assert load("{=: 1}", loader=dataconf.YAML).on(Any) == {"=": 1}
        for text in ("? [a]\n: 1", "? !!map a\n: 1", "!x a: 1\n!x a: 2"):
            with pytest.raises(ParseException):
                load(text, loader=dataconf.YAML)

    @pytest.mark.parametrize("suffix", list(EVERY_FORMAT))
    def test_byte_order_mark(
        self, suffix: str, tmp_path: Path, httpserver: HTTPServer
    ) -> None:
        content = EVERY_FORMAT[suffix].encode("utf-8-sig")
        path = tmp_path / f"conf.{suffix}"
        path.write_bytes(content)
        httpserver.expect_request(f"/conf.{suffix}").respond_with_data(content)
        assert dataconf.file(path, Every) == EVERY
        assert dataconf.url(httpserver.url_for(f"/conf.{suffix}"), Every) == EVERY

    def test_reading_hocon_leaves_pyparsing_as_it_was(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "part.conf").write_text("a = {")
        path = tmp_path / "main.conf"
        path.write_text('include "part.conf"')
        spaces = " \n"
        monkeypatch.setattr(pyparsing.ParserElement, "DEFAULT_WHITE_CHARS", spaces)
        for load in (
            lambda: multi.string("a = {"),
            lambda: multi.string("[${NO_SUCH_DATACONF_VAR}]"),
            lambda: multi.file(path),
            lambda: dataconf.dumps({"a=b": 1}, out="properties"),
        ):
            with pytest.raises(ParseException):
                load()
            assert pyparsing.ParserElement.DEFAULT_WHITE_CHARS == spaces

    def test_hocon_in_several_threads(self, monkeypatch: pytest.MonkeyPatch) -> None:
        parse_string = ConfigFactory.parse_string
        inside, overlaps, results = [], [], []

        def slow(*args: Any) -> Any:
            inside.append(1)
            time.sleep(0.01)
            overlaps.append(len(inside) > 1)
            try:
                return parse_string(*args)
            finally:
                inside.pop()

        monkeypatch.setattr(ConfigFactory, "parse_string", slow)
        text = "a = 1\nb = foo bar"
        threads = [
            threading.Thread(target=lambda: results.append(dataconf.string(text, Any)))
            for _ in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert results == [{"a": 1, "b": "foo bar"}] * 4
        assert overlaps == [False] * 4

    def test_load_inside_a_load(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """What a log handler or a signal handler may do."""
        seen = []
        monkeypatch.setattr(
            "pyhocon.config_parser.logger.warn",
            lambda *_: seen.append(dataconf.string("b = 1\nc = 2", Any)),
        )
        text = 'include "no-such-file.conf"\na = 1\nd = 2'
        assert dataconf.string(text, Any) == {"a": 1, "d": 2}
        assert seen == [{"b": 1, "c": 2}]

    def test_annotations_resolve(self) -> None:
        for name in ("env", "dict", "string", "url", "file", "cli"):
            for function in (getattr(dataconf, name), getattr(type(multi), name)):
                inspect.signature(function)
                get_type_hints(function)
        assert get_type_hints(type(multi).url)["timeout"] is float

    def test_non_text_keys_in_tuple(self) -> None:
        assert dataconf.dict(
            {"l": ({1: 2},)}, dict[str, tuple[dict[str, int], ...]]
        ) == {"l": ({"1": 2},)}

    def test_keys_with_same_text_form(self) -> None:
        with pytest.raises(ParseException, match="'1' at root$"):
            multi.dict({1: "a", "1": "b"})
        with pytest.raises(ParseException, match=r"'1' at \.m\[0\]\.n$"):
            multi.string("m:\n- n:\n    1: a\n    '1': b", loader=dataconf.YAML)

    def test_every_source(
        self,
        tmp_path: Path,
        httpserver: HTTPServer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        for suffix, text in EVERY_FORMAT.items():
            path = tmp_path / f"conf.{suffix}"
            path.write_text(text)
            httpserver.expect_request(f"/conf.{suffix}").respond_with_data(text)
            assert dataconf.string(text, Every, loader=suffix) == EVERY
            assert dataconf.file(str(path), Every) == EVERY
            assert dataconf.url(httpserver.url_for(f"/conf.{suffix}"), Every) == EVERY

        assert (
            dataconf.dict(
                {"text": "a", "nested": {"n": 1}, "ratio": 1.5, "items": ["x", "y"]},
                Every,
            )
            == EVERY
        )

        flat = {"TEXT": "a", "NESTED__N": "1", "RATIO": "1.5", "ITEMS_0": "x"}
        flat["ITEMS_1"] = "y"
        for name, value in flat.items():
            monkeypatch.setenv(f"EVERY_{name}", value)
        assert dataconf.env("EVERY", Every) == EVERY

        argv = ["prog"]
        for name, value in flat.items():
            argv += [f"--{name.lower().replace('_', '-')}", value]
        assert dataconf.cli(argv, Every) == EVERY

    def test_parse_section(self) -> None:
        tree = ConfigFactory.parse_string("user { n = 1 }\nother = 2")
        assert dataconf.parse(tree["user"], EveryNested) == EveryNested(n=1)

    def test_extending_a_chain_leaves_it_unchanged(self) -> None:
        base = multi.dict({"z": 1}).dict({"a": {"b": 1}})
        extended = base.dict({"a": {"c": 2}})
        assert extended.on(Any) == {"z": 1, "a": {"b": 1, "c": 2}}
        assert base.on(Any) == {"z": 1, "a": {"b": 1}}

    def test_changing_a_result_leaves_the_chain_unchanged(self) -> None:
        @dataclass
        class A:
            v: Every

        value = Every(text="a", nested=EveryNested(n=1), ratio=1.5, items=["x"])
        chain = multi.dict({}).dict({"v": value})
        chain.on(A).v.items.append("changed")
        assert chain.on(A).v.items == ["x"]

    def test_unknown_option(self, httpserver: HTTPServer) -> None:
        httpserver.expect_request("/conf.hocon").respond_with_data("a = 1")
        with pytest.raises(TypeError, match="strct"):
            multi.string("a = 1", strct=False)
        with pytest.raises(TypeError, match="strct"):
            dataconf.loads("a = 1", Any, strct=False)
        with pytest.raises(TypeError, match="allow_missing"):
            multi.url(httpserver.url_for("/conf.hocon"), allow_missing=True)

    def test_unknown_option_comes_before_the_source(self) -> None:
        for step, source in (
            (multi.string, "a = {"),
            (multi.file, "nope.conf"),
            (multi.url, "http://nope.invalid"),
            (multi.dict, {"": 1}),
            (multi.cli, ["p", "misplaced"]),
            (multi.env, ""),
        ):
            with pytest.raises(TypeError, match="strct"):
                step(source, strct=False)

    @pytest.mark.parametrize(
        "sources,expected",
        [
            (["a = [1, 2]", "a = [3]"], [3]),
            (["a { b = 1 }", "a = 2"], 2),
            (["a = 1", "a { b = 2 }"], {"b": 2}),
            (["a = 1", "a = null"], None),
            (["a { b = 1 }", "a = null"], None),
            (["a { b = 1 }", "a = 2", "a { c = 3 }"], {"c": 3}),
        ],
    )
    def test_later_source_replaces(self, sources: list[str], expected: Any) -> None:
        chain = multi
        for source in sources:
            chain = chain.string(source)
        assert chain.on(Any) == {"a": expected}

    @pytest.mark.parametrize(
        "sources,expected",
        [
            (["max-size = 1", "max_size = 2"], 2),
            (["max_size = 1", "max-size = 2"], 2),
            (["max-size = 1", "max_size = 2", "max-size = 3"], 3),
            (["max_size = 1", "max-size = 2", "max_size = 3"], 3),
        ],
    )
    def test_later_spelling_wins(self, sources: list[str], expected: int) -> None:
        for ignore in (False, True):
            chain = nested = multi
            for source in sources:
                chain = chain.string(source, ignore_unexpected=ignore)
                nested = nested.string(f"0 {{ {source} }}", ignore_unexpected=ignore)
            assert chain.on(Sized) == Sized(expected)
            assert nested.on(dict[str, Sized]) == {"0": Sized(expected)}
            assert nested.on(dict[str, Sized | None]) == {"0": Sized(expected)}
            assert nested.on(list[Sized]) == [Sized(expected)]

    def test_later_spelling_wins_inside_an_object(self) -> None:
        chain = multi.string("in-ner { a-b = 1, c-d = 1, e-f = 1 }")
        chain = chain.string("in_ner { a_b = 2, c_d = 2 }")
        chain = chain.string("in-ner { a_b = 3 }")
        for clazz in (Spelled, SpelledOptional):
            assert chain.on(clazz).in_ner == SpelledInner(a_b=3, c_d=2, e_f=1)
        assert chain.string("in_ner = null").on(SpelledOptional).in_ner is None

        last = chain.string("in_ner = null").string("in-ner { e_f = 4 }")
        assert last.on(Spelled).in_ner == SpelledInner(e_f=4)

    def test_environment_overrides_a_dashed_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SPELL_MAX_SIZE", "20")
        assert multi.string("max-size = 10").env("SPELL").on(Sized) == Sized(20)

    def test_one_source_with_both_spellings(self) -> None:
        both = "max-size = 1\nmax_size = 2"
        for ignore in (False, True):
            for ftype in (Sized, Sized | None):
                with pytest.raises(
                    (ParseException, TypeConfigException), match=r"max_size.* at \.v"
                ):
                    dataconf.string(
                        f"v {{ {both} }}", dict[str, ftype], ignore_unexpected=ignore
                    )
            with pytest.raises(ParseException, match="max_size.* at root"):
                multi.string(both, ignore_unexpected=ignore).string("max_size = 3").on(
                    Sized
                )
        duplicate = '{"v": {"max-size": 1}, "v": {"max_size": 2}}'
        with pytest.raises(ParseException, match="max_size"):
            dataconf.string(duplicate, dict[str, Sized])

    def test_both_spellings_in_a_mapping(self) -> None:
        assert multi.string("a-b = 1").string("a_b = 2").on(dict[str, int]) == {
            "a-b": 1,
            "a_b": 2,
        }

    @pytest.mark.parametrize("sources", [["[1]", "a = 1"], ["a = 1", "[1]"]])
    def test_list_root_beside_keys(self, sources: list[str]) -> None:
        chain = multi.string("").string(sources[0]).string(sources[1])
        with pytest.raises(ParseException, match="a list at its root"):
            chain.on(Any)

    def test_list_root_beside_a_list_or_nothing(self, tmp_path: Path) -> None:
        missing = str(tmp_path / "missing.yaml")
        first = multi.file(missing, allow_missing=True).string("[1, 2]")
        assert first.on(list[int]) == [1, 2]
        assert first.env("NO_SUCH_PREFIX").string("").on(list[int]) == [1, 2]
        assert first.string("[3]").on(list[int]) == [3]
        assert first.dict((3,)).on(list[int]) == [3]
        assert first.string("[]").string("").on(list[int]) == []

    def test_path_object(self, tmp_path: Path) -> None:
        for suffix, text in EVERY_FORMAT.items():
            path = tmp_path / f"conf.{suffix}"
            path.write_text(text)
            assert dataconf.load(path, Every) == EVERY
            assert dataconf.file(path, Every) == EVERY
        (tmp_path / "base.conf").write_text("a = 1")
        path = tmp_path / "main.conf"
        path.write_text('include "base.conf"')
        assert dataconf.load(path, Any) == {"a": 1}
        broken = tmp_path / "broken.yaml"
        broken.write_text("a: [")
        with pytest.raises(ParseException, match="broken.yaml"):
            dataconf.load(broken, Any)

    def test_broken_hocon(
        self, tmp_path: Path, httpserver: HTTPServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "broken.hocon"
        path.write_text("a = {")
        httpserver.expect_request("/broken.hocon").respond_with_data("a = {")
        monkeypatch.setenv("BROKEN_A_", "a = {")
        with pytest.raises(ParseException, match="line 1"):
            dataconf.string("a = {", Any)
        with pytest.raises(ParseException, match="line 1"):
            dataconf.file(path, Any)
        with pytest.raises(ParseException, match="line 1"):
            dataconf.url(httpserver.url_for("/broken.hocon"), Any)
        with pytest.raises(ParseException, match="BROKEN_A_"):
            dataconf.env("BROKEN", Any)

    def test_last_option_holds_for_the_whole_chain(self) -> None:
        @dataclass
        class A:
            n: int = field(default=0)

        extra = multi.string("n = 1\nextra = 2")
        late = extra.string("n = 2", ignore_unexpected=True)
        assert late.on(A) == A(n=2)
        with pytest.raises(UnexpectedKeysException):
            late.string("n = 3", ignore_unexpected=False).on(A)

        text = multi.string('n = "1"')
        relaxed = text.string("", strict=False)
        assert relaxed.on(A) == A(n=1)
        with pytest.raises(TypeConfigException):
            relaxed.string("", strict=True).on(A)

    def test_strict_written_before_env_or_cli(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("WRITTEN_N", "1")
        strict = multi.string("n = 2", strict=True).string("m = 1")
        for step, given in {"env": "WRITTEN", "cli": ["--n", "1"]}.items():
            with pytest.raises(TypeError, match=f"strict.*{step}"):
                getattr(strict, step)(given)
            with pytest.raises(TypeError, match=f"strict.*{step}"):
                getattr(multi.cli([], strict=True), step)(given)

            relaxed = getattr(strict, step)(given, strict=False)
            assert relaxed.on(dict[str, int]) == {"n": 1, "m": 1}
            assert getattr(relaxed, step)(given).on(dict[str, int])["n"] == 1
            kept = getattr(strict, step)(given, strict=True)
            with pytest.raises(TypeConfigException):
                kept.on(dict[str, int])

            unwritten = getattr(multi.string("n = 2"), step)(given)
            assert unwritten.on(dict[str, int]) == {"n": 1}
