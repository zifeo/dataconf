import contextlib
import copy
import io
import json
import os
import tomllib
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse
from urllib.request import urlopen

import pyparsing
import tomli_w
from pyhocon.config_tree import ConfigTree
from yaml import YAMLError
from yaml import safe_dump
from yaml import safe_load

from dataconf import utils
from dataconf.exceptions import ParseException

HOCON = 1
YAML = 2
TOML = 3

_LOADERS = {
    "hocon": HOCON,
    "json": HOCON,
    "yaml": YAML,
    "yml": YAML,
    "toml": TOML,
    # § one bxztamats.a@mkfya
    "properties": HOCON,
}


_OUT_FORMATS = ("hocon", "yaml", "json", "properties", "toml")


def _normalize_loader(loader):
    # § yd9mb381c@t9dw4
    if isinstance(loader, str):
        loader = _LOADERS.get(loader.lower())
    if loader not in (HOCON, YAML, TOML):
        # § yd9mb381c.a@03c3d
        raise ParseException(f"loader must be one of: {', '.join(_LOADERS)}")
    return loader


def _loader_for(loader, path: str = ""):
    # § one j4t8kh8qb@y2sr0
    if loader is not None:
        return _normalize_loader(loader)
    # § j4t8kh8qb.a@1q8kr
    lowered = path.lower()
    if lowered.endswith((".yaml", ".yml")):
        return YAML
    if lowered.endswith(".toml"):
        return TOML
    # § end j4t8kh8qb.a
    # § one j4t8kh8qb.b@dj6dr
    return HOCON


def _decode(data: bytes) -> str:
    # § hzfwt46w3@h3gwd
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as e:
        # § yk3gh9k5v.c@mpm33
        raise ParseException(str(e)) from e


def _hocon_parse(s: str, basedir: str | None):
    # § yk3gh9k5v@gwab1
    try:
        # § one rmpjdhqng.a@ea3nd
        return utils._parse_hocon(s, basedir)
    except pyparsing.ParseBaseException as e:
        # § one ky5cfc0qb.b@yzhf9
        place = f'line {e.lineno} character {e.col}, got "{e.line}"'
        # § one yk3gh9k5v.a@tf335
        raise ParseException(f"parsing failure {place}") from e
    except utils._HOCON_ERRORS as e:
        # § yk3gh9k5v.b@v05t2
        raise ParseException(str(e)) from e


def _yaml_load(s: str, name: str | None):
    stream = s
    if name is not None:
        # PyYAML names a stream in its messages, and quotes a text.
        stream = io.StringIO(s)
        stream.name = name
    # § one yk3gh9k5v.a@6eb1e
    try:
        return safe_load(stream)
    # PyYAML lets the last three out of the scalars it builds, such as 2020-13-45.
    except (YAMLError, ValueError, LookupError, AttributeError) as e:
        # § ky5cfc0qb.b@27vhq
        raise ParseException(str(e)) from e


def _toml_loads(s: str):
    # § one yk3gh9k5v.a@tm427
    try:
        return tomllib.loads(s)
    except ValueError as e:
        # § ky5cfc0qb.b@4a7hq
        raise ParseException(str(e)) from e


# § fdq8qwg3a@4z2bz
def parse(
    conf: ConfigTree, clazz, strict: bool = True, ignore_unexpected: bool = False
) -> Any:
    # § qx24fhf67@4tfzs
    return _fill(utils._tree(conf), clazz, strict, ignore_unexpected)


def _fill(tree: Any, clazz, strict: bool, ignore_unexpected: bool) -> Any:
    return utils.__parse(tree, clazz, "", strict, ignore_unexpected)


def env_vars_parse(*args, **kwargs):
    return utils.__env_vars_parse(*args, **kwargs)


def cli_parse(*args, **kwargs):
    return utils.__cli_parse(*args, **kwargs)


def _check_options(kwargs) -> None:
    # § x5499e2rc@yqdjy
    unknown = kwargs.keys() - {"strict", "ignore_unexpected"}
    if unknown:
        raise TypeError(f"unknown option(s): {', '.join(sorted(unknown))}")


