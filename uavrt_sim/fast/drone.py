"""The replay drone: a pose table read and interpolated (INTERFACES section 13, "The drone").

A pose table is a CSV file. First, comment lines `# key: value`: `start_utc` (ISO 8601, the UTC time
of time_s = 0) and `source` (where the poses came from), and optionally `max_gap_s` (below); readers
skip comment keys they do not know. Then a header and the columns

    time_s, drone_lat_deg, drone_lon_deg, drone_amsl_m, roll_deg, pitch_deg, yaw_deg

with time_s in seconds from start_utc, increasing. Between rows the pose is interpolated linearly in
time; yaw along the shorter way round the circle (the rows' yaws unwrapped first). A time outside
the table's span has no pose: the fast simulator does not simulate a pulse there and counts it.

`max_gap_s` (added by task w5-1; not in the contract): where two consecutive rows are further apart
than this, the time between them is outside the table too, so a track with holes in it can be one
table. Left out, every gap is interpolated, as the contract says.

The drone source interface, shared with w5-2's kinematic drone: pose_at(t_s) -> (GeoPoint of the
drone, Attitude). poses_at(t_s) is the same for many times at once.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from rf_prop.types import Attitude, GeoPoint

COLUMNS = ("time_s", "drone_lat_deg", "drone_lon_deg", "drone_amsl_m", "roll_deg", "pitch_deg", "yaw_deg")


def parse_utc(text: str) -> float:
    """ISO 8601 (with Z or an offset) to POSIX seconds."""
    t = dt.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"start_utc {text!r} has no time zone; give it in UTC with a Z")
    return t.timestamp()


def format_utc(unix_s: float) -> str:
    """POSIX seconds to ISO 8601 UTC with milliseconds and a Z."""
    ms = int(round(unix_s * 1000.0))
    t = dt.datetime.fromtimestamp(ms // 1000, dt.timezone.utc) + dt.timedelta(milliseconds=ms % 1000)
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class PoseTable:
    """A pose table in memory. Arrays of equal length; comments in file order."""

    comments: dict
    time_s: np.ndarray
    lat_deg: np.ndarray
    lon_deg: np.ndarray
    amsl_m: np.ndarray
    roll_deg: np.ndarray
    pitch_deg: np.ndarray
    yaw_deg: np.ndarray

    @property
    def start_utc_unix_s(self) -> float:
        return parse_utc(self.comments["start_utc"])

    @property
    def max_gap_s(self) -> float | None:
        v = self.comments.get("max_gap_s")
        return None if v in (None, "") else float(v)


def read_pose_table(path: str | Path) -> PoseTable:
    path = Path(path)
    comments: dict = {}
    header = None
    rows = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            s = line.strip()
            if not s:
                continue
            if s.startswith("#"):
                if ":" in s and header is None:
                    k, v = s[1:].split(":", 1)
                    comments[k.strip()] = v.strip()
                continue
            fields = [x.strip() for x in s.split(",")]
            if header is None:
                header = fields
                missing = [c for c in COLUMNS if c not in header]
                if missing:
                    raise ValueError(f"{path}: pose table lacks column(s) {missing}; it needs {list(COLUMNS)}")
                continue
            try:
                rows.append([float(fields[header.index(c)]) for c in COLUMNS])
            except (ValueError, IndexError) as e:
                raise ValueError(f"{path}, line {n}: {e}") from e
    for k in ("start_utc", "source"):
        if k not in comments:
            raise ValueError(f"{path}: pose table needs a '# {k}: ...' comment line")
    parse_utc(comments["start_utc"])
    if not rows:
        raise ValueError(f"{path}: pose table has no rows")
    a = np.array(rows, dtype=float)
    if not np.all(np.isfinite(a)):
        raise ValueError(f"{path}: pose table has empty or non-finite values")
    if np.any(np.diff(a[:, 0]) <= 0):
        raise ValueError(f"{path}: time_s must increase from row to row")
    return PoseTable(comments, *(a[:, i].copy() for i in range(len(COLUMNS))))


# One row as write_pose_table writes it: time to the millisecond, positions to 1e-7 degrees (about
# 1 cm), heights to the centimeter and angles to 0.01 degree.
ROW_FORMAT = "%.3f,%.7f,%.7f,%.2f,%.2f,%.2f,%.2f"


def write_pose_table(path: str | Path, table: PoseTable) -> None:
    """Write a pose table, each row as ROW_FORMAT."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for k, v in table.comments.items():
            f.write(f"# {k}: {v}\n")
        f.write(",".join(COLUMNS) + "\n")
        for r in zip(table.time_s, table.lat_deg, table.lon_deg, table.amsl_m, table.roll_deg, table.pitch_deg,
                     table.yaw_deg):
            f.write(ROW_FORMAT % r + "\n")


