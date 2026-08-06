"""Inspect the HPPC parquet file and export one segmented pulse.

The segmentation follows the logic used in
``ecm_fitting_pulses_pybop26.3.ipynb``.  Run from any directory with::

    python extract_parquet.py [pulse_number]

The selected pulse is written in the directory DigiBatt_D3_4_master_workflow/inputs as
``DigiBatt_CG50_1173_HPPC_pulse_<number>.csv``.
"""

from pathlib import Path
import sys

import pandas as pd


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
DATA_DIR = SCRIPT_DIR / "data"
OUTPUT_DIR = PROJECT_ROOT / "DigiBatt_D3_4_master_workflow" / "inputs"
PARQUET_PATH = DATA_DIR / "DigiBatt_CG50_1173_HPPC.parquet"


def extract_hppc_pulses(df: pd.DataFrame, pulse_max: int | None = None) -> dict[int, pd.DataFrame]:
    """Return HPPC pulses keyed by their one-based pulse number."""
    required = {"Timestamp", "Current#A", "Status", "Voltage#V"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    timestamp = pd.to_datetime(df["Timestamp"], format="mixed")
    simulation_time = (timestamp - timestamp.iloc[0]).dt.total_seconds()

    # Match the notebook convention: positive current means discharge.
    data = pd.DataFrame(
        {
            "time": simulation_time,
            "current": -pd.to_numeric(df["Current#A"]),
            "status": df["Status"].astype(str).str.strip().str.upper(),
            "voltage": pd.to_numeric(df["Voltage#V"]),
        }
    )
    data["step_label"] = data["status"].ne(data["status"].shift()).cumsum()
    steps = list(data.groupby("step_label", sort=True))
    statuses = [step["status"].iloc[0] for _, step in steps]

    charge_indices = [i for i, status in enumerate(statuses) if status == "CHA"]
    if len(charge_indices) < 2:
        raise ValueError("Second full-charge (CHA) step not found.")
    start = charge_indices[1] + 1
    if start >= len(statuses) or statuses[start] != "PAU":
        raise ValueError("Expected PAU step after the second CHA step.")

    i = start + 1
    pulse_number = 0
    pulses = {}
    while i < len(steps) and (pulse_max is None or pulse_number < pulse_max):
        labels = statuses[i : i + 4]
        extra = steps[i - 1][1].iloc[[-1]]

        if labels[:2] == ["DCH", "PAU"]:
            pulse_steps = [extra, steps[i][1], steps[i + 1][1]]
            i += 2
        elif labels[:4] == ["CHA", "PAU", "DCH", "PAU"] and pulse_number < 8:
            pulse_steps = [extra, steps[i][1], steps[i + 1][1], steps[i + 2][1], steps[i + 3][1]]
            i += 4
        elif labels[:2] == ["CHA", "PAU"]:
            pulse_steps = [extra, steps[i][1], steps[i + 1][1]]
            i += 2
        else:
            break

        pulse_number += 1
        pulses[pulse_number] = pd.concat(pulse_steps, ignore_index=True)[
            ["time", "current", "voltage"]
        ]

        # Skip the optional discharge/pause following a pulse.
        if i + 1 < len(statuses) and statuses[i : i + 2] == ["DCH", "PAU"]:
            i += 2
        elif i < len(statuses) and statuses[i] in {"DCH", "PAU"}:
            i += 1

    return pulses


def main() -> None:
    pulse_number = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    df = pd.read_parquet(PARQUET_PATH, engine="pyarrow")
    print(f"Loaded {len(df):,} rows from {PARQUET_PATH}")
    print(df.head())

    pulses = extract_hppc_pulses(df)
    if pulse_number not in pulses:
        raise ValueError(f"Pulse {pulse_number} not found; available pulses: {sorted(pulses)}")

    output_path = OUTPUT_DIR / f"DigiBatt_CG50_1173_HPPC_pulse_{pulse_number}.csv"
    pulses[pulse_number].to_csv(output_path, index=False)
    print(f"Extracted pulse {pulse_number}: {len(pulses[pulse_number]):,} rows")
    print(f"Saved: {output_path}")


if __name__ == "__main__":
    main()
