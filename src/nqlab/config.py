"""Session configuration: anchors and windows, loaded from config/sessions.yaml.

Anchor times are stored as local New York clock time and resolved to UTC
per-date via ZoneInfo, never a fixed offset -- New York alternates between
EST (UTC-5) and EDT (UTC-4), so the same 09:30 anchor lands on a different
UTC hour depending on the date.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, field_validator

UTC = ZoneInfo("UTC")


def _parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


class Anchor(BaseModel):
    name: str
    time: time
    description: str = ""

    @field_validator("time", mode="before")
    @classmethod
    def _coerce_time(cls, value: object) -> object:
        return _parse_hhmm(value) if isinstance(value, str) else value

    def to_utc(self, on_date: date, tz: ZoneInfo) -> datetime:
        local_dt = datetime.combine(on_date, self.time, tzinfo=tz)
        return local_dt.astimezone(UTC)


class Window(BaseModel):
    name: str
    start: time
    end: time

    @field_validator("start", "end", mode="before")
    @classmethod
    def _coerce_time(cls, value: object) -> object:
        return _parse_hhmm(value) if isinstance(value, str) else value

    @property
    def crosses_midnight(self) -> bool:
        return self.end <= self.start

    def to_utc_bounds(self, on_date: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
        start_local = datetime.combine(on_date, self.start, tzinfo=tz)
        end_date = on_date + timedelta(days=1) if self.crosses_midnight else on_date
        end_local = datetime.combine(end_date, self.end, tzinfo=tz)
        return start_local.astimezone(UTC), end_local.astimezone(UTC)


class SessionConfig(BaseModel):
    timezone: str
    anchors: list[Anchor]
    windows: list[Window]

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def anchor(self, name: str) -> Anchor:
        for a in self.anchors:
            if a.name == name:
                return a
        raise KeyError(f"no anchor named {name!r}")

    def window(self, name: str) -> Window:
        for w in self.windows:
            if w.name == name:
                return w
        raise KeyError(f"no window named {name!r}")

    @classmethod
    def from_yaml(cls, path: Path | str) -> SessionConfig:
        data = yaml.safe_load(Path(path).read_text())
        return cls.model_validate(data)
