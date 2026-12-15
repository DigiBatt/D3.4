"""Figure of the example: the five discharges, measured and from the twin, and the voltage errors.

    python figure.py OUT.pdf [CARLITO_FONT_FILE]
"""
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.lines import Line2D

from model import FITTED, RESULTS, measured

INK, MUTED, GRID, BLUE, GREY = "#191919", "#666666", "#e4e4e4", "#257de0", "#b4b4b4"
if len(sys.argv) > 2:  # a Carlito font file, the font of the report
    font_manager.fontManager.addfont(sys.argv[2])
plt.rcParams.update({"font.family": ["Carlito"] if len(sys.argv) > 2 else ["DejaVu Sans"], "font.size": 10, "axes.edgecolor": MUTED,
                     "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED, "axes.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42})

report = json.loads((RESULTS / "result.json").read_text(encoding="utf-8"))
twin = np.load(RESULTS / "predicted.npz")
fig, (a, b) = plt.subplots(1, 2, figsize=(7.4, 3.2), width_ratios=(1.75, 1), layout="constrained")
for rate, (t, i, v, steady, n) in measured().items():
    passed = -np.cumsum(i[:n] * np.diff(t[:n], prepend=0)) / 3600
    times, volts = twin[f"time_{rate:g}"], twin[f"voltage_{rate:g}"]
    capacity = np.where(times <= t[n - 1], np.interp(times, t[:n], passed), passed[-1] - (times - t[n - 1]) * i[n - 1] / 3600)
    use = np.r_[True, steady[1:n]]
    a.plot(passed[use], v[:n][use], color=GREY, lw=3, solid_capstyle="round")
    a.plot(capacity, volts, color=BLUE, lw=1.3, ls=(0, (4, 2)) if rate in FITTED else "-")
    if rate in (0.2, 3.0):
        x, shift = (2.6, 0.07) if rate == 0.2 else (2.0, -0.16)
        a.text(x, np.interp(x, passed, v[:n]) + shift, f"{rate:g}C", color=MUTED, ha="center", fontsize=9)
a.set(xlabel="Discharged capacity / Ah", ylabel="Voltage / V", xlim=(0, 5.3), ylim=(2.45, 4.25))
a.legend(handles=[Line2D([], [], color=GREY, lw=3, label="Measured"), Line2D([], [], color=BLUE, lw=1.3, ls=(0, (4, 2)), label="Twin, used in the fit (0.2C, 1C)"),
                  Line2D([], [], color=BLUE, lw=1.3, label="Twin, predicted (0.5C, 2C, 3C)")], frameon=False, fontsize=8.5, loc="lower left")
errors = [item["voltage_rmse_mv"] for item in report.values()]
bars = b.bar(list(report), errors, width=0.62, color=[GREY if item["use"] == "fitted" else BLUE for item in report.values()])
for bar, error in zip(bars, errors):
    b.text(bar.get_x() + bar.get_width() / 2, error + 3, f"{error:.0f}", ha="center", color=INK, fontsize=9)
b.axhline(180, color=MUTED, lw=0.8, ls=(0, (2, 2)))
b.text(-0.4, 184, "Project target, 5 %", color=MUTED, fontsize=8.5)
b.set(xlabel="Discharge rate", ylabel="Voltage RMSE / mV", ylim=(0, 205))
for ax in (a, b):
    ax.grid(axis="y", color=GRID, lw=0.6); ax.set_axisbelow(True); ax.tick_params(length=2)
fig.savefig(sys.argv[1])
