"""Single values: numbers, words, enums, dates, durations."""

import re
from collections.abc import Sequence
from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from typing import Any
from uuid import UUID

from dateutil.parser import isoparse
from dateutil.parser import isoparser
from dateutil.relativedelta import relativedelta
from isodate import Duration
from isodate import parse_duration

from dataconf.exceptions import ParseException
from dataconf.exceptions import TypeConfigException
from dataconf.exceptions import path_to_str

_BOOL_TRUE = {"true", "1", "yes", "on", "t", "y"}


_BOOL_FALSE = {"false", "0", "no", "off", "f", "n"}


def __parse_bool(value: Any):
    # § s0phjzxr2@jc1fq
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalised = value.strip().lower()
        if normalised in _BOOL_TRUE:
            # § s0phjzxr2.a@16fec
            return True
        if normalised in _BOOL_FALSE:
            # § s0phjzxr2.b@tpmte
            return False
    return None


def _listed_number(text: str, listed: Sequence[Any]) -> Any:
    """The listed number or boolean that the text spells, or the text."""
    for kind, read in ((int, int), (float, float), (bool, __parse_bool)):
        try:
            number = read(text)
        except ValueError:
            continue
        for v in listed:
            if type(v) is kind and v == number:
                return v
    return text


def __parse_type(value: Any, clazz: type, path: str, check: bool, hint: str = ""):
    # § bzb4axdr8@pvvr8
    if check:
        return value

    # § one n5qb359q3.a@z69w0
    raise TypeConfigException(
        # § one ky5cfc0qb.a@bdfff
        f"expected type {clazz} at {path_to_str(path)}, got {_given_type(value)}{hint}"
    )


def _given_type(value: Any) -> type:
    """The type to name in a message, without the classes of this module."""
    return dict if isinstance(value, dict) else type(value)


def _with_day(text: str) -> str:
    # § wcxge63vj.e@ft90b
    if re.fullmatch(r"\d{4}(-\d\d|-?W\d\d)?", text):
        raise ValueError(f"{text!r} names no day")
    return text


def _parse_number(value: Any, clazz: type, path: str, strict: bool):
    # § one dz5r8tyx9@pcj57
    if isinstance(value, bool):
        return __parse_type(value, clazz, path, False)
    # § jygrfszgy@9vad4
    if not strict and isinstance(value, str):
        # § jygrfszgy.a@w0fmc
        try:
            value = clazz(value)
        except ValueError:
            pass
    # § one fnb49grkm@fyegv
    return __parse_type(value, clazz, path, isinstance(value, (int, clazz)))


def _parse_enum(value: Any, clazz: type, path: str, strict: bool):
    if isinstance(value, clazz):
        return value
    # § one dz5r8tyx9@jh5a1
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise TypeConfigException(
            f"expected str or int at {path_to_str(path)}, got {_given_type(value)}"
        )
    # § one bbeczeamd.a@8ctr9
    if isinstance(value, str) and value in clazz.__members__:
        return clazz[value]
    # § one bbeczeamd@0hp5h
    try:
        return clazz(value)
    except (KeyError, ValueError):
        pass
    named = {}
    if isinstance(value, str):
        # § one bbeczeamd.b@9kj8k
        if not strict:
            number = _listed_number(value, [m.value for m in clazz])
            if number is not value:
                return clazz(number)
        # § bbeczeamd.c@jythj
        named = {
            m._name_: m
            for name, m in clazz.__members__.items()
            if name.casefold() == value.casefold()
        }
        if len(named) == 1:
            return next(iter(named.values()))
        # § end bbeczeamd.c
    # § bbeczeamd.d@kb5ag
    several = f", which could be {', '.join(named)}" if named else ""
    raise TypeConfigException(
        f"expected type {clazz} at {path_to_str(path)}, got {value!r}{several}"
    )


def _parse_literal(value: Any, args: tuple, path: str, strict: bool):
    # § b9pzfjy3a@x229c
    if any(v == value and type(v) is type(value) for v in args):
        return value
    if not strict and isinstance(value, str):
        # § b9pzfjy3a.a@cvj3h
        listed = _listed_number(value, args)
        if listed is not value:
            return listed
    raise TypeConfigException(
        f"expected one of {', '.join(map(str, args))} at {path_to_str(path)}, got {value}"
    )


def _read_time(text: str) -> time:
    # Python reads the day 20000101 as the time 20:00:01.01.
    # § one wcxge63vj.c@c5hwq
    if re.match(r"T?\d{7}", text):
        raise ValueError(f"{text!r} has more digits than a time")
    # § one wcxge63vj.d@5081b
    return time.fromisoformat(text)


def _read_date(text: str) -> date:
    # § one wcxge63vj.c@dzynd
    return isoparser().parse_isodate(_with_day(text))


def _read_datetime(value: str | date) -> datetime:
    if isinstance(value, date):
        # § wcxge63vj.b@t71te
        return datetime.combine(value, time())
    # § one wcxge63vj.d@mw682
    return isoparse(_with_day(value))


def _read_timedelta(value: str | relativedelta) -> timedelta:
    # § syv390wdh@3vnvx
    if isinstance(value, relativedelta):
        calendar = value.years or value.months
        duration = timedelta(
            days=value.days,
            hours=value.hours,
            minutes=value.minutes,
            seconds=value.seconds,
            microseconds=value.microseconds,
        )
    else:
        duration = parse_duration(value)
        calendar = isinstance(duration, Duration)
    if calendar:
        raise ValueError(f"years or months in {value!r}, which have no fixed length")
    return duration


def _read_relativedelta(value: str | timedelta) -> relativedelta:
    duration = value if isinstance(value, timedelta) else parse_duration(value)
    years = months = 0
    if isinstance(duration, Duration):
        years, months, duration = duration.years, duration.months, duration.tdelta
    # § one syv390wdh.a@ee5w4
    if years != int(years) or months != int(months):
        raise ValueError(f"years or months in {value!r}, which are not whole numbers")
    # § one syv390wdh@9ts76
    return relativedelta(
        years=int(years),
        months=int(months),
        days=duration.days,
        seconds=duration.seconds,
        microseconds=duration.microseconds,
    )


# What each type loads from, beside a value of its own, and how.
# § one wcxge63vj@4xbw8, gjwywnjqq@w05yk
_READERS = {
    # § one jtrwqnx3s.c@5z9jk
    bytes: (str, str.encode),
    # § one jtrwqnx3s.b@k9s1f
    UUID: (str, UUID),
    time: (str, _read_time),
    date: (str, _read_date),
    datetime: ((str, date), _read_datetime),
    timedelta: ((str, relativedelta), _read_timedelta),
    relativedelta: ((str, timedelta), _read_relativedelta),
}


def _parse_written(value: Any, clazz: type, path: str):
    # Python counts a datetime as a date.
    # § one wcxge63vj.c@x1ccf
    if isinstance(value, clazz) and not (clazz is date and isinstance(value, datetime)):
        return value
    sources, read = _READERS[clazz]
    # § one gjwywnjqq.b@844w9
    source = __parse_type(value, clazz, path, isinstance(value, sources))
    # § one wcxge63vj.a@92158, gjwywnjqq.a@x7sb3
    try:
        return read(source)
    except (ValueError, OverflowError) as e:
        # § n5qb359q3.g@6cbqy
        raise ParseException(
            f"expected type {clazz} at {path_to_str(path)}, cannot parse due to {e}"
        )
