# Example: the twin of CG50 cell 1173

Builds the digital twin of a measured cell, tests it on data it has not seen, and packages it. The measurement is the pulse test in `../D2_2_PyBOP_26_3_upgrade/data`.

| Step | Script |
|---|---|
| Data access: read another CG50 cell, its rate test and its parameter set from the Battery Genome, and repeat the test on its twin | `database_cell44.py` |
| Data analysis: find the steps of the pulse test with BDAT | `steps_1173.py` |
| Model: fit a circuit with two RC elements and test it on the 1C discharge | `fit_1173.py` |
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

It takes about five minutes. `SKIP_DATABASE=1` leaves out the step that needs a network connection.

## Result

| Test | Voltage error (RMSE) |
|---|---|
| Discharge steps of 10 % at 0.5C, each left out of the fit, from 100 to 20 % state of charge | 2 to 12 mV |
| The last step, from 10 % to empty | 42 mV |
| Complete 1C discharge, not used in the fit | 59 mV, 1.6 % of the nominal voltage |

The model holds for 25 °C. It does not describe the warming of the cell or ageing.

The open-circuit voltage comes from the voltages after the eleven rests of 30 minutes. `ocv_vs_soc.csv` in the data folder is the cell's 1C discharge and lies about 160 mV lower.

## The FMU

`fmu/export_fmu.py` turns a twin that holds an equivalent-circuit model into an FMU (FMI 2.0, co-simulation). It works for any battwin twin with an ECM Parameter Set over the state of charge, not only for this cell. The FMU needs neither Python nor a licence. The GitHub workflow builds it for Windows and Linux, tests it in Simulink on both, and offers it under "Artifacts" as part of `results`.

| Signal | Unit | Meaning |
|---|---|---|
| `CURRENT_IN_A` | A | Input, positive when the cell is charged |
| `POWER_IN_kW` | kW | Input, positive when the cell is charged, used when `POWER_SWITCH` is 1 |
| `POWER_SWITCH` | | 0 for current, 1 for power |
| `SET_START_SOC_pc` | % | Parameter, state of charge at the start |
| `Voltage_V`, `Current_A`, `Power_W` | V, A, W | Outputs, with the same sign |
| `SoC_pc`, `OCV_V` | %, V | State of charge and open-circuit voltage |
| `R0_Ohm`, `R1_Ohm`, `Tau1_s`, `R2_Ohm`, `Tau2_s` | Ohm, s | Values in use at the present state of charge |
| `WITHIN_LIMITS` | | 1 while voltage and state of charge are within the limits of the model |

The names follow the [DigiBatt cell FMU v2.0](https://doi.org/10.5281/zenodo.17234801) where the meaning is the same. The temperature has no effect, so there is no input for it.

The headers in `fmu/include` are part of the FMI standard (Modelica Association, 2-clause BSD licence).
