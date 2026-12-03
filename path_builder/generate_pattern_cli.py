"""
Command-line LEDSS pattern generator with calibrated channel mapping.

Examples
--------
# Warm day, facade due south, calibration from a pyranometer run:
python generate_pattern_cli.py --epw basel.epw --month 8 --day 10 \
    --calibration ledss_channel_calibration_3900.csv --out ./patterns

# Same, before calibration (files are marked PROVISIONAL):
python generate_pattern_cli.py --epw basel.epw --month 8 --day 10 --provisional --out ./patterns

# Midday window only:
python generate_pattern_cli.py --epw basel.epw --month 9 --day 9 --start 11:00 --end 13:54 \
    --provisional --out ./patterns --tag 09-09_short

# Convert an existing '_with_timestamps' reference file to the LEDSS import format:
python generate_pattern_cli.py --convert old_pattern_with_timestamps.csv --out ./patterns

# Check an import file:
python generate_pattern_cli.py --validate ledss_control_pattern_08-10.csv
"""

import argparse
import sys
from pathlib import Path

import ledss_pattern_core as core


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--epw", help="EPW weather file")
    p.add_argument("--month", type=int)
    p.add_argument("--day", type=int)
    p.add_argument("--facade-azimuth", type=float, default=180.0, help="compass deg, 180 = due south")
    p.add_argument("--azimuth-limit", type=float, default=78.0,
                   help="drop minutes with |LEDSS azimuth| above this (default 78 = LEDSS travel); "
                        "use --no-azimuth-limit to keep +/-90 as the original GUI")
    p.add_argument("--no-azimuth-limit", action="store_true")
    p.add_argument("--clip-azimuth", type=float, default=None,
                   help="with --no-azimuth-limit: clip LEDSS azimuth to +/- this value")
    p.add_argument("--start", help="window start HH:MM (EPW local standard time)")
    p.add_argument("--end", help="window end HH:MM")
    cal = p.add_mutually_exclusive_group()
    cal.add_argument("--calibration", help="calibration CSV: series, IR, WW, CW, G_mean_Wm2")
    cal.add_argument("--provisional", action="store_true", help="use provisional thesis constants")
    p.add_argument("--k-ratio", type=float, help="override k_ratio [W/m2]")
    p.add_argument("--k-white", type=float, help="override k_white [W/m2]")
    p.add_argument("--floor", type=int, default=10, help="lowest non-zero channel value [%%]")
    p.add_argument("--out", default=".", help="output directory")
    p.add_argument("--tag", help="file tag (default MM-DD)")
    p.add_argument("--convert", help="reference file to convert to LEDSS format")
    p.add_argument("--validate", help="LEDSS import file to check")
    a = p.parse_args(argv)

    if a.validate:
        problems = core.validate_ledss_file(a.validate, floor=a.floor,
                                            azimuth_limit=90.0 if a.no_azimuth_limit else a.azimuth_limit)
        print("OK" if not problems else "\n".join(problems))
        return 0 if not problems else 1

    if a.convert:
        src = Path(a.convert)
        name = src.name.replace("_with_timestamps", "")
        out = Path(a.out) / name
        core.reference_to_ledss(src, out)
        print(f"wrote {out}")
        return 0

    if not (a.epw and a.month and a.day):
        p.error("--epw, --month and --day are required to generate a pattern")
    if a.calibration:
        c = core.fit_calibration(a.calibration, floor=a.floor)
    elif a.provisional or (a.k_ratio and a.k_white):
        c = core.provisional_calibration()
        c.floor = a.floor
        if a.k_ratio and a.k_white:
            c.k_ratio, c.k_white = a.k_ratio, a.k_white
            c.source, c.provisional = "command line", False
    else:
        p.error("give --calibration, --provisional, or both --k-ratio and --k-white. "
                "There is no silent fallback to dummy values.")
    if a.k_ratio and a.calibration:
        c.k_ratio = a.k_ratio
    if a.k_white and a.calibration:
        c.k_white = a.k_white

    data, meta = core.load_epw(a.epw)
    path = core.sunpath_for_day(data, meta, a.month, a.day, facade_azimuth=a.facade_azimuth,
                                azimuth_limit=None if a.no_azimuth_limit else a.azimuth_limit,
                                clip_azimuth=a.clip_azimuth, start=a.start, end=a.end)
    pattern = core.apply_channels(path, c)
    tag = a.tag or f"{a.month:02d}-{a.day:02d}"
    files = core.write_pattern(pattern, a.out, tag, c)
    print(core.summarize(pattern, c))
    for k, f in files.items():
        print(f"{k}: {f}")
    problems = core.validate_ledss_file(files["ledss"], floor=c.floor,
                                        azimuth_limit=90.0 if a.no_azimuth_limit else a.azimuth_limit)
    print("validation: " + ("OK" if not problems else "; ".join(problems)))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
