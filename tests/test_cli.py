import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

import dataconf
from dataconf.exceptions import EnvListFormatException
from dataconf.exceptions import EnvListOrderException
from dataconf.exceptions import ParseException
from dataconf.exceptions import TypeConfigException
from dataconf.exceptions import UnexpectedKeysException
from dataconf.names import __cli_parse as cli_parse
from tests.test_fuzz_fixes import Simple

FORMATS = ["hocon", "json", "yaml", "toml", "properties"]


@dataclass
class Numbers:
    n: int
    ratio: float = 0.5


@dataclass
class NullItems:
    xs: list[str | None]


def run_command(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "dataconf", *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestCli:
    def test_simple(self) -> None:
        assert cli_parse(["--test", "1"]) == dict(test="1")

    def test_empty(self) -> None:
        assert cli_parse([]) == dict()

    def test_cmd_only(self) -> None:
        assert cli_parse(["dataconf"]) == dict()

    def test_with_cmd(self) -> None:
        assert cli_parse(["dataconf", "--test", "1"]) == dict(test="1")

    def test_obj(self) -> None:
        assert cli_parse(["--test--test", "1"]) == dict(test=dict(test="1"))

    def test_ls(self) -> None:
        assert cli_parse(["--test-0", "1", "--test-1", "2"]) == dict(test=["1", "2"])

    def test_nested(self) -> None:
        assert cli_parse(["--A-", "{ name: Test }"]) == dict(a=dict(name="Test"))

    def test_invalid(self) -> None:
        with pytest.raises(ParseException, match="--b"):
            cli_parse(["--a", "1", "--b"])

        with pytest.raises(ParseException, match="--a"):
            cli_parse(["--a"])

        with pytest.raises(ParseException, match="stray"):
            cli_parse(["--a", "1", "stray"])

    def test_failures_name_the_argument_as_typed(self) -> None:
        with pytest.raises(EnvListOrderException, match="--A-2 "):
            cli_parse(["--A-0", "1", "--A-2", "2"])
        with pytest.raises(EnvListFormatException, match="--a-0-b "):
            cli_parse(["--a-0-b", "1"])
        with pytest.raises(ParseException, match="--a--b "):
            cli_parse(["--a", "1", "--a--b", "1"])
        with pytest.raises(ParseException, match="--a- "):
            cli_parse(["--a-", "{"])

    @pytest.mark.parametrize(
        "argv,expected",
        [
            (["--a", "1", "--a", "2"], {"a": "2"}),
            (["--a", "1", "--A", "2"], {"a": "2"}),
            (["--A", "1", "--a", "2"], {"a": "2"}),
            (["--a-b", "1", "--a_b", "2"], {"a_b": "2"}),
            (["--k--b", "1", "--k-", "{b: 2}"], {"k": {"b": 2}}),
            (["--k-", "{b: 2}", "--k--b", "1"], {"k": {"b": "1"}}),
            (["--k--b", "1", "--k-", "{c: 2}"], {"k": {"b": "1", "c": 2}}),
            (["--k-", "{b: 1, c: 1}", "--k-", "{b: 2}"], {"k": {"b": 2}}),
            (["--k-", "[1]", "--k--b", "2", "--K-", "{b: 1}"], {"k": {"b": 1}}),
            (["--k--b--c", "1", "--k-", "{b {c: 2}}"], {"k": {"b": {"c": 2}}}),
            (["--l-0", "1", "--L-0", "2"], {"l": ["2"]}),
            (["--l-0", "1", "--l-", "[2]"], {"l": [2]}),
            (["--l-", "[2]", "--l-0", "1"], {"l": ["1"]}),
            (["--l-", "[{b: 1}]", "--l-0--b", "2"], {"l": [{"b": "2"}]}),
            (["--l-0--b", "2", "--l-", "[{b: 1}]"], {"l": [{"b": 1}]}),
            (["--l-0--b", "2", "--l-", "[{c: 1}]"], {"l": [{"c": 1}]}),
            (["--l-1", "b", "--l-0", "a"], {"l": ["a", "b"]}),
            (["--l-0", "5", "--l-1", "6", "--l-", "[1]"], {"l": [1]}),
            (["--l-0", "5", "--l--1", "6", "--l-", "[1]"], {"l": [1]}),
            (["--l-0", "5", "--l-", "[1]", "--l-1", "6"], {"l": [1, "6"]}),
            (["--l-0", "5", "--l-1", "6", "--l-", "[]"], {"l": []}),
            (["--l-0-0", "5", "--l-0-1", "6", "--l-0-", "[1]"], {"l": [[1]]}),
            (["--l-0-0", "5", "--l-0-1", "6", "--l-", "[1]"], {"l": [1]}),
            (["--k--l-0", "5", "--k--l-1", "6", "--k-", "{l: [1]}"], {"k": {"l": [1]}}),
            (["--k-", "{l: [1, 2]}", "--k--l-", "[3]"], {"k": {"l": [3]}}),
            (["--l--1-", "{a: 1}", "--l-1-", "[1]", "--l-", "[2]"], {"l": [2]}),
            (["--l-0--b", "1", "--l-0-", "[1]", "--l-", "[2]"], {"l": [2]}),
            (["--l-0-", "[1]", "--l-", "[{}]", "--l-0--b", "2"], {"l": [{"b": "2"}]}),
        ],
    )
    def test_later_argument_wins(self, argv: list[str], expected: dict) -> None:
        assert cli_parse(argv) == expected

    def test_replaced_argument_keeps_the_grammar(self) -> None:
        with pytest.raises(ParseException, match="--l-0---a has an empty key"):
            cli_parse(["--l-0---a", "1", "--l-", "[1]"])
        for name in ("--l-0-b", "--l--b", "--l-0-2"):
            for text in ("[1]", "[]"):
                with pytest.raises(EnvListFormatException, match=f"{name} gives"):
                    cli_parse([name, "1", "--l-", text])

    def test_dot_in_a_name(self) -> None:
        argv = ["--a.b", "1", "--a", "2"]
        assert dataconf.cli(argv, dict[str, int]) == {"a.b": 1, "a": 2}
        assert dataconf.cli(["--.", "1"], dict[str, int]) == {".": 1}
        with pytest.raises(UnexpectedKeysException, match="n.x"):
            dataconf.cli(["--n", "1", "--n.x", "1"], Numbers)

    def test_text_converts(self) -> None:
        argv = ["--n", "3", "--ratio", "1.5"]
        assert dataconf.cli(argv, Numbers) == Numbers(n=3, ratio=1.5)
        with pytest.raises(TypeConfigException):
            dataconf.cli(argv, Numbers, strict=True)


class TestCommand:
    @pytest.mark.parametrize("out", FORMATS)
    def test_output_loads_back(self, out: str) -> None:
        result = run_command(
            *["-c", "confs/simple.yaml", "-m", "tests.test_fuzz_fixes"],
            *["-d", "Simple", "-o", out],
        )
        assert result.returncode == 0
        assert dataconf.loads(result.stdout, Simple, loader=out) == Simple(
            hello="bonjour", foo=["bar"]
        )

    def test_default_format(self) -> None:
        args = ["-c", "confs/simple.yaml", "-m", "tests.test_fuzz_fixes"]
        args += ["-d", "Simple"]
        assert run_command(*args).stdout == run_command(*args, "-o", "hocon").stdout

    def test_format_in_any_case(self) -> None:
        args = ["-c", "confs/simple.yaml", "-m", "tests.test_fuzz_fixes"]
        args += ["-d", "Simple", "-o"]
        result = run_command(*args, "JSON")
        assert result.returncode == 0
        assert result.stdout == run_command(*args, "json").stdout

    def test_failed_load(self, tmp_path) -> None:
        path = tmp_path / "conf.yaml"
        path.write_text("n: text")
        result = run_command("-c", str(path), "-m", "tests.test_cli", "-d", "Numbers")
        assert result.returncode != 0
        assert result.stdout == ""
        assert "TypeConfigException" in result.stderr

    def test_failed_dump(self, tmp_path) -> None:
        path = tmp_path / "conf.yaml"
        path.write_text("xs: [a, null]")
        result = run_command(
            *["-c", str(path), "-m", "tests.test_cli", "-d", "NullItems"],
            *["-o", "toml"],
        )
        assert result.returncode != 0
        assert result.stdout == ""
        assert "ParseException" in result.stderr

    def test_unknown_format(self) -> None:
        result = run_command("-c", "a", "-m", "b", "-d", "C", "-o", "xml")
        assert result.returncode != 0
        for name in FORMATS:
            assert name in result.stderr

    def test_console_entry_point(self) -> None:
        script = shutil.which("dataconf", path=str(Path(sys.executable).parent))
        assert script is not None
        args = ["-c", "confs/simple.yaml", "-m", "tests.test_fuzz_fixes"]
        args += ["-d", "Simple"]
        result = subprocess.run(
            [script, *args], capture_output=True, text=True, check=False
        )
        assert result.returncode == 0
        assert result.stdout == run_command(*args).stdout

    def test_module_in_the_current_directory(self, tmp_path) -> None:
        script = shutil.which("dataconf", path=str(Path(sys.executable).parent))
        (tmp_path / "local_settings.py").write_text(
            "from dataclasses import dataclass\n@dataclass\nclass Config:\n    a: int\n"
        )
        (tmp_path / "app.hocon").write_text("a = 1")
        args = ["-c", "app.hocon", "-m", "local_settings", "-d", "Config"]
        for command in ([script], [sys.executable, "-m", "dataconf"]):
            for safe in (False, True):
                env = {k: v for k, v in os.environ.items() if k != "PYTHONSAFEPATH"}
                if safe:
                    env["PYTHONSAFEPATH"] = "1"
                result = subprocess.run(
                    [*command, *args],
                    capture_output=True,
                    text=True,
                    check=False,
                    cwd=tmp_path,
                    env=env,
                )
                if safe:
                    assert "ModuleNotFoundError" in result.stderr
                else:
                    assert result.stdout.strip() == "a = 1"
