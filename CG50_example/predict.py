"""Prediction: run the twin on all five discharges, compare with the measurement and store the predictions as records.

The stored twin is run with battwin (PyBaMM). Both curves are compared over the capacity they have in common, as in
the records of the database. The records are written to results/records and not sent anywhere.
"""
import json

import numpy as np
from battwin import load, write_records
from battwin.sim import simulate

from model import FITTED, PREDICTED, RESULTS, measured


def compare(twin, t, i, v, steady, n):
    """RMSE and mean difference in mV, and the capacity of the twin against the measured one in percent."""
    t, i, v, steady = t[:n], i[:n], v[:n], steady[:n]
    # The simulation goes on at the last current until the voltage limit, to find the capacity of the twin.
    longer = np.r_[t, t[-1] * 1.2]
    result = simulate(twin, {"test_time_second": longer.tolist(), "current_ampere": np.r_[i, i[-1]].tolist()}, initial_soc=1.0)
    times, volts = (np.array(result.columns[name]) for name in ("test_time_second", "voltage_volt"))
    common = steady & (t <= times[-1])
    error = np.interp(t, times, volts) - v
    passed = lambda until: float(np.interp(until, t, -np.cumsum(i * np.diff(t, prepend=0)) / 3600)) + max(0.0, until - t[-1]) * -i[-1] / 3600
    return {"voltage_rmse_mv": 1e3 * float(np.sqrt(np.mean(error[common] ** 2))), "mean_difference_mv": 1e3 * float(np.mean(error[common])),
            "capacity_difference_percent": float(100 * (passed(times[-1]) / passed(t[-1]) - 1))}, times, volts


def main():
    twin = load(RESULTS / "cg50-44.twin.json")
    data, report, curves = measured(), {}, {}
    nominal = twin.specification.nominal_voltage_volt
    for rate, values in data.items():
        found, times, volts = compare(twin, *values)
        found["percent_of_nominal_voltage"] = found["voltage_rmse_mv"] / nominal / 10
        report[f"{rate:g}C"] = {"use": "fitted" if rate in FITTED else "predicted", **{k: round(x, 1) for k, x in found.items()}}
        curves[f"time_{rate:g}"], curves[f"voltage_{rate:g}"] = times, volts
        print(f"{rate:3g}C", report[f"{rate:g}C"])
    (RESULTS / "result.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    np.savez_compressed(RESULTS / "predicted.npz", **curves)

    source = json.loads((RESULTS / "discharges.json").read_text(encoding="utf-8"))["dataset"]
    for rate in PREDICTED:
        t, i, _, _, n = data[rate]
        result = simulate(twin, {"test_time_second": t[:n].tolist(), "current_ampere": i[:n].tolist()}, initial_soc=1.0)
        written = write_records(twin, result, folder=RESULTS / "records", name=f"CG50 DLR cell 44, {rate:g}C discharge predicted by its twin",
                                kind="rate_capability", license="cc-by-4.0", based_on=[source])
        print("records", written.folder.name)
    assert all(found["percent_of_nominal_voltage"] < 5 for found in report.values()), "the twin misses the project target of 5 %"


if __name__ == "__main__":
    main()
