"""Find the steps of cell 1173's pulse test with BDAT and compare them with the steps the cycler recorded."""
import collections
import json

import bdat
import pandas as pd
from importlib.metadata import version
from bdat.resources.dataspec.bdf import BDFDataSpec

from fit_1173 import HERE, load


def main():
    data, recorded = load()
    frame = pd.DataFrame({"Test Time / s": data["t"], "Current / A": data["i"], "Voltage / V": data["v"]}).drop_duplicates("Test Time / s")
    cell = bdat.Battery("DigiBatt cell 1173", type=bdat.BatterySpecies("BAK N21700CG-50", capacity=5.0, endOfChargeVoltage=4.2, endOfDischargeVoltage=2.5))
    steps = list(bdat.steps.find_steps(bdat.CyclingData(bdat.Cycling("pulse test", object=cell), frame, BDFDataSpec.from_df(frame))))
    kinds = collections.Counter(type(step).__name__ for step in steps)
    # The cycler writes a change of step, and so does a change of current by more than a tenth of an ampere.
    expected = [(a, b) for a, b, status, _ in recorded if status in ("CHA", "DCH", "PAU")]
    starts = [float(step.start) for step in steps]
    near = lambda t: min(abs(t - s) for s in starts)
    hit = sum(near(data["t"][a]) <= 3 for a, _ in expected)
    print(f"bdat {version('bdat')}: {len(steps)} steps {dict(kinds)}")
    print(f"cycler: {len(expected)} steps, {hit} of them start within 3 s of a step found")
    pulses = [s for s in steps if 8 <= s.duration <= 12 and abs(abs(getattr(s, "current", 0) or 0) - 5) < 0.1]
    print(f"10 s pulses found: {len(pulses)} of {sum(1 for a, b in expected if 8 <= data['t'][b - 1] - data['t'][a] <= 12)}")
    (HERE / "results/cg50-1173.steps.json").write_text(json.dumps([{"type": type(s).__name__, "start_second": round(float(s.start), 2),
        "duration_second": round(float(s.duration), 2), "charge_ah": round(float(s.charge), 4)} for s in steps], indent=1) + "\n", encoding="utf-8")
    return steps


if __name__ == "__main__":
    main()
