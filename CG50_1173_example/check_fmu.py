"""Test the FMU of cell 1173: against a separate solution of its equations, against battwin and against the measurement.

    python check_fmu.py results/cg50-1173.fmu [--profiles FOLDER]

``--profiles`` writes the inputs and expected voltages for the checks in Simulink, fmu/check_simulink.m.
"""
import argparse
import shutil
from pathlib import Path

import fmpy
import numpy as np
from battwin import load as load_twin
from battwin.sim import simulate
from fmpy.fmi2 import FMU2Slave
from fmpy.validation import validate_fmu

from fit_1173 import HERE, cut, prepare, rmse

UNITS = {"CURRENT_IN_A": "A", "POWER_IN_kW": "kW", "POWER_SWITCH": None, "SET_START_SOC_pc": "%", "Voltage_V": "V", "Current_A": "A", "Power_W": "W",
         "SoC_pc": "%", "OCV_V": "V", "R0_Ohm": "Ohm", "WITHIN_LIMITS": None, "R1_Ohm": "Ohm", "Tau1_s": "s", "R2_Ohm": "Ohm", "Tau2_s": "s"}
OUTPUTS = ["Voltage_V", "Current_A", "Power_W", "SoC_pc", "OCV_V", "R0_Ohm", "R1_Ohm", "Tau1_s", "R2_Ohm", "Tau2_s", "WITHIN_LIMITS"]


def reference(document, time, current=None, power=None, soc=1.0):
    """Solve the circuit with Runge-Kutta steps of 0.05 s. Shares no code with the FMU. Inputs hold until the next time."""
    cell, circuit = document["Parameterisation"]["Cell"], document["Parameterisation"]["Circuit"]
    at = lambda name, s: np.interp(s, circuit[name]["x"], circuit[name]["y"])
    capacity = 3600 * cell["Nominal cell capacity [A.h]"]
    inner = lambda x: at("Open-circuit voltage [V]", x[0]) + x[1] + x[2]

    def amperes(x, n):
        if power is None:
            return current[n]
        e, r = inner(x), at("R0 [Ohm]", x[0])
        return (-e + np.sqrt(e * e + 4 * r * power[n])) / (2 * r)

    def slope(x, n):
        i = amperes(x, n)
        return np.array([i / capacity, *(i / at(f"C{k} [F]", x[0]) - x[k] / (at(f"R{k} [Ohm]", x[0]) * at(f"C{k} [F]", x[0])) for k in (1, 2))])

    x, rows = np.array([soc, 0.0, 0.0]), []
    for n, t in enumerate(time):
        if n:
            parts = max(1, round((t - time[n - 1]) / 0.05))
            h = (t - time[n - 1]) / parts
            for _ in range(parts):
                a = slope(x, n - 1); b = slope(x + h / 2 * a, n - 1); c = slope(x + h / 2 * b, n - 1); d = slope(x + h * c, n - 1)
                x = x + h / 6 * (a + 2 * b + 2 * c + d)
        i = amperes(x, max(n - 1, 0))
        v = inner(x) + i * at("R0 [Ohm]", x[0])
        inside = cell["Lower voltage cut-off [V]"] - 1e-3 <= v <= cell["Upper voltage cut-off [V]"] + 1e-3 and 0 <= x[0] <= 1
        rows.append([v, i, v * i, 100 * x[0], at("Open-circuit voltage [V]", x[0]), at("R0 [Ohm]", x[0]), at("R1 [Ohm]", x[0]),
                     at("R1 [Ohm]", x[0]) * at("C1 [F]", x[0]), at("R2 [Ohm]", x[0]), at("R2 [Ohm]", x[0]) * at("C2 [F]", x[0]), float(inside)])
    return dict(zip(OUTPUTS, np.array(rows).T))


