"""Twin of CG50 cell 1173: fit an equivalent circuit to the pulse test and test it on data it has not seen.

The model has an open-circuit voltage and two RC elements. The resistances depend on the state of charge,
the two time constants do not. The open-circuit voltage joins the voltages after the 30 min rests.

Cross-validation  Every second 10 % discharge step is left out of the fit and predicted, then the other five.
                  This also sets how strongly neighbouring resistances are tied together.
                  The rest voltages after the left-out steps stay in the open-circuit voltage.
Final fit         All ten pulses, all ten steps and the rests after them.
Test              The complete 1C discharge measured before the pulse test. It is not used in the fit or to choose
                  the smoothing. It is no blind test: its error was known while the form of the model was being
                  developed, its capacity defines 100 % state of charge, and the cycler sized the ten steps from it.
                  sensitivity_1173.py shows how much the result depends on the choices made here.

Currents are positive on charge, as in BDF. State of charge is counted from the full charge, with the
capacity of the 1C discharge as 100 %.
"""
import json
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
from scipy.interpolate import PchipInterpolator
from scipy.optimize import least_squares

try:
    from numba import njit
except ImportError:  # works without it, about ten times slower
    njit = lambda **_: (lambda function: function)

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "D2_2_PyBOP_26_3_upgrade" / "data" / "DigiBatt_CG50_1173_HPPC.parquet"
SPECIFICATION = "https://w3id.org/battinfo/spec/yxk7-669c-bevp-mj3e"
SOURCE = "https://github.com/DigiBatt/D3.4, D2_2_PyBOP_26_3_upgrade/data/DigiBatt_CG50_1173_HPPC.parquet"


def load():
    table = pq.read_table(DATA)
    column = lambda name: np.array(table[name].to_pylist())
    time = np.array([x.timestamp() for x in table["Timestamp"].to_pylist()])
    status, step = column("Status"), column("Step")
    edges = np.r_[0, np.flatnonzero((status[1:] != status[:-1]) | (step[1:] != step[:-1])) + 1, len(time)]
    data = {"t": time - time[0], "i": column("Current#A"), "v": column("Voltage#V"), "temp": column("T1#degC")}
    return data, [(a, b, str(status[a]), int(step[a])) for a, b in zip(edges[:-1], edges[1:])]


@njit(cache=False)
def relax(decay, target):
    out, u = np.empty(len(decay)), 0.0
    for n in range(len(decay)):
        u = u * decay[n] + target[n] * (1 - decay[n])
        out[n] = u
    return out


def simulate(p, t, i, soc0, capacity):
    """Voltage of a 2RC circuit with state-of-charge tables; the current of a sample holds since the one before."""
    dt = np.diff(t, prepend=t[0])
    soc = soc0 + np.cumsum(i * dt) / 3600 / capacity
    at = lambda name: np.interp(soc, p["soc"], p[name])
    v = p["ocv"](soc) + i * at("r0")
    for k in "12":
        r, c = at("r" + k), np.interp(soc, p["soc"], p["tau" + k] / p["r" + k])
        v = v + relax(np.exp(-dt / (r * c)), r * i)
    return v, soc


def segments(data, steps):
    """The pulses (with rests), the 10 % steps (with rests) and the 1C discharge, each with its start."""
    kinds = {13: "pulse", 14: "pulse", 23: "pulse", 24: "pulse", 25: "pulse", 26: "pulse", 35: "pulse", 36: "pulse",
             17: "step", 18: "step", 29: "step", 30: "step", 39: "step", 40: "step"}
    found = []
    for a, b, _, number in steps:
        kind = kinds.get(number)
        if kind is None:
            continue
        if found and found[-1][0] == kind and found[-1][2] == a:
            found[-1][2] = b
        else:
            found.append([kind, a, b])
    full = next((a, b) for a, b, status, number in steps if number == 6)
    return found, full


def cut(data, a, b):
    """Samples a..b with the rest sample before; a mask leaves out samples taken while the current changed."""
    s = slice(a - 1, b)
    t, i, v = data["t"][s] - data["t"][a - 1], data["i"][s], data["v"][s]
    keep = np.abs(np.diff(i, prepend=i[0])) < 0.5
    return t, i, v, keep


def rmse(x):
    return 1e3 * float(np.sqrt(np.mean(np.square(x))))


def fit(nodes, ocv, parts, data, soc_of, capacity, weight):
    """Least squares over ``parts``: r0, r1 and r2 as tables over ``nodes`` and two time constants, all in logarithms."""
    size = len(nodes)
    cuts = [(cut(data, a, b), soc_of[a - 1]) for a, b in parts]

    def params(x):
        r = np.exp(x[:-2].reshape(3, size))
        return {"soc": nodes, "ocv": ocv, "r0": r[0], "r1": r[1], "r2": r[2],
                "tau1": np.full(size, np.exp(x[-2])), "tau2": np.full(size, np.exp(x[-1]))}

    def residual(x):
        p, out = params(x), []
        for (t, i, v, keep), soc0 in cuts:
            out.append((simulate(p, t, i, soc0, capacity)[0] - v)[keep] / np.sqrt(keep.sum()))
        return np.r_[np.concatenate(out), weight * np.diff(x[:-2].reshape(3, size), axis=1).ravel()]

    start = np.log(np.r_[np.full(size, 0.018), np.full(size, 0.010), np.full(size, 0.015), 15.0, 300.0])
    lower = np.log(np.r_[np.full(3 * size, 5e-4), 1.0, 60.0])
    upper = np.log(np.r_[np.full(3 * size, 0.2), 60.0, 3000.0])
    return params(least_squares(residual, start, bounds=(lower, upper)).x)


