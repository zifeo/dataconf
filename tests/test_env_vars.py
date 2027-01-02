import os
import traceback
from dataclasses import dataclass
from typing import Any

import pytest

import dataconf
from dataconf.exceptions import EnvListFormatException
from dataconf.exceptions import EnvListOrderException
from dataconf.exceptions import ParseException
from dataconf.exceptions import UnexpectedKeysException
from dataconf.names import __env_vars_parse as env_vars_parse


class TestEnvVars:
    def test_simple(self) -> None:
        env = {"P_TEST": "1"}
        assert env_vars_parse("P", env) == dict(test="1")
        assert env_vars_parse("P_", env) == dict(test="1")

    def test_no_prefix(self) -> None:
        env = {"TEST": "1"}
        assert env_vars_parse("", env) == dict(test="1")

    def test_empty_prefix_is_refused(self) -> None:
        for chain in (dataconf.multi, dataconf.multi.string("a = 1")):
            with pytest.raises(ParseException, match="UNSAFE_UNPREFIXED"):
                chain.env("")

    def test_unprefixed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        @dataclass
        class Config:
            home: str
            port: int
            db: dict[str, int]
            https_proxy: str
            absent: int = 1

        shell = {
            "_": "/usr/bin/env",
            "__CF_USER_TEXT_ENCODING": "0x1F5:0x0:0x0",
            "A___B": "x",
            "GPG_0_KEY": "x",
            "SLOT_0_1_NAME_": "x",
            "http_proxy": "lower",
            "HTTP_PROXY": "upper",
            "https_proxy": "alone",
            "PATH": "/bin",
            "HOME": "/home/me",
            "PORT": "80",
            "DB_": "{n: 1}",
            "DB__M": "2",
            "L_0_1_": "{}",
            "L_0_0_": "{}",
            "K_01_0__B": "x",
            "0_B": "x",
            "0_0_B": "x",
        }
        monkeypatch.setattr(os, "environ", shell)
        got = dataconf.env("UNSAFE_UNPREFIXED", Any)
        assert got == {
            "http_proxy": "upper",
            "https_proxy": "alone",
            "path": "/bin",
            "home": "/home/me",
            "port": "80",
            "db": {"n": 1, "m": "2"},
            "l": [[{}, {}]],
            "k_01": [{"b": "x"}],
            "0_b": "x",
        }
        with pytest.raises(UnexpectedKeysException, match="path"):
            dataconf.env("UNSAFE_UNPREFIXED", Config)
        assert dataconf.env(
            "UNSAFE_UNPREFIXED", Config, ignore_unexpected=True
        ) == Config("/home/me", 80, {"n": 1, "m": 2}, "alone")

        for variables, name in {
            ("BROKEN_",): "BROKEN_ ",
            ("Mixed", "mixed"): "Mixed.*mixed",
        }.items():
            monkeypatch.setattr(os, "environ", dict.fromkeys(variables, "{"))
            with pytest.raises(ParseException, match=f"env var {name}"):
                dataconf.env("UNSAFE_UNPREFIXED", Any)

    def test_prefix_keeps_the_grammar(self) -> None:
        for env in ({"P___A": "1"}, {"P_A": "1", "P_a": "1"}):
            with pytest.raises(ParseException):
                env_vars_parse("P", env)

    def test_double(self) -> None:
        env = {
            "P_TEST": "1",
            "P_TESTA": "2",
        }
        assert env_vars_parse("P", env) == dict(test="1", testa="2")

    def test_obj(self) -> None:
        env = {
            "P_TEST__A__B": "1",
            "P_TEST__A__C": "2",
            "P_TEST__D": "3",
            "P_TEST__E_0": "4",
        }
        assert env_vars_parse("P", env) == dict(
            test=dict(a=dict(b="1", c="2"), d="3", e=["4"])
        )

    def test_ls(self) -> None:
        env = {
            "P_A_0": "1",
            "P_B_0_0": "2",
            "P_C_0_0__C": "3",
            "P_A_1": "4",
        }
        assert env_vars_parse("P", env) == dict(
            a=["1", "4"], b=[["2"]], c=[[dict(c="3")]]
        )

    def test_ls_order(self) -> None:
        env = {
            "P_A_0": "1",
            "P_A_2": "2",
        }
        with pytest.raises(EnvListOrderException, match="P_A_2 "):
            env_vars_parse("P", env)

        env = {
            "P_B_0_0": "1",
            "P_B_0_2": "2",
        }
        with pytest.raises(EnvListOrderException, match="P_B_0_2 "):
            env_vars_parse("P", env)

        env = {
            "P_A__B_0": "1",
            "P_A__B_2": "2",
        }
        with pytest.raises(EnvListOrderException, match="P_A__B_2 "):
            env_vars_parse("P", env)

    def test_ls_obj(self) -> None:
        env = {
            "P_A_0__A": "1",
            "P_A_1__A": "2",
        }
        assert env_vars_parse("P", env) == dict(a=[dict(a="1"), dict(a="2")])

        env = {
            "P_A_0__A": "1",
            "P_A_0__B": "2",
        }
        assert env_vars_parse("P", env) == dict(a=[dict(a="1", b="2")])

        env = {
            "P_A_0__A": "1",
            "P_A_0__B": "2",
            "P_A_1__A": "3",
            "P_A_1__B": "4",
        }
        assert env_vars_parse("P", env) == dict(
            a=[dict(a="1", b="2"), dict(a="3", b="4")]
        )

    def test_ls_wrong_obj(self) -> None:
        env = {
            "P_A_0_A": "1",
            "P_A_1_A": "2",
        }
        with pytest.raises(EnvListFormatException, match="P_A_0_A "):
            env_vars_parse("P", env)

    @pytest.mark.parametrize(
        "env,name",
        [
            ({"P_A_0_B__C": "1"}, "P_A_0_B__C "),
            ({"P_A_0_B_0": "1"}, "P_A_0_B_0 "),
            ({"P_A_0": "1", "P_A__B__C": "1"}, "P_A__B__C "),
            ({"P_A_0": "1", "P_A__B": "1"}, "P_A__B "),
        ],
    )
    def test_ls_with_a_key(self, env: dict[str, str], name: str) -> None:
        with pytest.raises(EnvListFormatException, match=name):
            env_vars_parse("P", env)

    def test_ls_index_after_two_underscores(self) -> None:
        env = {"P_A_0": "x", "P_A__1": "y"}
        assert env_vars_parse("P", env) == dict(a=["x", "y"])
        env = {"P_A_0": "x", "P_A__1": "y", "P_A_2": "z"}
        assert env_vars_parse("P", env) == dict(a=["x", "y", "z"])
        with pytest.raises(EnvListOrderException, match="P_A__2 "):
            env_vars_parse("P", {"P_A_0": "x", "P_A__2": "y"})
        assert env_vars_parse("P", {"P_A__0": "x"}) == dict(a={"0": "x"})

    def test_variables_outside_the_prefix_are_not_read(self) -> None:
        env = {"P_A": "1", "X" + "1" * 5000: "x"}
        assert env_vars_parse("P", env) == dict(a="1")

    @pytest.mark.parametrize(
        "env",
        [
            {"P_A": "1", "P_A_": "{b:1}"},
            {"P_A_0": "1", "P_A__": "{b:1}"},
            {"P_A__B": "1", "P_A__B_": "{c:1}"},
            {"P_A_": "{b:{c:1}}", "P_A__B": "9"},
            {"P_A__B": "1", "P_a": "2"},
        ],
    )
    def test_two_shapes_for_one_key(self, env: dict[str, str]) -> None:
        with pytest.raises(ParseException, match="env var P_"):
            env_vars_parse("P", env)

    @pytest.mark.parametrize(
        "env,names",
        [
            ({"P_A": "1", "P_a": "2"}, "P_A.*P_a"),
            ({"P_A_": "{b:1}", "P_a_": "{c:1}"}, "P_A_.*P_a_"),
            ({"P_A_": "{b:1}", "P_A__": "{b:2}"}, "P_A_.*P_A__"),
            ({"P_A_0": "1", "P_A__0": "2"}, "P_A_0.*P_A__0"),
            ({"P_A_0_": "{x:1}", "P_A__0_": "{x:2}"}, "P_A_0_.*P_A__0_"),
            ({"P_A_0_": "{x:1}", "P_A__0_": "{y:2}"}, "P_A_0_.*P_A__0_"),
            ({"P_A_0_": "[1]", "P_A__0_": "[2]"}, "P_A_0_.*P_A__0_"),
        ],
    )
    def test_two_variables_for_one_key(self, env: dict[str, str], names: str) -> None:
        for items in (env.items(), reversed(env.items())):
            with pytest.raises(ParseException, match=names):
                env_vars_parse("P", dict(items))

    def test_precise_name_wins_over_a_nested_config(self) -> None:
        env = {"P_A__B": "2", "P_A_": "{b:1, c:1}"}
        assert env_vars_parse("P", env) == dict(a=dict(b="2", c=1))

        env = {"P_A_": "{b:{c:0, d:1}}", "P_A__B_": "{c:1}", "P_A__B__C": "2"}
        assert env_vars_parse("P", env) == dict(a=dict(b=dict(c="2", d=1)))

        env = {"P_A_": "[1, 2, {b: 1}]", "P_A_0": "x", "P_A_2__B": "y"}
        assert env_vars_parse("P", env) == dict(a=["x", 2, dict(b="y")])

        env = {"P_A_0__B": "2", "P_A__0_": "{b:1, c:1}"}
        assert env_vars_parse("P", env) == dict(a=[dict(b="2", c=1)])

        env = {"P_A_0_0": "1", "P_A__0_": "[2, 3]"}
        assert env_vars_parse("P", env) == dict(a=[["1", 3]])

        with pytest.raises(ParseException, match="P_A__B_ "):
            env = {"P_A_": "{b:{c:1}}", "P_A__B_": "{c:{d:1}}"}
            env_vars_parse("P", env)

    def test_empty_key_of_a_nested_config(self) -> None:
        with pytest.raises(ParseException, match="P_A_ .*empty key at root"):
            env_vars_parse("P", {"P_A_": '{"": 1}'})

    def test_nested_config_completed(self) -> None:
        env = {"P_A_": "{b:1}", "P_A__C": "2"}
        assert env_vars_parse("P", env) == dict(a=dict(b=1, c="2"))

        env = {"P_A__": "[1]"}
        assert env_vars_parse("P", env) == dict(a=[1])

        for text in ("{b: [1]}", '{"b": [1]}'):
            env = {"P_A_": text, "P_A__B_1": "x"}
            assert env_vars_parse("P", env) == dict(a=dict(b=[1, "x"]))
            env = {"P_A_0_": text, "P_A_0__B_1": "x"}
            assert env_vars_parse("P", env) == dict(a=[dict(b=[1, "x"])])

    def test_nested_config_completed_by_a_dotted_name(self) -> None:
        env = {"P_A_": "{x: 1}", "P_A__B.C": "2"}
        assert env_vars_parse("P", env) == dict(a={"x": 1, "b.c": "2"})

    def test_digits_outside_the_grammar(self) -> None:
        assert env_vars_parse("P", {"X1²": "x", "P_A": "1"}) == dict(a="1")
        assert env_vars_parse("P", {"P_A²": "1"}) == {"a²": "1"}

    def test_order_ignores_capitals(self) -> None:
        env = {"P_A_1": "y", "P_a_0": "x"}
        assert env_vars_parse("P", env) == dict(a=["x", "y"])

    def test_number(self) -> None:
        env = {
            "A": "1",
            "A_80": "2",
            "A_80_B": "3",
            "A_80_B_1": "4",
        }
        assert env_vars_parse("", env) == dict(
            a="1", a_80="2", a_80_b="3", a_80_b_1="4"
        )

    def test_obj_composed(self) -> None:
        env = {
            "P_A_A__B": "1",
            "P_A_A__B_B": "2",
        }
        assert env_vars_parse("P", env) == dict(a_a=dict(b="1", b_b="2"))

    def test_nested(self) -> None:
        env = {
            "P_A_": "{ name: Test }",
            "P_B_": "d: 1\nc: 2",
            "P_C": "{ name: Test }",
            "P_D_": '["a", "b"]',
        }
        assert env_vars_parse("P", env) == dict(
            a=dict(name="Test"), b=dict(d=1, c=2), c="{ name: Test }", d=["a", "b"]
        )

    def test_bad_nested_config(self) -> None:
        env = {
            "P_A_0_": "::",
        }
        with pytest.raises(ParseException, match="P_A_0_ "):
            env_vars_parse("P", env)

        with pytest.raises(ParseException, match="P_A_ "):
            env_vars_parse("P", {"P_A_": "a = [1]\na.b = 2"})

    def test_bad_nested_config_keeps_its_text_out(self) -> None:
        for text, message in {
            "hunter2": "got: parsing failure line 1 character 8$",
            "a = 1\nhunter2": "got: parsing failure line 2 character 8$",
            'a = [1] "hunter2"': "got: values that do not combine$",
            'a = ["hunter2"]\na.b = 1': "P_A_ ",
        }.items():
            with pytest.raises(ParseException, match=message) as e:
                env_vars_parse("P", {"P_A_": text})
            assert "hunter2" not in "".join(traceback.format_exception(e.value))

    def test_nested_config_reads_json(self) -> None:
        env = {"P_A_": '["a", ""]', "P_B_": '{"b": ["a", ""], "c": "\\u00e9"}'}
        assert env_vars_parse("P", env) == dict(a=["a", ""], b=dict(b=["a", ""], c="é"))

    def test_nested_config_reads_the_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("P_VAR", "outer")
        env = {"P_A_": "{ b: ${P_VAR} }", "P_C_": "{ P_VAR: inner, b: ${P_VAR} }"}
        assert env_vars_parse("P", env) == dict(
            a=dict(b="outer"), c=dict(P_VAR="inner", b="inner")
        )
        assert env_vars_parse("P", {"P_A_": "[${P_VAR}, {b: ${P_VAR}}]"}) == dict(
            a=["outer", dict(b="outer")]
        )
        with pytest.raises(ParseException, match="P_A_ .*P_NONE"):
            env_vars_parse("P", {"P_A_": "[${P_NONE}]"})