class Multi:
    def __init__(self, confs: list[Any], strict: bool = True, **kwargs) -> None:
        self.confs = confs
        self.strict = strict
        self.kwargs = kwargs

    def _next(self, conf: Any, kwargs: dict) -> "Multi":
        # § v0hqntrnc@vpn8a
        wrote_strict = kwargs.get("strict", self.kwargs.get("wrote_strict", False))
        strict = kwargs.pop("strict", self.strict)
        ignore = kwargs.pop(
            "ignore_unexpected", self.kwargs.get("ignore_unexpected", False)
        )
        # § end v0hqntrnc
        # § one cd16kcq1b@2ztwk, yd1z0yvs1@t24nv
        return Multi(
            self.confs + [conf],
            strict,
            ignore_unexpected=ignore,
            wrote_strict=wrote_strict,
        )

    def _relax(self, kwargs: dict, step: str) -> None:
        # § hvzt0ease@gcre0
        if "strict" not in kwargs:
            if self.kwargs.get("wrote_strict"):
                # § v0hqntrnc.a@z31hr
                raise TypeError(
                    f"an earlier step has strict=True, and `{step}` turns strict mode off: pass `strict` to `{step}` to decide"
                )
            kwargs["strict"] = False

    def env(self, prefix: str, **kwargs) -> "Multi":
        _check_options(kwargs)
        if not prefix:
            # § cxt66n395.b@y3jkp
            raise ParseException(
                "`env` needs a prefix, which keeps the variables of other programs out of the config. "
                f"Pass {utils.UNPREFIXED!r} as the prefix to read every variable of the process"
            )
        self._relax(kwargs, "env")
        return self.dict(env_vars_parse(prefix, os.environ), **kwargs)

    def dict(self, obj: dict[str, Any], **kwargs) -> "Multi":
        _check_options(kwargs)
        if obj is None:
            obj = {}
        # § one rmpjdhqng.a@xrbxg
        conf = utils._tree(obj)
        return self._next(conf, kwargs)

    def _text(
        self,
        s: str,
        loader: int,
        kwargs: dict,
        basedir: str | None = None,
        name: str | None = None,
    ) -> "Multi":
        if loader == YAML:
            data = _yaml_load(s, name)
            # § one je1f7z430@j6wx9
            return self.dict({} if data is None else data, **kwargs)

        if loader == TOML:
            return self.dict(_toml_loads(s), **kwargs)

        return self._next(_hocon_parse(s, basedir), kwargs)

    def string(self, s: str, loader: str | int | None = None, **kwargs) -> "Multi":
        _check_options(kwargs)
        return self._text(s, _loader_for(loader), kwargs)

    def url(
        self,
        uri: str,
        timeout: int = 10,
        loader: str | int | None = None,
        **kwargs,
    ) -> "Multi":
        _check_options(kwargs)
        parsed = urlparse(uri)
        # § chmvpwf6r@kxpzw
        if parsed.scheme == "file" and parsed.query:
            # § chmvpwf6r.d@rgsbv
            raise ParseException("file URLs with a query string are not supported")
        # § one j4t8kh8qb.c@5tsw3
        loader = _loader_for(loader, parsed.path.rstrip("/"))
        # § chmvpwf6r.b@b3tnp
        # § one hj6ay6kah.a@ymnnk
        response = urlopen(
            uri,
            # § one hj6ay6kah@4s9mv
            timeout=timeout,
        )
        with contextlib.closing(response) as fd:
            s = _decode(fd.read())
        # § end chmvpwf6r.b
        # § end chmvpwf6r
        return self._text(s, loader, kwargs, basedir=os.path.dirname(uri))

    def file(
        self,
        path: str | os.PathLike[str],
        loader: str | int | None = None,
        allow_missing: bool = False,
        **kwargs,
    ) -> "Multi":
        _check_options(kwargs)
        # § one hz0222ad1@wn7br
        path = os.fspath(path)
        if loader is not None:
            loader = _normalize_loader(loader)
        # § one chmvpwf6r@88dbm
        try:
            with open(path, "rb") as f:
                data = f.read()
        except (OSError, ValueError) as e:
            # § chmvpwf6r.c@ps19c
            # No file has the name when it is too long, loops or holds a null byte.
            # A directory without access hides whether the file exists.
            absent = not (isinstance(e, PermissionError) or os.path.exists(path))
            if not (allow_missing and absent):
                # § chmvpwf6r.a@6ynfd
                raise
            return self.dict({}, **kwargs)
        loader = _loader_for(loader, path)
        return self._text(
            _decode(data), loader, kwargs, basedir=os.path.dirname(path), name=path
        )

    def cli(self, argv: list[str], **kwargs) -> "Multi":
        _check_options(kwargs)
        self._relax(kwargs, "cli")
        return self.dict(cli_parse(argv), **kwargs)

    def on(self, clazz: type) -> Any:
        # § one cd16kcq1b@d1pgq, yd1z0yvs1.a@v7zza
        conf = utils._layer(copy.deepcopy(self.confs))
        # § one rmpjdhqng@7gee6, v0hqntrnc@s6npx
        return _fill(
            conf,
            clazz,
            self.strict,
            self.kwargs.get("ignore_unexpected", False),
        )


