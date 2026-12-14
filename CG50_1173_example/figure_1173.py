"""Figure of the cell 1173 twin: the unseen 1C discharge, and the errors of the discharge steps left out of the fit.

    python figure_1173.py OUT.pdf [CARLITO_FONT_FILE]
"""
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from matplotlib import font_manager

from fit_1173 import main

INK, MUTED, GRID, BLUE = "#191919", "#666666", "#e4e4e4", "#257de0"
if len(sys.argv) > 2:  # a Carlito font file, the font of the report
    font_manager.fontManager.addfont(sys.argv[2])
plt.rcParams.update({"font.family": ["Carlito"] if len(sys.argv) > 2 else ["DejaVu Sans"], "font.size": 10, "axes.edgecolor": MUTED,
                     "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED, "axes.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42})

_, _, report, (t, i, v, model, keep) = main()
charge = np.cumsum(-i * np.diff(t, prepend=t[0])) / 3600
fig, (a, b) = plt.subplots(1, 2, figsize=(7.4, 2.9), width_ratios=(1.25, 1), layout="constrained")
a.plot(charge[keep], v[keep], color=INK, lw=1.6); a.plot(charge[keep], model[keep], color=BLUE, lw=1.6)
a.set(xlabel="Discharged capacity / Ah", ylabel="Voltage / V", xlim=(0, 5.2), ylim=(2.5, 4.3))
a.set_title("1C discharge, not used in the fit", loc="left", fontsize=10, color=INK)
at = lambda q, y: float(np.interp(q, charge[keep], y[keep]))
a.annotate("Measured", (3.4, at(3.4, v)), (3.7, 3.72), color=INK, fontsize=9, arrowprops={"arrowstyle": "-", "color": INK, "lw": 0.6})
a.annotate("Twin", (1.9, at(1.9, model)), (1.2, 3.22), color=INK, fontsize=9, arrowprops={"arrowstyle": "-", "color": BLUE, "lw": 0.6})
a.text(0.3, 2.62, f"RMSE {report['discharge_1C_unseen']:.0f} mV", color=MUTED, fontsize=9)
errors = report["steps_left_out"]; start = np.arange(100, 0, -10)
bars = b.bar(np.arange(10), errors, width=0.62, color=BLUE)
for x, e in enumerate(errors):
    b.text(x, e + 0.8, f"{e:.0f}", ha="center", color=INK, fontsize=9)
b.set_xticks(np.arange(10), [str(s) for s in start]); b.set(xlabel="State of charge at the start of the step / %", ylabel="Voltage RMSE / mV", ylim=(0, 48))
b.set_title("0.5C steps of 10 %, each left out", loc="left", fontsize=10, color=INK)
for ax in (a, b):
    ax.grid(axis="y", color=GRID, lw=0.6); ax.set_axisbelow(True); ax.tick_params(length=2)
fig.savefig(sys.argv[1])