def document(p, capacity, report):
    """The fitted model as an ECM Parameter Set of battwin."""
    dense = np.unique(np.r_[np.linspace(0, 1, 201), np.clip(p["soc"], 0, 1)])
    table = lambda values, x=np.clip(p["soc"], 0, 1): {"x": [round(float(a), 6) for a in x], "y": [float(f"{b:.6g}") for b in values]}
    circuit = {"Open-circuit voltage [V]": table(p["ocv"](dense), dense), "R0 [Ohm]": table(p["r0"])}
    for k in "12":
        circuit |= {f"R{k} [Ohm]": table(p["r" + k]), f"C{k} [F]": table(p["tau" + k] / p["r" + k])}
    return {
        "Header": {"ECM-PS version": "0.2", "Model": "ECM", "Title": "BAK N21700CG-50, DigiBatt cell 1173, 2-RC circuit",
                   "Description": "Fitted at 25 degC to the ten pulses and the ten 10 % discharge steps of the cell's pulse test of "
                                  "6 June 2025. The open-circuit voltage joins the voltages after 30 min of rest "
                                  "at eleven states of charge. 100 % is the capacity of the 1C discharge of the same test.",
                   "References": [SOURCE], "BattINFO record": SPECIFICATION},
        "Parameterisation": {"Cell": {"Nominal cell capacity [A.h]": round(capacity, 4), "Lower voltage cut-off [V]": 2.5,
                                      "Upper voltage cut-off [V]": 4.2, "Reference temperature [K]": 298.15, "Number of RC elements": 2},
                             "Circuit": circuit},
        "Validation": {"Voltage RMSE in mV": {k: np.round(x, 1).tolist() for k, x in report.items()}},
    }


def prepare():
    """The measurement, its parts, the state of charge of every sample and the points of the open-circuit voltage."""
    data, steps = load()
    found, full = segments(data, steps)
    pulses, longs = ([(a, b) for kind, a, b in found if kind == k] for k in ("pulse", "step"))
    capacity = float(np.sum(-data["i"][full[0]:full[1]] * np.diff(data["t"][full[0] - 1:full[1]])) / 3600)
    begin = pulses[0][0] - 1
    dt = np.diff(data["t"], prepend=data["t"][0])
    soc_of = 1 + np.cumsum(np.where(np.arange(len(dt)) > begin, data["i"] * dt, 0)) / 3600 / capacity
    rests = np.array([a - 1 for a, _ in pulses] + [longs[-1][1] - 1])
    return data, full, pulses, longs, capacity, soc_of, soc_of[rests][::-1], data["v"][rests][::-1]


def joined(nodes, levels, kind=PchipInterpolator):
    curve = kind(nodes, levels)
    return lambda s: curve(np.clip(s, nodes[0], nodes[-1]))


def main():
    data, full, pulses, longs, capacity, soc_of, nodes, levels = prepare()
    ocv = joined(nodes, levels)
    print(f"capacity {capacity:.3f} Ah, {len(pulses)} pulses, {len(longs)} steps")
    print("open circuit", " ".join(f"{100 * s:.0f}%:{v:.3f}" for s, v in zip(nodes, levels)))

    def error(p, a, b, soc0):
        t, i, v, keep = cut(data, a, b)
        model = simulate(p, t, i, soc0, capacity)[0]
        return rmse((model - v)[keep]), (t, i, v, model, keep)

    def predicted(weight):
        errors = np.empty(len(longs))
        for half in (0, 1):
            p = fit(nodes, ocv, pulses + longs[1 - half::2], data, soc_of, capacity, weight)
            for n in range(half, len(longs), 2):
                errors[n] = error(p, *longs[n], soc_of[longs[n][0] - 1])[0]
        return errors

    trials = {w: predicted(w) for w in (1e-3, 3e-3, 1e-2, 3e-2, 1e-1)}
    for w, e in trials.items():
        print(f"smoothing {w:g}: steps left out", np.round(e, 1), "root mean square", round(float(np.sqrt(np.mean(e**2))), 1))
    weight = min(trials, key=lambda w: np.mean(trials[w]**2))
    p = fit(nodes, ocv, pulses + longs, data, soc_of, capacity, weight)
    print("chosen", weight, "time constants", p["tau1"][0].round(1), p["tau2"][0].round(0))
    for name in ("r0", "r1", "r2"):
        print(name, "mOhm", np.round(1e3 * p[name], 1))
    report = {"pulses_fitted": [error(p, a, b, soc_of[a - 1])[0] for a, b in pulses],
              "steps_fitted": [error(p, a, b, soc_of[a - 1])[0] for a, b in longs], "steps_left_out": trials[weight].tolist()}
    report["discharge_1C_unseen"], curve_1c = error(p, *full, 1.0)
    t, i, v, model, keep = curve_1c
    report["discharge_1C_unseen_above_10_percent"] = rmse((model - v)[keep & (t < 0.9 * t[-1])])
    for k, x in report.items():
        print(k, np.round(x, 1))
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/cg50-1173.ecm-ps.json").write_text(json.dumps(document(p, capacity, report), indent=1) + "\n", encoding="utf-8")
    return data, p, report, curve_1c


if __name__ == "__main__":
    main()
