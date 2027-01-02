"""From HOCON or JSON text to a config tree, through pyhocon."""

import json
import threading
from collections.abc import Mapping as MappingAbc
from enum import Enum
from typing import Any

import pyparsing
from pyhocon import ConfigFactory
from pyhocon.config_tree import ConfigTree
from pyhocon.config_tree import NoneValue
from pyhocon.exceptions import ConfigException

from dataconf.dumping import _key_text
from dataconf.exceptions import ParseException
from dataconf.exceptions import path_to_str
from dataconf.trees import _merge

# Beside its own exceptions, pyhocon lets these out when two values do not combine,
# when an included file is not UTF-8, when a reference holds dots alone and when a
# duration is too large. Python refuses to read a number of thousands of digits with a
# ValueError.
_HOCON_ERRORS = (
    ConfigException,
    ValueError,
    TypeError,
    AttributeError,
    IndexError,
    OverflowError,
)


# Reentrant, since a signal handler or a log handler may load during a load.
_PYHOCON_LOCK = threading.RLock()


def _tree(value: Any, path: str = "") -> Any:
    # § kv8z0tn7w@cknw3
    if isinstance(value, Enum):
        return value
    if isinstance(value, MappingAbc):
        hocon = isinstance(value, ConfigTree)
        tree = {}
        # ConfigTree splits the keys it is asked for at their dots.
        for k, v in dict.items(value) if hocon else value.items():
            # § one syfs37wmc@3ew3r, yfywyagwv.a@5ha62
            key = k.strip('"') if hocon else _key_text(k, path)
            if key == "":
                # § yfywyagwv.b@nhvzp
                raise ParseException(f"empty key at {path_to_str(path)}")
            if key in tree:
                # § syfs37wmc.a@mckps
                raise ParseException(
                    f"two keys have the text form {key!r} at {path_to_str(path)}"
                )
            # § one yfywyagwv@12623
            tree[key] = _tree(v, f"{path}.{key}")
        return tree
    if isinstance(value, list):
        return [_tree(v, f"{path}[{i}]") for i, v in enumerate(value)]
    if isinstance(value, tuple):
        return tuple(_tree(v, f"{path}[{i}]") for i, v in enumerate(value))
    return None if isinstance(value, NoneValue) else value


def _json_object(pairs: list[tuple[str, Any]]) -> dict:
    # § bdyazmbqn.b@zcg0e
    return _merge([{k: v} for k, v in pairs])


def _pyhocon_parse(text: str, basedir: str | None) -> Any:
    # § one b0ez9w8ym.a@676st
    with _PYHOCON_LOCK:
        # pyhocon changes the spaces that pyparsing skips in the whole process, and
        # leaves them changed when it refuses the text.
        # § b0ez9w8ym@qh9km
        spaces = pyparsing.ParserElement.DEFAULT_WHITE_CHARS
        try:
            return ConfigFactory.parse_string(text, basedir)
        finally:
            pyparsing.ParserElement.set_default_whitespace_chars(spaces)


def _syntax_place(e: pyparsing.ParseBaseException) -> str:
    # § one ky5cfc0qb.b@5pct3
    return f"parsing failure line {e.lineno} character {e.col}"


def _parse_hocon(text: str, basedir: str | None = None) -> Any:
    # pyhocon keeps the escapes of JSON as they are and drops empty list items.
    if text.lstrip()[:1] in ("{", "["):
        # § bdyazmbqn@p5jv3
        try:
            data = json.loads(text, object_pairs_hook=_json_object)
        except json.JSONDecodeError:
            # § bdyazmbqn.a@9gf4f
            pass
        else:
            return _tree(data)
    # § one bxztamats@45yhs
    try:
        return _tree(_pyhocon_parse(text, basedir))
    except AttributeError:
        if not text.lstrip().startswith("["):
            raise
        # pyhocon resolves a reference inside an object alone.
        return _tree(_pyhocon_parse(f'"[]" = {text}', basedir))["[]"]
