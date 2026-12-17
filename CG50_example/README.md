# Example: the twin of a measured CG50 cell

From the data of a cell in the project database to a twin that predicts measurements it has not seen and runs in other software.

| Step | Script |
|---|---|
| Data: read the cell and its rate test from the Battery Genome with battwin, and find the discharges with BDAT | `data.py` |
| Model: fit an equivalent circuit to two of the five discharges and store it in the twin | `model.py` |
| Prediction: run the twin on all discharges, compare, and write the predictions as BattINFO records | `predict.py` |
| How much the result depends on the choices made | `checks.py` |
| The twin as an FMU, and its tests | `fmu/export_fmu.py`, `check_fmu.py`, `fmu/check_simulink.m` |
| Figure | `figure.py` |

The cell is [DLR cell 44](https://w3id.org/battinfo/id/1001/cell/3sxd-h063-4dg7-a49g), a BAK N21700CG-50 with 5.0 Ah and 3.6 V. DLR measured it at 25 °C and published the data under CC-BY-4.0 ([doi:10.5281/zenodo.20323533](https://doi.org/10.5281/zenodo.20323533)).

## Run it

In the container, see the [README of the repository](../README.md), or with Python 3.12 and a C compiler, from this folder:

```
python -m pip install -r requirements.txt
sh run.sh
```

It needs a network connection and no account. Nothing is sent to the database.

## Result

The fit uses the 0.2C and 1C discharges and the rests after them. These two were chosen before any result was known.

| Discharge | Use | Voltage error (RMSE) | Share of 3.6 V | Capacity of the twin |
|---|---|---|---|---|
| 0.2C | fitted | 7 mV | 0.2 % | |
| 0.5C | predicted | 17 mV | 0.5 % | +1.6 % |
| 1C | fitted | 6 mV | 0.2 % | +0.8 % |
| 2C | predicted | 46 mV | 1.3 % | -2.1 % |
| 3C | predicted | 87 mV | 2.4 % | -5.5 % |

The errors are taken over the capacity that the measurement and the twin have in common.

How to read it (`results/checks.json`):

- 0.5C lies between the fitted currents, and 2C and 3C lie beyond them. There the voltage of the twin is too low.
- A straight line between the two fitted discharges, without any model, gives 14 mV at 0.5C, 66 mV at 2C and 140 mV at 3C. The 0.5C result shows that the twin is accurate, and not that it needs a circuit.
- Other smoothing gives 17 to 26 mV at 0.5C and 72 to 150 mV at 3C. Other pairs of fitted discharges keep every error below 130 mV.
- All five discharges start from the full cell. Charging, part cycles, other temperatures and ageing are not tested.

The least-squares fit is a script of its own. PyBOP, which the main workflow uses, fits constants, and here the open-circuit voltage and the resistances are tables over the state of charge. BDAT splits the 3C discharge into several steps, so a discharge is taken as everything between two rests.

## The FMU

`fmu/export_fmu.py` turns a twin that holds an equivalent-circuit model into an FMU (FMI 2.0, co-simulation). It works for battwin twins with voltage limits and one open-circuit voltage curve, whose values depend on the state of charge only. The FMU needs neither Python nor a licence. The GitHub workflow builds it for Windows and Linux (glibc 2.29 or newer), tests it in Simulink on both, and offers it under "Artifacts" as part of `results`.

| Signal | Unit | Meaning |
|---|---|---|
| `CURRENT_IN_A` | A | Input, positive when the cell is charged |
| `POWER_IN_kW` | kW | Input, positive when the cell is charged, used when `POWER_SWITCH` is 1 |
| `POWER_SWITCH` | | 0 for current, 1 for power |
| `SET_START_SOC_pc` | % | Parameter, state of charge at the start. 100 % is 5.094 Ah |
| `Voltage_V`, `Current_A`, `Power_W` | V, A, W | Outputs, with the same sign |
| `SoC_pc`, `OCV_V` | %, V | State of charge and open-circuit voltage |
| `R0_Ohm`, `R1_Ohm`, `Tau1_s`, `R2_Ohm`, `Tau2_s` | Ohm, s | Values in use at the present state of charge |
| `WITHIN_LIMITS` | | 1 while voltage and state of charge are within the limits of the model |

The names follow the published [DigiBatt cell FMU v2.0](https://doi.org/10.5281/zenodo.17234801) where the meaning is the same.

Before you use it:

- Stop the cell when `WITHIN_LIMITS` is 0. The FMU reports limits and does not enforce them, and it does not check the current.
- A power the cell cannot reach gives its largest power and the status `fmi2Warning`.
- An input is held constant during a step. For a load that changes all the time, 0.1 s is a good step. With 1 s the voltage can be off by several millivolts.

The headers in `fmu/include` are part of the FMI standard (Modelica Association, 2-clause BSD licence).