def as_written(row) -> tuple[float, ...]:
    """A row's seven values as they read back from a written pose table (ROW_FORMAT, then float):
    a drone that hands the chain these values gives the same pulses as a replay of its table."""
    return tuple(float(x) for x in (ROW_FORMAT % tuple(row)).split(","))


class ReplayDrone:
    """The drone of a pose table: pose_at(t_s) and poses_at(t_s), with t_s from start_utc."""

    def __init__(self, table: PoseTable | str | Path):
        self.table = table if isinstance(table, PoseTable) else read_pose_table(table)
        t = self.table
        self.start_s = float(t.time_s[0])
        self.end_s = float(t.time_s[-1])
        self.start_utc_unix_s = t.start_utc_unix_s
        self._yaw_unwrapped = np.degrees(np.unwrap(np.radians(t.yaw_deg)))

    def covered(self, t_s) -> np.ndarray:
        """True where the table has a pose: inside its span and not in a gap longer than max_gap_s."""
        t = np.asarray(t_s, dtype=float)
        tt = self.table.time_s
        ok = (t >= tt[0]) & (t <= tt[-1])
        gap = self.table.max_gap_s
        if gap is not None:
            j = np.clip(np.searchsorted(tt, t, side="right"), 1, len(tt) - 1)
            ok &= (tt[j] - tt[j - 1] <= gap) | (t == tt[j - 1]) | (t == tt[j])
        return ok

    def poses_at(self, t_s) -> dict[str, np.ndarray]:
        """Interpolated pose arrays at times t_s (NaN where not covered), plus "covered"."""
        t = np.asarray(t_s, dtype=float)
        tab = self.table
        ok = self.covered(t)
        out = {"covered": ok}
        for k, v in (("lat_deg", tab.lat_deg), ("lon_deg", tab.lon_deg), ("amsl_m", tab.amsl_m),
                     ("roll_deg", tab.roll_deg), ("pitch_deg", tab.pitch_deg), ("yaw_deg", self._yaw_unwrapped)):
            out[k] = np.where(ok, np.interp(t, tab.time_s, v), np.nan)
        # Back to PX4's range, -180 to 180 degrees.
        out["yaw_deg"] = np.where(ok, (out["yaw_deg"] + 180.0) % 360.0 - 180.0, np.nan)
        return out

    def pose_at(self, t_s: float) -> tuple[GeoPoint, Attitude]:
        p = self.poses_at(np.array([t_s]))
        if not p["covered"][0]:
            raise ValueError(f"no pose at t = {t_s} s: outside the pose table")
        return (GeoPoint(float(p["lat_deg"][0]), float(p["lon_deg"][0]), float(p["amsl_m"][0])),
                Attitude(float(p["roll_deg"][0]), float(p["pitch_deg"][0]), float(p["yaw_deg"][0])))


def yaw_close(a_deg, b_deg) -> np.ndarray:
    """The smaller angle between two yaws, degrees (for tests)."""
    d = (np.asarray(a_deg) - np.asarray(b_deg) + 180.0) % 360.0 - 180.0
    return np.abs(d)


__all__ = ["COLUMNS", "ROW_FORMAT", "PoseTable", "ReplayDrone", "as_written", "format_utc", "parse_utc",
           "read_pose_table", "write_pose_table", "yaw_close"]
