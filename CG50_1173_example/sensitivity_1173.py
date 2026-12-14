"""How much the error on the 1C discharge depends on the choices made in fit_1173.py, and two simpler models.

Writes results/sensitivity.json, which holds every number of this kind in the report.
"""
import json

import numpy as np
from scipy.interpolate import Akima1DInterpolator, CubicSpline, PchipInterpolator

from fit_1173 import HERE, cut, fit, joined, prepare, rmse, simulate

WEIGHT = 1e-2  # chosen by cross-validation in fit_1173.py


def main():
    data, full, pulses, longs, capacity, soc_of, nodes, levels = prepare()
    ocv = joined(nodes, levels)

    def error(p, part, soc0=None):
        t, i, v, keep = cut(data, *part)
        return rmse((simulate(p, t, i, soc_of[part[0] - 1] if soc0 is None else soc0, capacity)[0] - v)[keep])

    discharge = lambda p: error(p, full, 1.0)
    fitted = lambda parts, weight=WEIGHT, grid=nodes, curve=ocv: fit(grid, curve, parts, data, soc_of, capacity, weight)
    everything, out = pulses + longs, {}

    reference = fitted(everything)
    out["reference"] = discharge(reference)
    out["smoothing"] = {w: discharge(fitted(everything, w)) for w in (1e-4, 1e-3, 3e-3, 3e-2, 1e-1, 1.0)}
    out["nodes"] = {n: discharge(fitted(everything, grid=np.linspace(nodes[0], 1, n))) for n in (4, 6, 8, 16, 21)}
    kinds = {"linear": lambda x, y: lambda s: np.interp(s, x, y), "spline": CubicSpline, "akima": Akima1DInterpolator, "pchip": PchipInterpolator}
    out["open_circuit_interpolation"] = {name: discharge(fitted(everything, curve=joined(nodes, levels, kind))) for name, kind in kinds.items()}
    out["steps_in_the_fit"] = {"steps only": discharge(fitted(longs)), "every second": discharge(fitted(pulses + longs[1::2])), "the others": discharge(fitted(pulses + longs[::2]))}

    # Short pulses alone: every smoothing, since the one above was chosen with the long steps in the fit.
    out["pulses_only"] = {w: discharge(fitted(pulses, w)) for w in (1e-3, 3e-3, 1e-2, 3e-2, 1e-1)}

    # Leaving a step out together with the rest voltage that ends it.
    strict = np.empty(len(longs))
    for n, part in enumerate(longs):
        half = [s for k, s in enumerate(longs) if k % 2 != n % 2]
        without = np.ones(len(nodes), bool)
        without[len(nodes) - 2 - n] = n == len(longs) - 1  # the last rest is the end of the range and has to stay
        strict[n] = error(fitted(pulses + half, curve=joined(nodes[without], levels[without])), part)
    out["steps_left_out_with_their_rest"] = strict.tolist()

    # Simpler models: no resistance, and one constant resistance fitted to the ten steps.
    flat = lambda r: {"soc": nodes, "ocv": ocv, "r0": np.full(len(nodes), r), "r1": np.full(len(nodes), 1e-9), "r2": np.full(len(nodes), 1e-9),
                      "tau1": np.full(len(nodes), 1.0), "tau2": np.full(len(nodes), 1.0)}
    trials = np.arange(0.0, 0.1, 5e-4)
    best = min(trials, key=lambda r: sum(error(flat(r), part) ** 2 for part in longs))
    out["open_circuit_voltage_only"] = discharge(flat(0.0))
    out["one_resistance"] = {"ohm": float(best), "discharge": discharge(flat(best)), "steps": [error(flat(best), part) for part in longs]}

    t, i, v, keep = cut(data, *full)
    difference = 1e3 * (simulate(reference, t, i, 1.0, capacity)[0] - v)
    depth = t / t[-1]
    out["difference_by_depth"] = {f"{100 * d:.0f} %": float(np.median(difference[(abs(depth - d) < 0.01) & keep])) for d in (0.05, 0.25, 0.5, 0.75, 0.9, 0.97)}
    out["voltage_span_v"] = float(v[keep][0] - v[-1])

    rounded = lambda x: {k: rounded(y) for k, y in x.items()} if isinstance(x, dict) else [round(y, 1) for y in x] if isinstance(x, list) else round(x, 4 if abs(x) < 1 else 1)
    (HERE / "results/sensitivity.json").write_text(json.dumps(rounded(out), indent=1) + "\n", encoding="utf-8")
    for name, value in rounded(out).items():
        print(f"{name}: {value}")


if __name__ == "__main__":
    main()