class Cell:
    """The FMU, driven directly."""

    def __init__(self, fmu, name="cell"):
        self.folder = fmpy.extract(str(fmu))
        model = fmpy.read_model_description(str(fmu))
        self.numbers = {v.name: v.valueReference for v in model.modelVariables}
        self.slave = FMU2Slave(guid=model.guid, unzipDirectory=self.folder, modelIdentifier=model.coSimulation.modelIdentifier, instanceName=name)
        self.slave.instantiate()
        self.time = None

    def start(self, soc=100.0, **inputs):
        if self.time is not None:
            self.slave.reset()
        self.time = 0.0
        self.slave.setupExperiment(startTime=0.0)
        self.slave.enterInitializationMode()
        self.put(SET_START_SOC_pc=soc, **inputs)
        self.slave.exitInitializationMode()
        return self

    def put(self, **values):
        self.slave.setReal([self.numbers[n] for n in values], [float(v) for v in values.values()])

    def get(self, names=OUTPUTS):
        return np.array(self.slave.getReal([self.numbers[n] for n in names]))

    def step(self, h):
        self.slave.doStep(self.time, h)
        self.time += h

    def run(self, time, soc=100.0, name="CURRENT_IN_A", values=None, factor=1.0):
        """The outputs at ``time``; a value is applied from its time on."""
        self.start(soc, POWER_SWITCH=float(name == "POWER_IN_kW"), **{name: values[0] * factor})
        rows = [self.get()]
        for n in range(1, len(time)):
            self.put(**{name: values[n - 1] * factor})
            self.step(time[n] - time[n - 1])
            rows.append(self.get())
        return dict(zip(OUTPUTS, np.array(rows).T))

    def close(self):
        self.slave.freeInstance()
        shutil.rmtree(self.folder, ignore_errors=True)


def refused(action):
    try:
        action()
    except Exception:
        return True
    return False


