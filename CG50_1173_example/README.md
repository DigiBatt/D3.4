# Example: the twin of CG50 cell 1173

Builds the digital twin of a measured cell, tests it on data it has not seen, and packages it. The measurement is the pulse test in `../D2_2_PyBOP_26_3_upgrade/data`.

| Step | Script |
|---|---|
| Data access: read another CG50 cell, its rate test and its parameter set from the Battery Genome, and repeat the test on its twin | `database_cell44.py` |
| Data analysis: find the steps of the pulse test with BDAT | `steps_1173.py` |
| Model: fit a circuit with two RC elements and test it on the 1C discharge | `fit_1173.py` |
| Model: how much the result depends on the choices made, and two simpler models | `sensitivity_1173.py` |
| Prediction: write the twin and run it with battwin | `twin_1173.py` |
| Prediction: turn the twin into an FMU and test it | `fmu/export_fmu.py`, `check_fmu.py` |
| Figure | `figure_1173.py` |

## Run it

In a container, from the root of the repository:

```
docker build -f CG50_1173_example/Dockerfile -t digibatt-cg50 .
docker run --name cg50 digibatt-cg50
docker cp cg50:/work/CG50_1173_example/results .
```

Or with Python 3.12 and a C compiler, from this folder:

```
python -m pip install -r requirements.txt
sh run.sh
```

It takes about six minutes. `SKIP_DATABASE=1` leaves out the step that needs a network connection.

The fit uses a script of its own and not PyBOP. It takes the step numbers from the cycler, and the BDAT result is a check beside it.

## Result

| Test | Voltage error (RMSE) |
|---|---|
| Discharge steps of 10 % at 0.5C, every second one left out of the fit in turn, from 100 to 20 % state of charge | 2 to 12 mV |
| The same, also without the rest voltage that ends each step | 6 to 26 mV |
| The last step, from 10 % to empty | 42 mV |
| Complete 1C discharge, not used in the fit | 59 mV, 1.6 % of the nominal voltage |

How to read the 1C result (`results/sensitivity.json`):

- It is no blind test. The fit and the choice of the smoothing do not use the discharge, but its error was known while the form of the model was being developed, its capacity defines 100 % state of charge, and the cycler sized the ten steps from it.
- Other smoothing, numbers of nodes, interpolation of the open-circuit voltage or halves of the steps give 48 to 73 mV.
- A single constant resistance of 42 mOhm gives 50 mV on this discharge, and 7 to 68 mV on the ten steps, where the full model gives 2 to 11 mV. The steps and pulses are the evidence for the RC elements, and the 1C discharge is not.
- The twin is too low throughout, by about 20 mV at the start and 170 mV just before the end.
- Fitted to the short pulses alone, the same model gives 250 to 740 mV, depending on the smoothing.

The model holds for 25 °C and currents up to 1C. It does not describe the warming of the cell or ageing. Above 1C the voltage is too low.

The open-circuit voltage comes from the voltages after the eleven rests of 30 minutes. `ocv_vs_soc.csv` in the data folder is the cell's 1C discharge and lies about 160 mV lower over most of the range.

## The FMU

`fmu/export_fmu.py` turns a twin that holds an equivalent-circuit model into an FMU (FMI 2.0, co-simulation). It works for battwin twins with voltage limits and one open-circuit voltage curve, whose values depend on the state of charge only. The FMU needs neither Python nor a licence. The GitHub workflow builds it for Windows and Linux (glibc 2.29 or newer), tests it in Simulink on both, and offers it under "Artifacts" as part of `results`.

| Signal | Unit | Meaning |
|---|---|---|
| `CURRENT_IN_A` | A | Input, positive when the cell is charged |
| `POWER_IN_kW` | kW | Input, positive when the cell is charged, used when `POWER_SWITCH` is 1 |
| `POWER_SWITCH` | | 0 for current, 1 for power |
| `SET_START_SOC_pc` | % | Parameter, state of charge at the start. 100 % is 4.888 Ah |
| `Voltage_V`, `Current_A`, `Power_W` | V, A, W | Outputs, with the same sign |
| `SoC_pc`, `OCV_V` | %, V | State of charge and open-circuit voltage |
| `R0_Ohm`, `R1_Ohm`, `Tau1_s`, `R2_Ohm`, `Tau2_s` | Ohm, s | Values in use at the present state of charge |
| `WITHIN_LIMITS` | | 1 while voltage and state of charge are within the limits of the model |

The names follow the [DigiBatt cell FMU v2.0](https://doi.org/10.5281/zenodo.17234801) where the meaning is the same. Temperature, state of health and nominal capacity are inputs there and not here. Its documentation does not state the sign of `Power_W`.

Before you use it:

- Stop the cell when `WITHIN_LIMITS` is 0. The FMU reports limits and does not enforce them, and it does not check the current.
- A power the cell cannot reach gives its largest power and the status `fmi2Warning`.
- An input is held constant during a step. For a load that changes all the time, 0.1 s is a good step. With 1 s the voltage can be off by several millivolts.

The headers in `fmu/include` are part of the FMI standard (Modelica Association, 2-clause BSD licence).
