"""Test the FMU of cell 1173 against battwin and against the measurement, with FMPy.

    python check_fmu.py results/cg50-1173.fmu [--profile OUT.csv]

``--profile`` writes time, current and voltage of the 1C discharge for the check in Simulink, fmu/check_simulink.m.
"""
import argparse
from pathlib import Path

import numpy as np
from battwin import load as load_twin
from battwin.sim import simulate
from fmpy import read_model_description, simulate_fmu
from fmpy.validation import validate_fmu

from fit_1173 import HERE, cut, load, rmse, segments


def run(fmu, time, values, name="CURRENT_IN_A", step=1.0, soc=100.0, **extra):
    """Simulate with an input held between samples and return the outputs at ``time``.

    The value of a sample holds since the sample before it, as a cycler records it.
    """
    rows = []
    for begin, end, value in zip(time[:-1], time[1:], values[1:]):
        rows += [(begin, value, *extra.values()), (end - 1e-9, value, *extra.values())]
    table = np.array(rows, dtype=[("time", float), *[(n, float) for n in (name, *extra)]])
    out = simulate_fmu(str(fmu), start_time=0.0, stop_time=float(time[-1]), step_size=step, output_interval=step, input=table, start_values={"SET_START_SOC_pc": soc, "POWER_IN_kW": 0.0, "POWER_SWITCH": 0.0} | extra,
                       output=["Voltage_V", "Current_A", "Power_W", "SoC_pc", "WITHIN_LIMITS"], fmi_type="CoSimulation")
    return {n: np.interp(time, out["time"], out[n]) for n in out.dtype.names}


def main(fmu, profile=None):
    assert validate_fmu(str(fmu)) == []
    print(read_model_description(str(fmu)).modelName)
    data, steps = load()
    found, full = segments(data, steps)
    twin = load_twin(HERE / "results/cg50-1173.twin.json")
    failures = []

    def check(name, value, limit, unit="mV"):
        print(f"{'ok  ' if value <= limit else 'FAIL'} {name}: {value:.3g} {unit} (limit {limit:g})")
        if not value <= limit:
            failures.append(name)

    t, i, v, keep = cut(data, *full)
    grid = np.arange(0.0, np.floor(t[-1]) + 1)
    current = np.interp(grid, t, i)
    got = run(fmu, grid, current)
    if profile:
        # A current applies from its time on here, as Simulink reads it.
        np.savetxt(profile, np.c_[grid, np.append(current[1:], current[-1]), got["Voltage_V"]], delimiter=",", fmt="%.12g")
    reference = simulate(twin, {"test_time_second": grid.tolist(), "current_ampere": current.tolist()}, initial_soc=1.0)
    ends = reference.columns["test_time_second"][-1]
    use = (grid > 2) & (grid <= ends - 1)
    check("1C discharge, FMU against battwin", 1e3 * np.abs(got["Voltage_V"] - np.interp(grid, reference.columns["test_time_second"], reference.columns["voltage_volt"]))[use].max(), 2)
    check("1C discharge, FMU against the measurement (RMSE)", rmse((got["Voltage_V"] - np.interp(grid, t, v))[use]), 60)

    begin, end = next(a for k, a, b in found if k == "pulse") - 1, found[-1][2]
    t, i, v = data["t"][begin:end] - data["t"][begin], data["i"][begin:end], data["v"][begin:end]
    grid = np.arange(0.0, np.floor(t[-1]) + 1)
    current = i[np.searchsorted(t, grid).clip(max=len(t) - 1)]
    got = run(fmu, grid, current)
    steady = np.abs(np.diff(current, prepend=current[0])) + np.abs(np.diff(current, append=current[-1])) < 0.1
    check("whole pulse test of 8.7 h in one run, against the measurement (RMSE)", rmse((got["Voltage_V"] - np.interp(grid, t, v))[steady]), 40)

    grid = np.arange(0.0, 1801.0)
    load_current = np.where(((grid - 1) // 120) % 2 == 0, -5.0, 2.0)
    fine = run(fmu, grid, load_current, soc=80)
    for step in (0.1, 10.0, 60.0):
        coarse = run(fmu, grid, load_current, step=step, soc=80)
        at = grid % 60 == 0
        check(f"steps of {step:g} s against 1 s", 1e3 * np.abs(coarse["Voltage_V"] - fine["Voltage_V"])[at].max(), 0.5)
    power = run(fmu, grid, np.append(fine["Power_W"][0], fine["Power_W"][1:]) / 1e3, name="POWER_IN_kW", soc=80, POWER_SWITCH=1.0)
    quiet = np.abs(np.diff(load_current, prepend=load_current[0])) + np.abs(np.diff(load_current, append=load_current[-1])) < 0.1
    check("power as input gives the current back", 1e3 * np.abs(power["Current_A"] - load_current)[quiet][2:].max(), 5, "mA")
    charge = run(fmu, np.arange(0.0, 61.0), np.full(61, 5.0), soc=50)
    check("a positive current raises state of charge and voltage", 0 if charge["SoC_pc"][-1] > 50 and charge["Voltage_V"][-1] > charge["Voltage_V"][0] else 1, 0, "")
    empty = run(fmu, np.arange(0.0, 601.0), np.full(601, -5.0), soc=5)
    check("leaving the limits is reported", empty["WITHIN_LIMITS"][-1], 0, "")
    if failures:
        raise SystemExit(f"{len(failures)} checks failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("fmu", type=Path)
    parser.add_argument("--profile", type=Path)
    arguments = parser.parse_args()
    main(arguments.fmu, arguments.profile)
