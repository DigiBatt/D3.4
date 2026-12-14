"""Write the twin of cell 1173 and run its stored model with battwin instead of the fitting code."""
import json
from pathlib import Path

import numpy as np
from battwin import ModelBinding, new_envelope, save, validate_dict
from battwin.ecm import validate_ecm_ps_file
from battwin.sim import simulate

from fit_1173 import HERE, SPECIFICATION, cut, load, rmse, segments


def main():
    path = HERE / "results/cg50-1173.ecm-ps.json"
    assert validate_ecm_ps_file(path) == []
    document = json.loads(path.read_text(encoding="utf-8"))
    twin = new_envelope(label="BAK N21700CG-50, DigiBatt cell 1173", chemistry="NCA", created_by="DigiBatt D3.4")
    twin = twin.model_copy(update={
        "specification": twin.specification.model_copy(update={"battinfo_record": SPECIFICATION, "nominal_capacity_ah": 5.0, "nominal_voltage_volt": 3.6}),
        "models": [ModelBinding(kind="custom", name=document["Header"]["Title"], inline=document)]})
    assert validate_dict(twin.to_dict()) == []
    save(twin, HERE / "results/cg50-1173.twin.json")
    data, steps = load()
    found, full = segments(data, steps)
    longs = [(a, b) for kind, a, b in found if kind == "step"]
    capacity = document["Parameterisation"]["Cell"]["Nominal cell capacity [A.h]"]
    soc = lambda n: 1 - n * 0.4889 / capacity
    out = {}
    for name, (a, b), start in [("1C discharge", full, 1.0)] + [(f"step from {100 * soc(n):.0f} %", longs[n], soc(n)) for n in (0, 4, 8)]:
        t, i, v, keep = cut(data, a, b)
        result = simulate(twin, {"test_time_second": t.tolist(), "current_ampere": i.tolist()}, initial_soc=float(start))
        times = result.columns["test_time_second"]
        model = np.interp(t, times, result.columns["voltage_volt"])
        out[name] = rmse((model - v)[keep & (t <= times[-1])])
        print(f"{name:20s} RMSE {out[name]:5.1f} mV, {out[name] / 36:.1f} % of 3.6 V, simulated {times[-1]:.0f} of {t[-1]:.0f} s")
    return out


if __name__ == "__main__":
    errors = main()
    assert errors["1C discharge"] < 0.05 * 3600, "the twin misses the project target of 5 %"
