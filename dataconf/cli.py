import argparse
import importlib.util
import sys

from dataconf import dumps
from dataconf import load

parser = argparse.ArgumentParser()
# § jzt7vdyme@2zvp7
parser.add_argument(
    "-c", "--conf", dest="conf", action="store", help="config file", required=True
)
parser.add_argument(
    "-m", "--module", dest="module", action="store", help="module", required=True
)
parser.add_argument(
    "-d",
    "--dataclass",
    dest="dataclass",
    action="store",
    help="dataclass name",
    required=True,
)
# § end jzt7vdyme
# § one wqn0vaj79@e81ja
parser.add_argument(
    "-o",
    "--out",
    dest="out",
    action="store",
    type=str.lower,
    # § one wqn0vaj79.b@3qxt0
    choices=["hocon", "yaml", "json", "properties", "toml"],
    # § one wqn0vaj79.a@b8x40
    default="hocon",
    help="out file type: hocon, yaml, json, properties, toml",
)


def run():
    # § jzt7vdyme@fxyks
    args = parser.parse_args()

    if not sys.flags.safe_path:
        # Python does this for `python -m dataconf` alone.
        # § one fnh947p7w.a@bwjgy
        sys.path.insert(0, "")
    module = importlib.import_module(args.module)
    clazz = getattr(module, args.dataclass)

    # § jzt7vdyme.a@tsnav
    res = load(args.conf, clazz)
    print(dumps(res, args.out))
    # § end jzt7vdyme.a

    sys.exit(0)
