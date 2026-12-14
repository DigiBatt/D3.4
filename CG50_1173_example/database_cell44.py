"""Build the twin of another CG50 cell from the Battery Genome and repeat its rate test.

Everything is read by identifier: the cell, its specification, the measured rate test and a physics-based parameter
set. The test program is the one the cycler ran. Needs a network connection and no account.
"""
import json
import urllib.request

import numpy as np
from battwin import load_dataset, pull, save
from battwin.sim import simulate, steps_from_bmgen

from fit_1173 import HERE

BASE = "https://w3id.org/battinfo/id/1001/"
CELL, PARAMETERS = BASE + "cell/3sxd-h063-4dg7-a49g", BASE + "dataset/srhp-y4te-vc9a-tfpk"
PROGRAM = "https://zenodo.org/records/20323533/files/N21700-BAK-CG50-DLR-ratetest-cell00-bmgen.json?download=1"


def discharges(columns):
    """(current, capacity axis, voltage) of every discharge longer than a minute."""
    t, i, v = (np.array(columns[k]) for k in ("test_time_second", "current_ampere", "voltage_volt"))
    on = i < -0.05
    edges = np.flatnonzero(np.diff(on.astype(int))) + 1
    for a, b in zip(np.r_[0, edges], np.r_[edges, len(on)]):
        if on[a] and t[b - 1] - t[a] > 60:
            yield float(-np.median(i[a:b])), np.r_[0, np.cumsum(-i[a + 1 : b] * np.diff(t[a:b]))] / 3600, v[a:b]


def main():
    twin = pull(CELL, parameters=PARAMETERS)
    print(twin.summary())
    save(twin, HERE / "results/cg50-44.twin.json")
    measured = load_dataset(next(link.uri for link in twin.data if link.role == "measurement"))
    request = urllib.request.Request(PROGRAM, headers={"User-Agent": "digibatt-d34"})
    program = json.load(urllib.request.urlopen(request, timeout=60))
    result = simulate(twin, steps_from_bmgen(program, nominal_capacity_ah=5.0), initial_soc=0.3)
    assert result.completed, result.warnings
    print(f"measured {len(measured['voltage_volt'])} rows, simulated {len(result.columns['voltage_volt'])} rows with {result.model}")
    for (current, q, v), (_, qs, vs) in zip(discharges(measured), discharges(result.columns)):
        grid = np.linspace(0, min(q[-1], qs[-1]), 400)
        error = 1e3 * float(np.sqrt(np.mean((np.interp(grid, qs, vs) - np.interp(grid, q, v)) ** 2)))
        print(f"{current:5.1f} A: measured {q[-1]:.3f} Ah, simulated {qs[-1]:.3f} Ah, voltage RMSE {error:.0f} mV")


if __name__ == "__main__":
    main()
