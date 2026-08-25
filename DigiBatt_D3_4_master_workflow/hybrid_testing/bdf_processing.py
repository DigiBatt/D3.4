"""Shared battfeed BDF to BDAT step processing."""

from __future__ import annotations

import math
from importlib.metadata import version
from pathlib import Path
from typing import Any, Mapping


def adapt_battfeed_bdf_for_bdat(frame: Any) -> Any:
    """Translate current battfeed BDF headers to the BDAT 0.28 names."""

    rename = {
        "test_time_second": "Test Time / s",
        "voltage_volt": "Voltage / V",
        "current_ampere": "Current / A",
        "power_watt": "Power / W",
        "surface_temperature_celsius": "Surface Temperature T1 / degC",
        "ambient_temperature_celsius": "Ambient Temperature / degC",
        "step_count": "Step Count / 1",
        "cycle_count": "Cycle Count / 1",
        "unix_time_second": "Unix Time / s",
    }
    required = ("test_time_second", "voltage_volt", "current_ampere")
    missing = [name for name in required if name not in frame.columns]
    if missing:
        raise ValueError(f"BDF input is missing required columns: {missing}")
    return frame.rename(
        columns={key: value for key, value in rename.items() if key in frame.columns}
    )


def analyse_bdf_steps(
    bdf_path: str | Path,
    identity: Mapping[str, Any],
    *,
    cycling_name: str,
    source_bdf: str,
) -> dict[str, Any]:
    """Use BDAT to identify the protocol steps in one battfeed BDF file."""

    import bdat
    import pandas as pd
    from bdat.resources.dataspec.bdf import BDFDataSpec

    path = Path(bdf_path)
    raw = pd.read_csv(path)
    frame = adapt_battfeed_bdf_for_bdat(raw)
    battery_type = bdat.BatterySpecies(
        str(identity["cell_model"]),
        capacity=float(identity["nominal_capacity_ah"]),
        endOfChargeVoltage=float(identity["maximum_voltage_volt"]),
        endOfDischargeVoltage=float(identity["minimum_voltage_volt"]),
    )
    battery = bdat.Battery(str(identity["cell_name"]), type=battery_type)
    cycling = bdat.Cycling(cycling_name, object=battery)
    dataspec = BDFDataSpec.from_df(frame)
    cycling_data = bdat.CyclingData(cycling, frame, dataspec)
    steplist = bdat.steps.find_steps(cycling_data)

    rows: list[dict[str, Any]] = []
    for step in steplist:
        row = {
            "step_id": int(step.stepId),
            "type": type(step).__name__,
            "start_second": float(step.start),
            "end_second": float(step.end),
            "duration_second": float(step.duration),
            "charge_ah": float(step.charge),
        }
        for attribute in (
            "current",
            "voltage",
            "voltageStart",
            "voltageEnd",
            "currentStart",
            "currentEnd",
            "power",
            "rmse",
        ):
            if hasattr(step, attribute):
                value = getattr(step, attribute)
                if value is not None and not (
                    isinstance(value, float) and math.isnan(value)
                ):
                    row[attribute] = float(value)
        rows.append(row)

    return {
        "tool": f"bdat/{version('bdat')}",
        "source_bdf": source_bdf,
        "row_count": int(len(frame)),
        "step_count": int(len(rows)),
        "steps": rows,
    }
