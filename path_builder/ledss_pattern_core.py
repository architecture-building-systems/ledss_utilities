"""
LEDSS pattern core: sun path, calibrated channel mapping and LEDSS file format.

Pure functions, no GUI, so patterns can be generated and checked from scripts
or the command line (see generate_pattern_cli.py).

Conventions
-----------
- Facade azimuth: compass degrees (180 = due south).
- Azimuth limit: minutes with the sun more than 78 deg from the facade normal
  (beyond the LEDSS travel) are dropped by default. LEDSS azimuth is the sun
  azimuth relative to the facade normal, east positive:
      ledss_azimuth = -(sun_azimuth - facade_azimuth)
  With facade_azimuth = 180 this is identical to the original GUI.
- Irradiance target: lamp normal irradiance = TMY GHI (ZCBSL convention).
- LEDSS import file: semicolon-separated, no header, 108 columns:
      minute; x_position; y_position; IR_1..IR_35; CW_1..CW_35; WW_1..WW_35
  Note the channel order IR, CW, WW in the import file. Reference files with
  timestamps and the simulator log use IR, WW, CW.

Channel mapping (calibrated, replaces the binned / 10 %-step / dummy mapping)
---------------------------------------------------------------------------
Two calibration constants from a normal-incidence pyranometer calibration:
  k_ratio : irradiance [W/m2] at scale s = 1 of the ratio setting
            (default IR 14 / WW 30 / CW 43)
  k_white : irradiance [W/m2] at scale s = 1 of the white-only setting
            (default IR 0 / WW 30 / CW 43)
For a target G:
  1. ratio band : s = G / k_ratio; use the ratio setting if every non-zero
                  channel rounds to >= floor (default 10 %).
  2. white band : else s = G / k_white; use the white-only setting if every
                  non-zero channel rounds to >= floor.
  3. off        : else all channels 0.
Channels are integers (1 % steps), never between 0 and floor. Above the cap of any
ratio channel the whole setting is held at the cap (band "ratio_limited"), so the
channel ratio, and with it the spectrum, never changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

N_MODULES = 35
CHANNELS_LOG_ORDER = ("IR", "WW", "CW")      # reference files, simulator log
CHANNELS_FILE_ORDER = ("IR", "CW", "WW")     # LEDSS import file
LEDSS_N_COLUMNS = 3 + 3 * N_MODULES          # 108


# ---------------------------------------------------------------------------
# Calibration and channel mapping
# ---------------------------------------------------------------------------
@dataclass
class ChannelCalibration:
    """Linear calibration of the two LED settings used for patterns."""

    k_ratio: float                                  # W/m2 at s = 1 of ratio
    k_white: float                                  # W/m2 at s = 1 of white
    ratio: Tuple[float, float, float] = (14, 30, 43)  # IR, WW, CW
    white: Tuple[float, float, float] = (0, 30, 43)   # IR, WW, CW
    floor: int = 10                                 # no channel in (0, floor)
    max_pct: Tuple[int, int, int] = (60, 60, 60)    # IR, WW, CW caps
    source: str = "manual"
    provisional: bool = False
    notes: list = field(default_factory=list)

    @property
    def g_ratio_min(self) -> float:
        """Lowest target that keeps every ratio channel >= floor."""
        return _band_min(self.ratio, self.k_ratio, self.floor)

    @property
    def g_white_min(self) -> float:
        """Lowest target that keeps every white channel >= floor."""
        return _band_min(self.white, self.k_white, self.floor)

    @property
    def g_ratio_max(self) -> float:
        """Highest target before a ratio channel hits its cap."""
        return min(m / r * self.k_ratio for r, m in zip(self.ratio, self.max_pct) if r > 0)


def _band_min(setting, k, floor) -> float:
    # smallest non-zero channel must round to >= floor: value >= floor - 0.5
    smallest = min(v for v in setting if v > 0)
    return (floor - 0.5) / smallest * k


def _scaled(setting, s) -> Tuple[int, int, int]:
    return tuple(int(round(v * s)) if v > 0 else 0 for v in setting)


def _valid(values, floor) -> bool:
    return all(v == 0 or v >= floor for v in values) and any(v > 0 for v in values)


def map_channels(g: float, cal: ChannelCalibration) -> Tuple[int, int, int, str]:
    """Return (IR, WW, CW, band) for a target irradiance g [W/m2]."""
    if not np.isfinite(g) or g <= 0:
        return 0, 0, 0, "off"
    ch = _scaled(cal.ratio, g / cal.k_ratio)
    if _valid(ch, cal.floor):
        if any(v > m for v, m in zip(ch, cal.max_pct)):
            # Scale the whole setting down to the first channel cap, so the
            # spectrum (channel ratio) is kept; irradiance plateaus at g_ratio_max.
            s_max = min(m / r for r, m in zip(cal.ratio, cal.max_pct) if r > 0)
            ch = tuple(min(int(round(v * s_max)), m) if v > 0 else 0
                       for v, m in zip(cal.ratio, cal.max_pct))
            return (*ch, "ratio_limited")
        return (*ch, "ratio")
    ch = _scaled(cal.white, g / cal.k_white)
    if _valid(ch, cal.floor):
        return (*ch, "white")
    return 0, 0, 0, "off"


def fit_calibration(cal_csv: Path | str, ratio=(14, 30, 43), white=(0, 30, 43),
                    **kwargs) -> ChannelCalibration:
    """
    Fit k_ratio and k_white from a calibration table.

    Expected columns: series ('ratio' or 'white'), IR, WW, CW, G_mean_Wm2.
    Scale s per row = mean of channel / setting over the non-zero channels.
    k is the least-squares slope through the origin of G against s.
    """
    df = pd.read_csv(cal_csv)
    need = {"series", "IR", "WW", "CW", "G_mean_Wm2"}
    missing = need - set(df.columns)
    if missing:
        raise ValueError(f"calibration file lacks columns: {sorted(missing)}")
    ks = {}
    for name, setting in (("ratio", ratio), ("white", white)):
        sub = df[df["series"].str.lower() == name]
        if len(sub) < 2:
            raise ValueError(f"need at least 2 '{name}' rows in {cal_csv}")
        s = np.mean([sub[c] / v for c, v in zip(CHANNELS_LOG_ORDER, setting) if v > 0], axis=0)
        g = sub["G_mean_Wm2"].to_numpy(float)
        ks[name] = float(np.sum(s * g) / np.sum(s * s))
    return ChannelCalibration(k_ratio=ks["ratio"], k_white=ks["white"], ratio=tuple(ratio),
                              white=tuple(white), source=str(cal_csv), **kwargs)


# Provisional constants from thesis Phase 1 (Haederli 2026), normal incidence:
#   IR14/WW30/CW43 -> 560.5 W/m2 (exp 116); 0/44/44 -> 446.5 W/m2 (exp 112).
# k_white is extrapolated from 0/44/44 to 0/30/43 by total white percentage
# (88 % -> 73 %), so it is an estimate only. Replace with a calibration run.
PROVISIONAL = dict(k_ratio=560.5, k_white=446.5 * 73 / 88)


def provisional_calibration() -> ChannelCalibration:
    return ChannelCalibration(**PROVISIONAL, source="provisional (thesis Phase 1 points)",
                              provisional=True)


# ---------------------------------------------------------------------------
# Sun path
# ---------------------------------------------------------------------------
def load_epw(epw_path: Path | str):
    import pvlib
    data, meta = pvlib.iotools.read_epw(str(epw_path))
    return data, meta


def sunpath_for_day(data: pd.DataFrame, meta: dict, month: int, day: int,
                    facade_azimuth: float = 180.0,
                    azimuth_limit: Optional[float] = 78.0,
                    clip_azimuth: Optional[float] = None,
                    start: Optional[str] = None, end: Optional[str] = None) -> pd.DataFrame:
    """
    Minute-by-minute sun path for one TMY day, for the minutes the simulator
    can reach: sun above the horizon and |relative azimuth| <= azimuth_limit
    (default 78 deg, the LEDSS travel limit). Minutes outside are dropped.
    azimuth_limit=None keeps the whole facade half-space (|rel. az| <= 90 deg),
    as the original GUI did; clip_azimuth then optionally clips the position.

    Same time handling as the original GUI (EPW index, GHI interpolated in time).
    start/end ('HH:MM', local standard time of the EPW) optionally cut a window.
    Returns columns: ghi, temp_air, azimuth, elevation, ledss_azimuth.
    """
    import pvlib
    day_data = data[(data["month"] == month) & (data["day"] == day)]
    if day_data.empty:
        raise ValueError(f"no EPW data for {month:02d}-{day:02d}")
    times = pd.date_range(start=day_data.index[0], end=day_data.index[-1], freq="min")
    pos = pvlib.solarposition.get_solarposition(times, meta["latitude"], meta["longitude"])
    for col in ("ghi", "temp_air"):
        pos[col] = day_data[col].reindex(pos.index).interpolate(method="time").fillna(
            0 if col == "ghi" else day_data[col].mean())
    rel = (pos["azimuth"] - facade_azimuth + 180) % 360 - 180
    pos["ledss_azimuth"] = -rel
    lim = 90.0 if azimuth_limit is None else float(azimuth_limit)
    out = pos[(pos["elevation"] >= 0) & (rel.abs() <= lim)].copy()
    if clip_azimuth is not None:
        out["ledss_azimuth"] = out["ledss_azimuth"].clip(-clip_azimuth, clip_azimuth)
    if start or end:
        t = out.index.strftime("%H:%M")
        mask = np.ones(len(out), bool)
        if start:
            mask &= t >= start
        if end:
            mask &= t <= end
        out = out[mask]
    return out[["ghi", "temp_air", "azimuth", "elevation", "ledss_azimuth"]]


def apply_channels(path: pd.DataFrame, cal: ChannelCalibration) -> pd.DataFrame:
    out = path.copy()
    mapped = [map_channels(g, cal) for g in out["ghi"].to_numpy(float)]
    out[["IR", "WW", "CW"]] = [m[:3] for m in mapped]
    out["band"] = [m[3] for m in mapped]
    return out


# ---------------------------------------------------------------------------
# File formats
# ---------------------------------------------------------------------------
def to_ledss_format(pattern: pd.DataFrame) -> pd.DataFrame:
    """108-column LEDSS import table (same layout as the GUI export)."""
    cols = {"minute": np.arange(len(pattern)),
            "x_position": pattern["ledss_azimuth"].round(2).to_numpy(),
            "y_position": pattern["elevation"].round(2).to_numpy()}
    for ch in CHANNELS_FILE_ORDER:
        v = pattern[ch].round(0).astype(int).clip(lower=0).to_numpy()
        for i in range(1, N_MODULES + 1):
            cols[f"{ch}_{i}"] = v
    df = pd.DataFrame(cols)
    assert df.shape[1] == LEDSS_N_COLUMNS
    return df


def reference_to_ledss(reference_csv: Path | str, out_csv: Path | str) -> pd.DataFrame:
    """Convert a '_with_timestamps' reference file (ghi, ledss_azimuth,
    elevation, IR, WW, CW) into the LEDSS import format."""
    ref = pd.read_csv(reference_csv, index_col=0)
    df = to_ledss_format(ref)
    df.to_csv(out_csv, sep=";", index=False, header=False)
    return df


def validate_ledss_file(path: Path | str, floor: int = 10, azimuth_limit: float = 78.0) -> list:
    """Return a list of problems (empty = file looks valid)."""
    problems = []
    raw = pd.read_csv(path, sep=";", header=None)
    if raw.shape[1] != LEDSS_N_COLUMNS:
        problems.append(f"{raw.shape[1]} columns, expected {LEDSS_N_COLUMNS}")
        return problems
    if not (raw[0].diff().dropna() == 1).all() or raw[0].iloc[0] != 0:
        problems.append("minute column is not 0, 1, 2, ...")
    if raw[1].abs().max() > azimuth_limit + 1e-9:
        problems.append(f"x_position outside +/-{azimuth_limit:g} deg (LEDSS travel)")
    if (raw[2] < 0).any() or (raw[2] > 90).any():
        problems.append("y_position outside 0-90 deg")
    for k, ch in enumerate(CHANNELS_FILE_ORDER):
        block = raw.iloc[:, 3 + k * N_MODULES: 3 + (k + 1) * N_MODULES]
        if not block.nunique(axis=1).eq(1).all():
            problems.append(f"{ch}: modules differ within a row")
        v = block.iloc[:, 0]
        bad = ((v > 0) & (v < floor)).sum()
        if bad:
            problems.append(f"{ch}: {bad} rows between 0 and {floor} %")
    return problems


def write_pattern(pattern: pd.DataFrame, out_dir: Path | str, tag: str,
                  cal: Optional[ChannelCalibration] = None) -> dict:
    """Write the import file, the reference file and the hall setpoint file."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if cal is not None and cal.provisional:
        tag = f"{tag}_PROVISIONAL"
    files = {
        "ledss": out_dir / f"ledss_control_pattern_{tag}.csv",
        "reference": out_dir / f"ledss_control_pattern_{tag}_with_timestamps.csv",
        "hall": out_dir / f"hall_setpoint_{tag}.csv",
    }
    to_ledss_format(pattern).to_csv(files["ledss"], sep=";", index=False, header=False)
    ref_cols = ["ghi", "ledss_azimuth", "elevation", "IR", "WW", "CW"] + (
        ["band"] if "band" in pattern else [])
    pattern[ref_cols].to_csv(files["reference"])
    hall = pd.DataFrame({"minute": np.arange(len(pattern)),
                         "hall_T_set": pattern["temp_air"].round(1).to_numpy()},
                        index=pattern.index)
    hall.to_csv(files["hall"])
    return files


def summarize(pattern: pd.DataFrame, cal: Optional[ChannelCalibration] = None) -> str:
    lines = [f"rows (minutes): {len(pattern)}",
             f"time: {pattern.index[0]} -> {pattern.index[-1]}",
             f"GHI target: {pattern['ghi'].min():.0f}-{pattern['ghi'].max():.0f} W/m2",
             f"LEDSS azimuth: {pattern['ledss_azimuth'].min():.1f} to {pattern['ledss_azimuth'].max():.1f} deg",
             f"elevation: {pattern['elevation'].min():.1f}-{pattern['elevation'].max():.1f} deg"]
    if "band" in pattern:
        lines.append("bands (minutes): " + ", ".join(f"{k}={v}" for k, v in pattern["band"].value_counts().items()))
    if cal is not None:
        lines.append(f"calibration: {cal.source}; k_ratio={cal.k_ratio:.1f}, k_white={cal.k_white:.1f} W/m2; "
                     f"ratio band from {cal.g_ratio_min:.0f} W/m2, white band from {cal.g_white_min:.0f} W/m2"
                     + ("  [PROVISIONAL]" if cal.provisional else ""))
    return "\n".join(lines)