def main(fmu, profiles=None):
    failures = []

    def check(name, value, limit=None, unit=""):
        fine = bool(value) if limit is None else value <= limit
        print(f"{'ok  ' if fine else 'FAIL'} {name}" + ("" if limit is None else f": {value:.3g} {unit} (limit {limit:g})"))
        if not fine:
            failures.append(name)

    def compare(name, got, expected, use=slice(None)):
        scale = {"Voltage_V": 2e-4, "Current_A": 1e-3, "Power_W": 5e-3, "SoC_pc": 1e-3, "OCV_V": 1e-4, "Tau1_s": 0.02, "Tau2_s": 0.2, "WITHIN_LIMITS": 0.5}
        for signal in OUTPUTS:
            worst = np.abs(got[signal] - expected[signal])[use].max()
            if not worst <= scale.get(signal, 1e-5):
                check(f"{name}, {signal}", worst, scale.get(signal, 1e-5))
                return
        check(f"{name}: all {len(OUTPUTS)} outputs agree", True)

    model = fmpy.read_model_description(str(fmu))
    check("valid FMI 2.0", validate_fmu(str(fmu)) == [])
    check("signals and units are as documented", {v.name: v.unit for v in model.modelVariables} == UNITS)
    twin = load_twin(HERE / "results/cg50-1173.twin.json")
    document = twin.models[0].inline
    cell, other = Cell(fmu), Cell(fmu, "other")

    # Against the separate solution: charge and discharge up to 2C, then the same as a power.
    random = np.random.default_rng(1)
    time = np.arange(0.0, 1801.0)
    load = np.repeat(random.uniform(-10, 10, 61), 30)[: len(time)]
    expected = reference(document, time, current=load, soc=0.6)
    compare("random current up to 10 A", cell.run(time, 60, values=load), expected)
    watts = np.repeat(random.uniform(-30, 30, 61), 30)[: len(time)]
    by_power = reference(document, time, power=watts, soc=0.6)
    got = cell.run(time, 60, "POWER_IN_kW", watts, 1e-3)
    compare("random power up to 30 W", got, by_power)
    check("the power asked for is the power delivered", np.abs(got["Power_W"][1:] - watts[:-1]).max(), 0.05, "W")
    down = np.full(901, -5.0)
    low = np.arange(0.0, 901.0)
    compare("past empty, limits reported", cell.run(low, 20, values=down), reference(document, low, current=down, soc=0.2))
    check("within the limits at first and outside at the end", cell.run(low, 20, values=down)["WITHIN_LIMITS"][[1, -1]].tolist() == [1.0, 0.0])

    full_cell = cell.run(np.arange(0.0, 61.0), 100, values=np.full(61, 0.1))
    check("above 100 % outside the limits, although the voltage is not", full_cell["Voltage_V"][-1] < 4.2 and full_cell["WITHIN_LIMITS"][-1] == 0)

    # Step size, for an input that is constant within the steps.
    fine = cell.run(time, 60, values=load)
    for size in (0.1, 15.0, 30.0):
        grid = np.round(np.arange(0.0, 1800.0 + size / 2, size), 6)
        rough = cell.run(grid, 60, values=load[(grid + 1e-9).astype(int)])
        at = np.round(time[::30] / size).astype(int)
        check(f"steps of {size:g} s against 1 s", 1e3 * np.abs(rough["Voltage_V"][at] - fine["Voltage_V"][::30]).max(), 0.05, "mV")

    # What an importing tool may do.
    cell.run(time[:301], 60, values=load)
    saved, kept = cell.slave.getFMUState(), cell.get()
    cell.put(CURRENT_IN_A=8); cell.step(50); moved = cell.get()
    cell.slave.setFMUState(saved)
    check("restoring a saved state", np.array_equal(cell.get(), kept) and not np.array_equal(moved, kept))
    cell.slave.freeFMUState(saved)
    cell.slave.reset()
    check("a reset gives the state at the beginning", np.array_equal(cell.get(), Cell(fmu).get()))
    compare("after a reset", cell.run(time, 60, values=load), expected)
    other.start(30); cell.put(CURRENT_IN_A=-5); cell.step(60)
    check("two cells do not affect each other", other.get(["SoC_pc"])[0], 30.0)
    cell.start(50, POWER_SWITCH=1, POWER_IN_kW=-5)
    refused(lambda: cell.step(1.0))
    peak = cell.get(["Power_W", "Voltage_V", "Current_A"])
    check("a power out of reach gives the largest one", np.all(np.isfinite(peak)) and -5000 < peak[0] < -100 and peak[2] < 0)
    check("refuses a start above 100 %", refused(lambda: Cell(fmu).start(150)))
    cell.start(50)
    check("refuses a start value during the run", refused(lambda: cell.put(SET_START_SOC_pc=80)))
    check("refuses an input that is no number", refused(lambda: cell.put(CURRENT_IN_A=float("nan"))))
    check("refuses an endless step", refused(lambda: cell.step(float("inf"))))

    # Against battwin and the measurement.
    data, full, pulses, longs, _, _, _, _ = prepare()
    t, i, v, _ = cut(data, *full)
    grid = np.arange(0.0, np.floor(t[-1]) + 1)
    held = np.interp(np.append(grid[1:], grid[-1]), t, i)  # the cycler's value holds since the sample before
    got = cell.run(grid, 100, values=held)
    ours = simulate(twin, {"test_time_second": grid.tolist(), "current_ampere": np.interp(grid, t, i).tolist()}, initial_soc=1.0).columns
    use = (grid > 2) & (grid <= ours["test_time_second"][-1] - 1)
    check("1C discharge, against battwin", 1e3 * np.abs(got["Voltage_V"] - np.interp(grid, ours["test_time_second"], ours["voltage_volt"]))[use].max(), 2, "mV")
    check("1C discharge, against the measurement (RMSE)", rmse((got["Voltage_V"] - np.interp(grid, t, v))[use]), 60, "mV")
    begin, end = pulses[0][0] - 1, longs[-1][1]
    t, i, v = data["t"][begin:end] - data["t"][begin], data["i"][begin:end], data["v"][begin:end]
    grid = np.arange(0.0, np.floor(t[-1]) + 1)
    held = i[np.searchsorted(t, np.append(grid[1:], grid[-1])).clip(max=len(t) - 1)]
    got = cell.run(grid, 100, values=held)
    quiet = np.abs(np.diff(held, prepend=held[0])) + np.abs(np.diff(held, append=held[-1])) < 0.1
    error = got["Voltage_V"] - np.interp(grid, t, v)
    check(f"whole pulse test of {grid[-1] / 3600:.1f} h, against the measurement (RMSE)", rmse(error[quiet]), 10, "mV")
    check("the same, under load only (RMSE)", rmse(error[quiet & (np.abs(held) > 0.1)]), 15, "mV")

    if profiles:
        profiles.mkdir(parents=True, exist_ok=True)
        save = lambda name, *columns: np.savetxt(profiles / name, np.c_[columns], delimiter=",", fmt="%.15g")
        save("current.csv", time, load, expected["Voltage_V"], expected["SoC_pc"])
        save("power.csv", time, watts / 1e3, by_power["Voltage_V"], by_power["SoC_pc"])
        # A load that follows the voltage through a lag of 5 s. The voltage holds during a step of 0.1 s.
        loop_time, resistance, kept = np.round(np.arange(0.0, 600.05, 0.1), 6), 1.2, np.exp(-0.1 / 5)
        cell.start(60)
        amperes, rows = 0.0, [cell.get(["Voltage_V", "SoC_pc"])]
        for _ in loop_time[1:]:
            target = -rows[-1][0] / resistance
            cell.put(CURRENT_IN_A=amperes); cell.step(0.1); rows.append(cell.get(["Voltage_V", "SoC_pc"]))
            amperes = target + (amperes - target) * kept
        save("loop.csv", loop_time, *np.array(rows).T)
    cell.close(); other.close()
    if failures:
        raise SystemExit(f"{len(failures)} checks failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("fmu", type=Path)
    parser.add_argument("--profiles", type=Path)
    arguments = parser.parse_args()
    main(arguments.fmu, arguments.profiles)
