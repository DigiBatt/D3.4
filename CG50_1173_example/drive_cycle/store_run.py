"""Store the drive-cycle run from Simulink as BattINFO records, read them back and repeat the run with battwin.

    python drive_cycle/store_run.py results/drive_cycle.csv results/drive-cycle-records SIMULINK_RELEASE

The cell has no record in a registry yet, so a cell record is written next to the run, in a folder of its own.
Nothing is sent anywhere.
"""
import json
import sys
from pathlib import Path

import battinfo
import numpy as np
from battwin import load, read_bdf, write_records
from battwin.sim import SimulationResult, _parameters_hash, simulate

HERE = Path(__file__).resolve().parent.parent
SPECIFICATION = "https://w3id.org/battinfo/spec/yxk7-669c-bevp-mj3e"
SCHEDULE = "https://www.epa.gov/sites/default/files/2015-10/uddscol.txt"


def main(log, folder, release):
    log, folder = Path(log), Path(folder)
    table = np.genfromtxt(log, delimiter=",", names=True)
    car = json.loads(log.with_suffix(".car.json").read_text(encoding="utf-8"))
    twin = load(HERE / "results/cg50-1173.twin.json")
    document = twin.models[0].inline

    cell = battinfo.save_cell_instance(
        battinfo.Cell(serial_number="DigiBatt-CG50-1173", name="BAK N21700CG-50, DigiBatt cell 1173", cell_spec_id=SPECIFICATION,
                      source={"type": "lab"}),
        source_root=folder / "cell" / ".battinfo" / "records", mode="upsert", build_jsonld=False, build_html=False, resolve_references=False)
    twin = twin.model_copy(update={"identity": twin.identity.model_copy(update={"battinfo_iri": cell["id"]})})

    columns = {"test_time_second": table["test_time_second"].tolist(), "voltage_volt": table["voltage_volt"].tolist(),
               "current_ampere": table["current_ampere"].tolist(), "power_watt": table["power_watt"].tolist(),
               "state_of_charge": (table["state_of_charge_percent"] / 100).tolist()}
    result = SimulationResult(
        columns=columns,
        model=f"{document['Header']['Title']} (FMU, FMI 2.0)",
        model_type="FMU",
        software=f"Simulink {release}",
        profile={"kind": "power", "source": SCHEDULE, "car": car, "laps": int(round(table["test_time_second"][-1] / 1369)),
                 "test_time_second": columns["test_time_second"], "asked_power_watt": table["asked_power_watt"].tolist()},
        initial_soc=0.9,
        ambient_celsius=25.0,
        period_s=1.0,
        parameters="cg50-1173.ecm-ps.json",
        parameters_hash=_parameters_hash(document),
        completed=bool(np.all(table["within_limits"] == 1)),
        twin=twin,
    )
    written = write_records(twin, result, folder=folder / "run", name="CG50 cell 1173 in a small electric car, EPA urban driving schedule",
                            kind="duty_cycle", license="cc-by-4.0",
                            description="One cell of a 96s24p pack in a simple car model in Simulink, driven over the EPA urban "
                                        "driving schedule. The cell is the FMU made from its twin.", based_on=[SCHEDULE])

    # Read back what was written, as someone who gets the folder would, and repeat the run with battwin.
    records = {p.parent.name: json.loads(p.read_text("utf-8")) for p in written.folder.rglob(".battinfo/records/*/*.json")}
    stored = read_bdf(written.files[0])
    same = all(np.allclose(stored[name], columns[name], rtol=0, atol=1e-12) for name in columns)
    repeated = simulate(load(written.files[1]), {"test_time_second": stored["test_time_second"], "current_ampere": stored["current_ampere"]},
                        initial_soc=0.9)
    times = repeated.columns["test_time_second"]
    difference = 1e3 * np.abs(np.interp(stored["test_time_second"], times, repeated.columns["voltage_volt"]) - np.array(stored["voltage_volt"]))
    use = np.array(stored["test_time_second"]) <= times[-1]
    summary = {"test": written.test_iri, "dataset": written.dataset_iri, "cell": cell["id"], "rows": len(stored["voltage_volt"]),
               "valid": {kind: battinfo.validate_record(record, policy="publisher").ok for kind, record in records.items()},
               "read_back_equal": same, "status": records["test"]["test"]["status"],
               "repeated_with_battwin": {"completed": repeated.completed, "largest_voltage_difference_mv": round(float(difference[use][1:].max()), 2),
                                         "rmse_mv": round(float(np.sqrt(np.mean(difference[use][1:] ** 2))), 3)},
               "voltage_range_v": [round(min(stored["voltage_volt"]), 3), round(max(stored["voltage_volt"]), 3)],
               "state_of_charge_percent": [round(100 * columns["state_of_charge"][0], 1), round(100 * columns["state_of_charge"][-1], 1)],
               "current_range_a": [round(min(stored["current_ampere"]), 2), round(max(stored["current_ampere"]), 2)],
               "distance_km": round(float(np.trapezoid(table["speed_metre_per_second"], table["test_time_second"])) / 1000, 1)}
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    assert same and all(summary["valid"].values()) and summary["repeated_with_battwin"]["largest_voltage_difference_mv"] < 2


if __name__ == "__main__":
    main(*sys.argv[1:4])
