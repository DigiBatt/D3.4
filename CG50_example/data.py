"""Data access and analysis: a CG50 cell and its rate test from the project database, and the discharges in it.

The cell is found by its identifier. Its record names the specification and the datasets (battwin, Task T2.4).
BDAT finds the discharges. Needs a network connection and no account.
"""
import json
from pathlib import Path

import bdat
import numpy as np
import pandas as pd
from bdat.resources.dataspec.bdf import BDFDataSpec
from battwin import load_dataset, pull, save

CELL = "https://w3id.org/battinfo/id/1001/cell/3sxd-h063-4dg7-a49g"
RESULTS = Path(__file__).resolve().parent / "results"


def main():
    RESULTS.mkdir(exist_ok=True)
    twin = pull(CELL)
    print(twin.summary())
    source = next(link.uri for link in twin.data if link.role == "measurement")
    table = load_dataset(source)
    t, i, v = (np.array(table[name]) for name in ("test_time_second", "current_ampere", "voltage_volt"))
    save(twin, RESULTS / "cell.twin.json")

    frame = pd.DataFrame({"Test Time / s": t, "Current / A": i, "Voltage / V": v}).drop_duplicates("Test Time / s")
    species = bdat.BatterySpecies("BAK N21700CG-50", capacity=5.0, endOfChargeVoltage=4.2, endOfDischargeVoltage=2.5)
    test = bdat.Cycling("rate test", object=bdat.Battery("cell", type=species))
    steps = list(bdat.steps.find_steps(bdat.CyclingData(test, frame, BDFDataSpec.from_df(frame))))
    # Everything between two rests belongs together: BDAT splits the 3C discharge into several steps.
    rests = [step for step in steps if type(step).__name__ == "Pause"]
    found = []
    for rest, after in zip(rests, rests[1:]):
        between = [step for step in steps if rest.start < step.start < after.start]
        if sum(step.charge for step in between) < -1:
            current = min(step.current for step in between if type(step).__name__ == "CCStep")
            start, end = float(between[0].start), float(between[-1].start + between[-1].duration)
            found.append({"rate": round(-current / 5.0, 1), "start_second": start, "end_second": end,
                          "rest_until_second": float(after.start + min(after.duration, 1800.0))})
    print(f"{len(t)} samples, {len(steps)} steps, discharges at", ", ".join(f"{d['rate']:g}C" for d in found))
    assert [d["rate"] for d in found] == [0.2, 0.5, 1.0, 2.0, 3.0]
    np.savez_compressed(RESULTS / "measured.npz", t=t, i=i, v=v)
    (RESULTS / "discharges.json").write_text(json.dumps({"dataset": source, "discharges": found}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
