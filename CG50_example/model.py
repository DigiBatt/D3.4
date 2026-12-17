"""Model: fit an equivalent circuit to two of the five discharges and store it in the twin.

Fit    0.2C and 1C, each with the 30 min of rest after it. The other three discharges are not used here.
Model  Open-circuit voltage and two RC elements. The open-circuit voltage and the resistances are tables over the
       state of charge, the two time constants are the same for the whole range.

The choice of the two discharges was made before any result was known. checks.py shows how much it matters.
Currents are positive on charge, as in BDF. 100 % state of charge is the full cell, and the capacity is that of the
0.2C discharge. The least-squares fit is a script of its own, because PyBOP fits constants and not tables.
"""
import json
from pathlib import Path

import numpy as np
from battwin import ModelBinding, load, save
from battwin.ecm import validate_ecm_ps_file
from scipy.optimize import least_squares

try:
    from numba import njit
except ImportError:  # works without it, about ten times slower
    njit = lambda **_: (lambda function: function)

RESULTS = Path(__file__).resolve().parent / "results"
FITTED, PREDICTED = (0.2, 1.0), (0.5, 2.0, 3.0)
VOLTAGE_POINTS, RESISTANCE_POINTS = np.linspace(0, 1, 41), np.linspace(0, 1, 11)
NV, NR = len(VOLTAGE_POINTS), len(RESISTANCE_POINTS)


def measured():
    """rate -> time, current, voltage, samples to compare, number of samples under load. Starts with the rest before."""
    data = np.load(RESULTS / "measured.npz")
    listed = json.loads((RESULTS / "discharges.json").read_text(encoding="utf-8"))["discharges"]
    out = {}
    for item in listed:
        a, b, c = np.searchsorted(data["t"], [item["start_second"], item["end_second"] + 0.5, item["rest_until_second"]])
        while data["i"][a - 1] < -0.05:  # BDAT leaves out the samples in which the current rises
            a -= 1
        while data["i"][b - 1] > -0.05:
            b -= 1
        part = slice(a - 1, c)
        t, i, v = data["t"][part] - data["t"][a - 1], data["i"][part].copy(), data["v"][part]
        i[0] = 0.0
        steady = np.abs(np.diff(i, prepend=i[0])) < 0.25 * item["rate"]
        out[item["rate"]] = (t, i, v, steady, b - a + 1)
    return out


def charge(t, i):
    return float(np.sum(i * np.diff(t, prepend=t[0])) / 3600)


@njit(cache=False)
def relax(decay, target):
    out, u = np.empty(len(decay)), 0.0
    for n in range(len(decay)):
        u = u * decay[n] + target[n] * (1 - decay[n])
        out[n] = u
    return out


def voltage(p, t, i, capacity):
    """Voltage of the circuit from full charge; the current of a sample holds since the one before."""
    dt = np.diff(t, prepend=t[0])
    soc = 1 + np.cumsum(i * dt) / 3600 / capacity
    v = np.interp(soc, VOLTAGE_POINTS, p["ocv"]) + i * np.interp(soc, RESISTANCE_POINTS, p["r0"])
    for k in "12":
        r, c = np.interp(soc, RESISTANCE_POINTS, p["r" + k]), np.interp(soc, RESISTANCE_POINTS, p["c" + k])
        v = v + relax(np.exp(-dt / (r * c)), r * i)
    return v


def fit(data, rates, capacity, smooth_r=1e-2, smooth_v=1e-2):
    """Least squares over ``rates``. A rest counts half as much as the discharge before it."""

    def params(x):
        r, tau = np.exp(x[NV:-2]).reshape(3, NR), np.exp(x[-2:])
        return {"ocv": x[:NV], "r0": r[0], "r1": r[1], "r2": r[2], "c1": tau[0] / r[1], "c2": tau[1] / r[2], "tau": tau}

    def residual(x):
        p, out = params(x), []
        for rate in rates:
            t, i, v, steady, n = data[rate]
            error, load = voltage(p, t, i, capacity) - v, np.arange(len(t)) < n
            for use, weight in ((steady & load, 1.0), (steady & ~load, 0.5)):
                out.append(weight * error[use] / np.sqrt(use.sum()))
        return np.r_[np.concatenate(out), smooth_r * np.diff(x[NV:-2].reshape(3, NR), axis=1).ravel(), smooth_v * np.diff(x[:NV], 2)]

    t, i, v, _, n = data[min(rates)]
    soc = 1 + np.cumsum(i * np.diff(t, prepend=0)) / 3600 / capacity
    start = np.r_[np.interp(VOLTAGE_POINTS, soc[:n][::-1], v[:n][::-1]) + 0.03, np.log(np.r_[np.full(NR, 0.018), np.full(NR, 0.010), np.full(NR, 0.015), 15.0, 300.0])]
    lower = np.r_[np.full(NV, 2.3), np.full(3 * NR, np.log(5e-4)), np.log([1.0, 60.0])]
    upper = np.r_[np.full(NV, 4.4), np.full(3 * NR, np.log(0.3)), np.log([60.0, 3000.0])]
    return params(least_squares(residual, start, bounds=(lower, upper), x_scale="jac", max_nfev=60).x)


def document(p, capacity, source, specification):
    """The fitted circuit as an ECM Parameter Set, the format battwin runs."""
    table = lambda x, y: {"x": [round(float(a), 6) for a in x], "y": [float(f"{b:.6g}") for b in y]}
    circuit = {"Open-circuit voltage [V]": table(VOLTAGE_POINTS, p["ocv"]), "R0 [Ohm]": table(RESISTANCE_POINTS, p["r0"])}
    for k in "12":
        circuit |= {f"R{k} [Ohm]": table(RESISTANCE_POINTS, p["r" + k]), f"C{k} [F]": table(RESISTANCE_POINTS, p["c" + k])}
    return {
        "Header": {"ECM-PS version": "0.2", "Model": "ECM", "Title": "BAK N21700CG-50, DLR cell 44, 2-RC circuit",
                   "Description": "Fitted at 25 degC to the 0.2C and 1C discharges of the cell's rate test and the rests after them. "
                                  "100 % state of charge is the full cell, and the capacity is that of the 0.2C discharge.",
                   "References": [source], "BattINFO record": specification},
        "Parameterisation": {"Cell": {"Nominal cell capacity [A.h]": round(capacity, 4), "Lower voltage cut-off [V]": 2.5,
                                      "Upper voltage cut-off [V]": 4.2, "Reference temperature [K]": 298.15, "Number of RC elements": 2},
                             "Circuit": circuit},
    }


def main():
    data = measured()
    t, i, _, _, n = data[0.2]
    capacity = -charge(t[:n], i[:n])
    p = fit(data, FITTED, capacity)
    print(f"capacity {capacity:.3f} Ah, time constants {p['tau'][0]:.1f} and {p['tau'][1]:.0f} s")
    print("R0 mOhm", np.round(1e3 * p["r0"], 1))
    twin = load(RESULTS / "cell.twin.json")
    source = json.loads((RESULTS / "discharges.json").read_text(encoding="utf-8"))["dataset"]
    path = RESULTS / "cg50-44.ecm-ps.json"
    content = document(p, capacity, source, twin.specification.battinfo_record)
    path.write_text(json.dumps(content, indent=1) + "\n", encoding="utf-8")
    assert validate_ecm_ps_file(path) == []
    twin = twin.next_version(models=[ModelBinding(kind="custom", name=content["Header"]["Title"], inline=content)])
    save(twin, RESULTS / "cg50-44.twin.json")


if __name__ == "__main__":
    main()
