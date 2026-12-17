"""How much the result depends on the choices in model.py, and what a comparison without any model gives.

Writes results/checks.json. Voltage errors are RMSE in mV over the capacity both curves have in common.
"""
import json

import numpy as np

from model import FITTED, RESULTS, charge, fit, measured, voltage


def main():
    data = measured()
    t, i, _, _, n = data[0.2]
    capacity = -charge(t[:n], i[:n])

    def errors(p):
        out = {}
        for rate, (t, i, v, steady, n) in data.items():
            model = voltage(p, t[:n], i[:n], capacity)
            ended = np.flatnonzero(model < 2.5)
            use = steady[:n] & (np.arange(n) < (ended[0] if len(ended) else n))
            out[f"{rate:g}C"] = round(1e3 * float(np.sqrt(np.mean((model - v[:n])[use] ** 2))), 1)
        return out

    report = {"smoothing of the resistances": {f"{w:g}": errors(fit(data, FITTED, capacity, smooth_r=w)) for w in (1e-3, 1e-2, 1e-1)},
              "smoothing of the open-circuit voltage": {f"{w:g}": errors(fit(data, FITTED, capacity, smooth_v=w)) for w in (1e-3, 1e-1)},
              "fitted to other discharges": {" and ".join(f"{r:g}C" for r in rates): errors(fit(data, rates, capacity))
                                             for rates in ((0.2, 0.5), (0.5, 1.0), (0.2, 2.0), (1.0, 3.0))}}

    # Without a model: the voltage at equal charge, on a straight line in the current through the two fitted discharges.
    def curve(rate):
        t, i, v, steady, n = data[rate]
        return -np.cumsum(i[:n] * np.diff(t[:n], prepend=0)) / 3600, v[:n], steady[:n]

    (q0, v0, _), (q1, v1, _) = (curve(rate) for rate in FITTED)
    report["no model, a straight line between the fitted discharges"] = line = {}
    for rate in (0.5, 2.0, 3.0):
        q, v, steady = curve(rate)
        use = steady & (q <= q1[-1])
        guess = np.interp(q, q0, v0) + (np.interp(q, q1, v1) - np.interp(q, q0, v0)) * (rate - FITTED[0]) / (FITTED[1] - FITTED[0])
        line[f"{rate:g}C"] = round(1e3 * float(np.sqrt(np.mean((guess - v)[use] ** 2))), 1)
    (RESULTS / "checks.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