multi = Multi([])


def env(prefix: str, clazz: type, **kwargs) -> Any:
    return multi.env(prefix, **kwargs).on(clazz)


# silcrow:technical
def dict(obj: dict[str, Any], clazz: type, **kwargs) -> Any:
    return multi.dict(obj, **kwargs).on(clazz)


def string(s: str, clazz: type, **kwargs) -> Any:
    return multi.string(s, **kwargs).on(clazz)


def url(uri: str, clazz: type, **kwargs) -> Any:
    return multi.url(uri, **kwargs).on(clazz)


def file(path: str | os.PathLike[str], clazz: type, **kwargs) -> Any:
    return multi.file(path, **kwargs).on(clazz)


def cli(argv: list[str], clazz: type, **kwargs) -> Any:
    return multi.cli(argv, **kwargs).on(clazz)


def load(path: str | os.PathLike[str], clazz: type, **kwargs) -> Any:
    # § vec8s27q6@7vh40
    return file(path, clazz, **kwargs)


def loads(s: str, clazz: type, **kwargs) -> Any:
    # § vec8s27q6@t16ff
    return string(s, clazz, **kwargs)


def dump(file: str | os.PathLike[str], instance: object, out: str | int):
    # § hw7x6r9mt@gz0bn
    try:
        # § one zhqjzbth0.b@m1n0k
        data = dumps(instance, out=out).encode("utf-8")
    except UnicodeEncodeError as e:
        # § vrzeva34k.h@tzapn
        raise ParseException(f"UTF-8 cannot hold a text of the dump: {e}") from e
    # § one vec8s27q6@yhg2m
    with open(file, "wb") as f:
        f.write(data)


def dumps(instance: object, out: str | int):
    # § fej8fb9g8@pkvka
    if isinstance(out, int):
        # § fej8fb9g8.b@txsvr
        out = {HOCON: "hocon", YAML: "yaml", TOML: "toml"}.get(out)
    fmt = out.lower() if isinstance(out, str) else None
    # § one fej8fb9g8.a@wmkt5
    if fmt not in _OUT_FORMATS:
        raise ParseException(f"out format must be one of: {', '.join(_OUT_FORMATS)}")
    conf = utils.__generate(instance, "", fmt)
    # § vec8s27q6@rff4t
    if fmt == "hocon":
        return utils.__to_hocon(conf)
    if fmt == "yaml":
        return safe_dump(conf, sort_keys=False)
    if fmt == "json":
        return json.dumps(conf, indent=2, ensure_ascii=False) + "\n"
    if fmt == "properties":
        return utils.__to_properties(conf)
    # § end vec8s27q6
    if not isinstance(conf, Mapping):
        # § vrzeva34k.g@2dbe3
        raise ParseException(f"TOML cannot encode {type(conf)} at root")
    return tomli_w.dumps(conf)
