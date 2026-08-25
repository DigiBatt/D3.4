#!/usr/bin/env python3
"""DigiBatt D3.4 integration workflow.

The script is an orchestration layer. It keeps the individual tools in their own
roles and records the artefacts passed between them:

    battfeed -> BDF data
    BDAT -> protocol/step summary
    PyBOP -> optional parameter fit and DoE optimisation
    PyBaMM -> forward simulation and virtual experiments
    SALib -> sensitivity calculations used by the DoE logic
    COLD -> linked-data description
    battwin -> validated Battery Twin Envelope

The default run is an integration demonstration. It collects data from the
built-in battfeed simulator and uses a clearly labelled cached ECM parameter
set. A fresh PyBOP fit can be selected in the configuration when a suitable
pulse dataset is available.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import importlib.metadata
import json
import logging
import os
import platform
import shutil
import sys
import traceback
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 only; D3.4 targets Python 3.12.
    import tomli as tomllib  # type: ignore[no-redef]


ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "workflow_config.toml"
LOGGER = logging.getLogger("digibatt.d3_4")


class WorkflowError(RuntimeError):
    """Raised when a stage cannot produce a defensible output artefact."""


@dataclass
class StageResult:
    name: str
    status: str
    started_at: str
    finished_at: str | None = None
    artefacts: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass
class RunPaths:
    root: Path
    data: Path
    parameters: Path
    simulations: Path
    sensitivity: Path
    doe: Path
    hybrid: Path
    semantic: Path
    twin: Path
    logs: Path

    @classmethod
    def create(cls, output_root: Path, run_id: str) -> "RunPaths":
        run_root = output_root / run_id
        paths = cls(
            root=run_root,
            data=run_root / "data",
            parameters=run_root / "parameters",
            simulations=run_root / "simulations",
            sensitivity=run_root / "sensitivity",
            doe=run_root / "doe",
            hybrid=run_root / "hybrid",
            semantic=run_root / "semantic",
            twin=run_root / "twin",
            logs=run_root / "logs",
        )
        for directory in asdict(paths).values():
            Path(directory).mkdir(parents=True, exist_ok=True)
        return paths


@dataclass
class WorkflowContext:
    config: dict[str, Any]
    config_path: Path
    paths: RunPaths
    run_id: str
    stages: list[StageResult] = field(default_factory=list)
    artefacts: dict[str, Path] = field(default_factory=dict)
    values: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# General utilities
# ---------------------------------------------------------------------------


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def timestamp_for_path() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def date_for_bdf_filename() -> str:
    """Return the calendar-date field used by battfeed/BDF filenames."""

    return datetime.now(timezone.utc).strftime("%Y%m%d")


def load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def resolve_project_path(value: str | os.PathLike[str], base: Path = ROOT) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (base / path).resolve()


def json_default(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "item"):
        return value.item()
    if hasattr(value, "tolist"):
        return value.tolist()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serialisable")


def write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=False, default=json_default)
        handle.write("\n")
    return path


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def relative_uri(path: Path, from_directory: Path) -> str:
    return os.path.relpath(path.resolve(), start=from_directory.resolve()).replace(os.sep, "/")


def package_version(distribution: str, module: str | None = None) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        if module:
            try:
                imported = importlib.import_module(module)
                version = getattr(imported, "__version__", None)
                if version is None and hasattr(imported, "get_version"):
                    version = imported.get_version()
                return str(version) if version is not None else "installed-version-unknown"
            except Exception:
                return None
        return None


def setup_logging(log_file: Path, verbose: bool) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(message)s",
        handlers=handlers,
        force=True,
    )


def begin_stage(name: str) -> StageResult:
    LOGGER.info("Starting stage: %s", name)
    return StageResult(name=name, status="running", started_at=utc_now())


def finish_stage(stage: StageResult, artefacts: Iterable[Path] = (), **details: Any) -> StageResult:
    stage.status = "completed"
    stage.finished_at = utc_now()
    stage.artefacts = [str(path) for path in artefacts]
    stage.details.update(details)
    LOGGER.info("Completed stage: %s", stage.name)
    return stage


def fail_stage(stage: StageResult, error: BaseException) -> StageResult:
    stage.status = "failed"
    stage.finished_at = utc_now()
    stage.error = f"{type(error).__name__}: {error}"
    stage.details["traceback"] = traceback.format_exc()
    LOGGER.error("Stage failed: %s: %s", stage.name, error)
    return stage


def run_stage(
    context: WorkflowContext,
    name: str,
    function: Callable[[], tuple[Sequence[Path], Mapping[str, Any]]],
) -> None:
    stage = begin_stage(name)
    context.stages.append(stage)
    try:
        artefacts, details = function()
        finish_stage(stage, artefacts, **dict(details))
    except Exception as error:
        fail_stage(stage, error)
        raise


# ---------------------------------------------------------------------------
# Preflight
# ---------------------------------------------------------------------------


def preflight_report(config: Mapping[str, Any]) -> dict[str, Any]:
    expected = {
        "pybop": {"distribution": "pybop", "required": True, "expected": "26.3"},
        "pybamm": {"distribution": "pybamm", "required": True, "expected": None},
        "battfeed": {"distribution": "battfeed", "required": True, "expected": "0.5.0"},
        "battwin": {"distribution": "battwin", "required": True, "expected": "0.4.0"},
        "cold": {"distribution": "cold", "required": bool(config["semantic"]["enabled"]), "expected": "0.1.0"},
        "bdat": {"distribution": "bdat", "required": bool(config["bdat"]["enabled"]), "expected": "0.28.0"},
        "SALib": {"distribution": "SALib", "required": bool(config["sensitivity"]["enabled"] or config["doe"]["enabled"]), "expected": None},
        "pandas": {"distribution": "pandas", "required": True, "expected": None},
        "numpy": {"distribution": "numpy", "required": True, "expected": None},
        "jsonschema": {"distribution": "jsonschema", "required": True, "expected": None},
    }

    packages: dict[str, Any] = {}
    problems: list[str] = []
    for module, specification in expected.items():
        version = package_version(specification["distribution"], module)
        packages[module] = {
            "installed": version is not None,
            "version": version,
            "required": specification["required"],
            "expected": specification["expected"],
        }
        if specification["required"] and version is None:
            problems.append(f"Required package is not installed: {module}")
        if version is not None and specification["expected"] and version != specification["expected"]:
            problems.append(
                f"{module} version {version} is installed; expected {specification['expected']}"
            )

    python_ok = sys.version_info[:2] == (3, 12)
    if not python_ok:
        problems.append(
            f"Python {platform.python_version()} is active; this workflow targets Python 3.12"
        )

    return {
        "checked_at": utc_now(),
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "target": "3.12",
            "matches_target": python_ok,
        },
        "platform": platform.platform(),
        "packages": packages,
        "problems": problems,
        "ok": not problems,
    }


def enforce_preflight(report: Mapping[str, Any], strict: bool) -> None:
    problems = list(report.get("problems", []))
    if not problems:
        LOGGER.info("Preflight checks passed")
        return
    for problem in problems:
        LOGGER.warning("Preflight: %s", problem)
    if strict:
        raise WorkflowError("Preflight failed in strict mode. See preflight.json for details.")


# ---------------------------------------------------------------------------
# battfeed profile-service communication
# ---------------------------------------------------------------------------


def battfeed_profiles_stage(
    context: WorkflowContext,
) -> tuple[Sequence[Path], Mapping[str, Any]]:
    """Check the battfeed HTTP service and retrieve historical profiles."""

    if __package__:
        from .hybrid_testing import BattfeedHttpClient
    else:
        from hybrid_testing import BattfeedHttpClient

    cfg = context.config["hybrid_testing"]
    requirement = str(cfg["requirement"])
    client = BattfeedHttpClient(
        str(cfg["service_url"]),
        timeout_second=float(cfg["timeout_second"]),
    )
    health = client.health()
    profiles = client.list_profiles(requirement)
    payload = {
        "service": {
            "url": str(cfg["service_url"]),
            "health": health,
        },
        "requirement": requirement,
        "profiles": [profile.to_payload() for profile in profiles],
        "count": len(profiles),
    }
    result_path = write_json(
        context.paths.hybrid / "battfeed_historical_profiles.json",
        payload,
    )
    context.artefacts["battfeed_historical_profiles"] = result_path
    context.values["battfeed_historical_profiles"] = profiles
    return [result_path], {
        "service_url": str(cfg["service_url"]),
        "service_status": health["status"],
        "requirement": requirement,
        "profile_count": len(profiles),
    }


# ---------------------------------------------------------------------------
# Stage 1: battfeed acquisition
# ---------------------------------------------------------------------------


def acquire_battfeed_simulator(context: WorkflowContext) -> tuple[Sequence[Path], Mapping[str, Any]]:
    from battfeed import BdfCsvSink, Harvester, create_source

    cfg = context.config["acquisition"]
    institution = str(context.config["identity"]["institution_code"])
    cell_name = str(context.config["identity"]["cell_name"])
    filename = f"{institution}__{cell_name}__{date_for_bdf_filename()}_001.bdf.csv"
    bdf_path = context.paths.data / filename

    source_name = "simulator"
    harvester = Harvester()
    source = create_source(source_name)
    harvester.register(source)

    metadata = {
        "project": "DigiBatt",
        "deliverable": "D3.4",
        "run_id": context.run_id,
        "operator": context.config["identity"]["operator"],
        "purpose": "digital twin integration demonstration",
    }
    sink = BdfCsvSink(bdf_path, metadata=metadata)
    try:
        harvester.collect(
            source_name,
            duration_s=float(cfg["duration_s"]),
            interval_s=float(cfg["interval_s"]),
            sink=sink,
        )
    finally:
        sink.close()
        close_source = getattr(source, "close", None)
        if callable(close_source):
            close_source()

    if not bdf_path.exists():
        raise WorkflowError(f"battfeed did not create the expected BDF file: {bdf_path}")

    # battfeed writes a sidecar next to the BDF file. Its exact suffix is left to
    # battfeed, so find it rather than reconstructing the name here.
    sidecars = sorted(context.paths.data.glob(f"{bdf_path.name}*.meta.json"))
    if not sidecars:
        sidecars = sorted(context.paths.data.glob("*.meta.json"))

    context.artefacts["bdf"] = bdf_path
    if sidecars:
        context.artefacts["bdf_metadata"] = sidecars[-1]

    return [bdf_path, *sidecars], {
        "source": source_name,
        "duration_s": float(cfg["duration_s"]),
        "interval_s": float(cfg["interval_s"]),
        "rows": count_csv_rows(bdf_path),
    }


def count_csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return max(sum(1 for _ in handle) - 1, 0)


# ---------------------------------------------------------------------------
# Stage 2: BDAT structuring
# ---------------------------------------------------------------------------


def analyse_with_bdat(context: WorkflowContext) -> tuple[Sequence[Path], Mapping[str, Any]]:
    if __package__:
        from .hybrid_testing.bdf_processing import analyse_bdf_steps
    else:
        from hybrid_testing.bdf_processing import analyse_bdf_steps

    bdf_path = context.artefacts["bdf"]
    summary = analyse_bdf_steps(
        bdf_path,
        context.config["identity"],
        cycling_name=f"D3.4 battfeed simulator run {context.run_id}",
        source_bdf=relative_uri(bdf_path, context.paths.root),
    )
    output = write_json(context.paths.data / "bdat_step_summary.json", summary)
    context.artefacts["bdat_summary"] = output
    return [output], {
        "step_count": summary["step_count"],
        "row_count": summary["row_count"],
    }


# ---------------------------------------------------------------------------
# Stage 3: cached or fresh ECM parameterisation
# ---------------------------------------------------------------------------


def load_timeseries_for_fit(path: Path, column_map: Mapping[str, str]) -> tuple[Any, Any, Any]:
    import numpy as np
    import pandas as pd

    if path.suffix.lower() in {".parquet", ".pq"}:
        frame = pd.read_parquet(path)
    elif path.suffix.lower() in {".xlsx", ".xls"}:
        frame = pd.read_excel(path)
    else:
        frame = pd.read_csv(path)

    required = {"time", "current", "voltage"}
    if set(column_map) != required:
        raise WorkflowError("fresh_fit.column_map must define time, current and voltage")
    missing = [column_map[key] for key in required if column_map[key] not in frame.columns]
    if missing:
        raise WorkflowError(f"Fresh-fit data is missing configured columns: {missing}")

    time_values = frame[column_map["time"]]
    if not pd.api.types.is_numeric_dtype(time_values):
        timestamps = pd.to_datetime(time_values, format="mixed")
        time_values = (timestamps - timestamps.iloc[0]).dt.total_seconds()

    clean = pd.DataFrame(
        {
            "time": np.asarray(time_values, dtype=float),
            "current": np.asarray(frame[column_map["current"]], dtype=float),
            "voltage": np.asarray(frame[column_map["voltage"]], dtype=float),
        }
    ).dropna()
    clean["time"] = clean["time"] - clean["time"].iloc[0]
    clean = clean.drop_duplicates("time", keep="first").sort_values("time")
    if len(clean) < 5:
        raise WorkflowError("Fresh-fit data must contain at least five distinct samples")
    return clean["time"].to_numpy(), clean["current"].to_numpy(), clean["voltage"].to_numpy()


def fit_ecm_with_pybop(context: WorkflowContext) -> dict[str, Any]:
    import numpy as np
    import pybamm
    import pybop
    from pybamm import Parameter

    fit_cfg = context.config["parameterisation"]["fresh_fit"]
    data_path = resolve_project_path(fit_cfg["data_path"])
    if not data_path.exists():
        raise WorkflowError(f"Fresh-fit input does not exist: {data_path}")

    time_values, current_values, voltage_values = load_timeseries_for_fit(
        data_path, fit_cfg["column_map"]
    )
    if bool(fit_cfg.get("invert_current", False)):
        current_values = -current_values

    dataset = pybop.Dataset(
        {
            "Time [s]": time_values,
            "Current [A]": current_values,
            "Current function [A]": current_values,
            "Voltage [V]": voltage_values,
        }
    )

    parameter_values = pybamm.ParameterValues("ECM_Example")
    r_guess = float(fit_cfg["initial_r_ohm"])
    tau1_guess = float(fit_cfg["initial_tau1_second"])
    tau2_guess = float(fit_cfg["initial_tau2_second"])
    parameter_values.update(
        {
            "Cell capacity [A.h]": float(context.config["identity"]["nominal_capacity_ah"]),
            "Nominal cell capacity [A.h]": float(context.config["identity"]["nominal_capacity_ah"]),
            "Element-1 initial overpotential [V]": 0.0,
            "Element-2 initial overpotential [V]": 0.0,
            "Upper voltage cut-off [V]": float(context.config["identity"]["maximum_voltage_volt"]),
            "Lower voltage cut-off [V]": float(context.config["identity"]["minimum_voltage_volt"]),
            "R0 [Ohm]": pybop.Parameter(
                pybop.Gaussian(r_guess, r_guess / 10, truncated_at=[1e-6, 0.1]),
                initial_value=r_guess,
            ),
            "R1 [Ohm]": pybop.Parameter(
                pybop.Gaussian(r_guess, r_guess / 10, truncated_at=[1e-6, 0.1]),
                initial_value=r_guess,
            ),
            "R2 [Ohm]": pybop.Parameter(
                pybop.Gaussian(r_guess, r_guess / 10, truncated_at=[1e-6, 0.1]),
                initial_value=r_guess,
            ),
            "Tau1": pybop.Parameter(
                pybop.Gaussian(tau1_guess, max(tau1_guess / 2, 1e-6), truncated_at=[1e-6, 100]),
                initial_value=tau1_guess,
            ),
            "Tau2": pybop.Parameter(
                pybop.Gaussian(tau2_guess, max(tau2_guess / 5, 1e-6), truncated_at=[1.0, 1000]),
                initial_value=tau2_guess,
            ),
            "C1 [F]": Parameter("Tau1") / (Parameter("R1 [Ohm]") + np.finfo(float).eps),
            "C2 [F]": Parameter("Tau2") / (Parameter("R2 [Ohm]") + np.finfo(float).eps),
        },
        check_already_exists=False,
    )
    parameter_values.set_initial_state(f"{float(voltage_values[0])} V")

    model = pybamm.equivalent_circuit.Thevenin(options={"number of rc elements": 2})
    simulator = pybop.pybamm.Simulator(
        model,
        parameter_values=parameter_values,
        protocol=dataset,
        solver=pybamm.CasadiSolver(mode="safe", dt_max=5),
        output_variables=["Voltage [V]"],
    )
    cost = pybop.SumSquaredError(dataset, target="Voltage [V]")
    problem = pybop.Problem(simulator, cost)
    initial_inputs = problem.parameters.get_initial_values()
    initial_cost = float(problem.evaluate(initial_inputs).values[0])

    # PyBOP 26.3 forwards these options to SciPy. The supplied notebook uses
    # maxiter/polish/disp; setting NumPy's seed here keeps the initial random
    # draws reproducible without depending on an optimiser-specific seed key.
    np.random.seed(int(fit_cfg["random_seed"]))
    options = pybop.SciPyDifferentialEvolutionOptions(
        maxiter=int(fit_cfg["max_iterations"]),
        polish=True,
        disp=False,
    )
    result = pybop.SciPyDifferentialEvolution(problem, options=options).run()
    best = result.best_inputs
    final_cost = float(problem(best))

    return {
        "schema_version": "0.1",
        "model": "PyBaMM Thevenin 2RC",
        "source": "pybop_fresh_fit",
        "source_data": str(data_path),
        "tool_versions": {
            "pybop": package_version("pybop", "pybop"),
            "pybamm": package_version("pybamm", "pybamm"),
        },
        "parameters": {
            "R0 [Ohm]": float(best["R0 [Ohm]"]),
            "R1 [Ohm]": float(best["R1 [Ohm]"]),
            "R2 [Ohm]": float(best["R2 [Ohm]"]),
            "Tau1 [s]": float(best["Tau1"]),
            "Tau2 [s]": float(best["Tau2"]),
        },
        "fit_diagnostics": {
            "initial_cost": initial_cost,
            "final_cost": final_cost,
            "sample_count": int(len(time_values)),
            "note": "Fit quality is recorded but is not used as evidence of model validation in D3.4.",
        },
    }


def parameterisation_stage(context: WorkflowContext) -> tuple[Sequence[Path], Mapping[str, Any]]:
    cfg = context.config["parameterisation"]
    mode = str(cfg["mode"]).lower()
    if mode == "cached":
        source = resolve_project_path(cfg["cached_file"])
        if not source.exists():
            raise WorkflowError(f"Cached parameter file does not exist: {source}")
        payload = read_json(source)
        payload["loaded_at"] = utc_now()
        payload["source_file"] = str(source)
    elif mode == "fresh":
        payload = fit_ecm_with_pybop(context)
    else:
        raise WorkflowError("parameterisation.mode must be 'cached' or 'fresh'")

    required = {"R0 [Ohm]", "R1 [Ohm]", "R2 [Ohm]", "Tau1 [s]", "Tau2 [s]"}
    provided = set(payload.get("parameters", {}))
    if missing := sorted(required - provided):
        raise WorkflowError(f"Parameter set is missing values: {missing}")

    output = write_json(context.paths.parameters / "ecm_parameters.json", payload)
    context.artefacts["parameters"] = output
    context.values["parameters"] = payload["parameters"]
    return [output], {"mode": mode, "model": payload.get("model")}


# ---------------------------------------------------------------------------
# Stage 4: PyBaMM forward model
# ---------------------------------------------------------------------------


def load_bdf_profile(path: Path) -> tuple[Any, Any, Any]:
    """Load the three BDF signals needed by the virtual-model stages.

    battfeed writes current using the BDF convention (positive is charge),
    whereas PyBaMM uses positive current for discharge. The sign change is made
    once here and is recorded again in the output metadata.
    """

    import numpy as np
    import pandas as pd

    frame = pd.read_csv(path)
    required = ("test_time_second", "current_ampere", "voltage_volt")
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise WorkflowError(f"BDF profile is missing columns: {missing}")
    profile = frame.loc[:, list(required)].dropna().drop_duplicates("test_time_second")
    profile = profile.sort_values("test_time_second")
    time_values = profile["test_time_second"].to_numpy(dtype=float)
    time_values -= time_values[0]

    # BDF: positive current charges. PyBaMM: positive current discharges.
    current_values = -profile["current_ampere"].to_numpy(dtype=float)
    voltage_values = profile["voltage_volt"].to_numpy(dtype=float)
    if len(time_values) < 2 or time_values[-1] <= 0:
        raise WorkflowError("The BDF profile is too short for a forward simulation")
    return (
        np.asarray(time_values),
        np.asarray(current_values),
        np.asarray(voltage_values),
    )


def extract_solution_variable(solution: Any, names: Sequence[str], required: bool = True) -> Any | None:
    for name in names:
        try:
            return solution[name].entries
        except (KeyError, ValueError):
            continue
    if required:
        raise WorkflowError(f"None of the expected PyBaMM variables were found: {list(names)}")
    return None


def make_ecm_parameter_values(
    config: Mapping[str, Any],
    parameters: Mapping[str, float],
    observed_voltage: Any | None = None,
) -> Any:
    import numpy as np
    import pybamm

    identity = config["identity"]
    simulation_config = config["simulation"]
    initial_soc = float(simulation_config["initial_soc"])
    if not 0.0 < initial_soc <= 1.0:
        raise WorkflowError("simulation.initial_soc must be greater than 0 and no greater than 1")

    initialisation_mode = str(
        simulation_config.get("initialisation_mode", "configured_soc")
    ).strip().lower()
    supported_initialisation_modes = {"configured_soc", "observed_voltage"}
    if initialisation_mode not in supported_initialisation_modes:
        raise WorkflowError(
            "simulation.initialisation_mode must be 'configured_soc' or 'observed_voltage'"
        )

    r0 = float(parameters["R0 [Ohm]"])
    r1 = float(parameters["R1 [Ohm]"])
    r2 = float(parameters["R2 [Ohm]"])
    tau1 = float(parameters["Tau1 [s]"])
    tau2 = float(parameters["Tau2 [s]"])
    if min(r0, r1, r2, tau1, tau2) <= 0:
        raise WorkflowError("All ECM resistances and time constants must be positive")

    values = pybamm.ParameterValues("ECM_Example")
    lower_cutoff = float(identity["minimum_voltage_volt"])
    upper_cutoff = float(identity["maximum_voltage_volt"])
    if observed_voltage is not None:
        observed = np.asarray(observed_voltage, dtype=float)
        lower_cutoff = min(lower_cutoff, float(np.min(observed)) - 0.1)
        upper_cutoff = max(upper_cutoff, float(np.max(observed)) + 0.1)

    values.update(
        {
            "Cell capacity [A.h]": float(identity["nominal_capacity_ah"]),
            "Nominal cell capacity [A.h]": float(identity["nominal_capacity_ah"]),
            "Initial SoC": initial_soc,
            "Upper voltage cut-off [V]": upper_cutoff,
            "Lower voltage cut-off [V]": lower_cutoff,
            "Element-1 initial overpotential [V]": 0.0,
            "Element-2 initial overpotential [V]": 0.0,
            "R0 [Ohm]": r0,
            "R1 [Ohm]": r1,
            "C1 [F]": tau1 / (r1 + np.finfo(float).eps),
            "R2 [Ohm]": r2,
            "C2 [F]": tau2 / (r2 + np.finfo(float).eps),
        },
        check_already_exists=False,
    )
    # The battfeed simulator and PyBaMM's generic ECM_Example parameter set do
    # not represent the same cell chemistry. Inferring SoC from the first
    # measured voltage can therefore place the model at, or below, its minimum
    # SoC event before integration begins. The default integration workflow
    # uses the explicitly configured SoC. Voltage-based initialisation remains
    # available for datasets whose OCV relationship is known to match the
    # selected model parameterisation.
    if observed_voltage is not None and initialisation_mode == "observed_voltage":
        first_voltage = float(np.asarray(observed_voltage, dtype=float)[0])
        values.set_initial_state(f"{first_voltage} V")
        LOGGER.info("Initialised ECM state from observed voltage %.6g V", first_voltage)
    elif observed_voltage is not None:
        LOGGER.info(
            "Initialised ECM with configured SoC %.6g; observed voltage is retained "
            "for output comparison and cut-off bounds only",
            initial_soc,
        )
    return values


def solve_ecm_profile(
    config: Mapping[str, Any],
    parameters: Mapping[str, float],
    time_values: Any,
    current_values: Any,
    observed_voltage: Any | None = None,
) -> dict[str, Any]:
    import numpy as np
    import pybamm

    drive_cycle = np.column_stack([time_values, current_values])
    experiment = pybamm.Experiment([pybamm.step.current(drive_cycle)])
    model = pybamm.equivalent_circuit.Thevenin(options={"number of rc elements": 2})
    values = make_ecm_parameter_values(config, parameters, observed_voltage)
    simulation = pybamm.Simulation(model, parameter_values=values, experiment=experiment)
    solution = simulation.solve()

    output_time = np.asarray(solution.t, dtype=float)
    voltage = np.asarray(
        extract_solution_variable(
            solution,
            ["Battery voltage [V]", "Terminal voltage [V]", "Voltage [V]"],
        ),
        dtype=float,
    ).squeeze()
    current = extract_solution_variable(
        solution,
        ["Current [A]", "Current function [A]"],
        required=False,
    )
    if current is None:
        current = np.interp(output_time, time_values, current_values)
    current = np.asarray(current, dtype=float).squeeze()

    soc = extract_solution_variable(
        solution,
        ["SoC", "State of Charge", "State of Charge [1]"],
        required=False,
    )
    if soc is not None:
        soc = np.asarray(soc, dtype=float).squeeze()

    return {
        "time_second": output_time,
        "model_current_ampere": current,
        "voltage_volt": voltage,
        "state_of_charge": soc,
    }


def forward_simulation_stage(context: WorkflowContext) -> tuple[Sequence[Path], Mapping[str, Any]]:
    import pandas as pd

    time_values, current_values, observed_voltage = load_bdf_profile(
        context.artefacts["bdf"]
    )
    result = solve_ecm_profile(
        context.config,
        context.values["parameters"],
        time_values,
        current_values,
        observed_voltage,
    )

    frame_data = {
        "time_second": result["time_second"],
        "model_current_ampere": result["model_current_ampere"],
        "voltage_volt": result["voltage_volt"],
    }
    if result["state_of_charge"] is not None:
        frame_data["state_of_charge"] = result["state_of_charge"]
    frame = pd.DataFrame(frame_data)
    output_csv = context.paths.simulations / "pybamm_forward_simulation.csv"
    frame.to_csv(output_csv, index=False)

    final_soc = None
    if "state_of_charge" in frame:
        final_soc = float(frame["state_of_charge"].iloc[-1])
        context.values["final_soc"] = final_soc

    summary = {
        "tool": f"pybamm/{package_version('pybamm', 'pybamm')}",
        "model": "Thevenin 2RC",
        "source_profile": relative_uri(context.artefacts["bdf"], context.paths.root),
        "parameter_file": relative_uri(context.artefacts["parameters"], context.paths.root),
        "sample_count": int(len(frame)),
        "minimum_voltage_volt": float(frame["voltage_volt"].min()),
        "maximum_voltage_volt": float(frame["voltage_volt"].max()),
        "initialisation_mode": str(
            context.config["simulation"].get("initialisation_mode", "configured_soc")
        ),
        "configured_initial_state_of_charge": float(
            context.config["simulation"]["initial_soc"]
        ),
        "final_state_of_charge": final_soc,
        "current_sign_convention": "model_current_ampere is positive for discharge",
    }
    output_json = write_json(context.paths.simulations / "pybamm_forward_summary.json", summary)
    context.artefacts["simulation"] = output_csv
    context.artefacts["simulation_summary"] = output_json
    return [output_csv, output_json], summary


# ---------------------------------------------------------------------------
# Stage 5: sensitivity analysis
# ---------------------------------------------------------------------------


def sensitivity_stage(context: WorkflowContext) -> tuple[Sequence[Path], Mapping[str, Any]]:
    import numpy as np
    from SALib.analyze import sobol
    from SALib.sample import sobol as sobol_sample

    cfg = context.config["sensitivity"]
    names = list(cfg["parameters"])
    baseline = context.values["parameters"]
    unknown = [name for name in names if name not in baseline]
    if unknown:
        raise WorkflowError(f"Sensitivity configuration references unknown parameters: {unknown}")

    multiplier_bounds = [float(value) for value in cfg["multiplier_bounds"]]
    problem = {
        "num_vars": len(names),
        "names": names,
        "bounds": [multiplier_bounds for _ in names],
    }
    samples = sobol_sample.sample(
        problem,
        int(cfg["base_sample_size"]),
        calc_second_order=False,
        seed=int(cfg["random_seed"]),
    )
    time_values, current_values, observed_voltage = load_bdf_profile(
        context.artefacts["bdf"]
    )

    outcomes: list[float] = []
    for multipliers in samples:
        candidate = dict(baseline)
        for name, multiplier in zip(names, multipliers, strict=True):
            candidate[name] = float(baseline[name]) * float(multiplier)
        try:
            simulation = solve_ecm_profile(
                context.config, candidate, time_values, current_values, observed_voltage
            )
            voltage = np.asarray(simulation["voltage_volt"], dtype=float)
            metric = str(cfg["metric"])
            if metric == "voltage_variance":
                outcomes.append(float(np.var(voltage)))
            elif metric == "mean_voltage":
                outcomes.append(float(np.mean(voltage)))
            elif metric == "minimum_voltage":
                outcomes.append(float(np.min(voltage)))
            else:
                raise WorkflowError(f"Unsupported sensitivity metric: {metric}")
        except Exception as error:
            LOGGER.warning("Sensitivity sample failed: %s", error)
            outcomes.append(float("nan"))

    output_array = np.asarray(outcomes, dtype=float)
    if np.any(~np.isfinite(output_array)):
        finite = output_array[np.isfinite(output_array)]
        if finite.size == 0:
            raise WorkflowError("All sensitivity simulations failed")
        # SALib cannot analyse NaNs. A failed simulation is assigned the worst
        # finite response observed in this bounded integration run.
        output_array[~np.isfinite(output_array)] = float(np.min(finite))

    indices = sobol.analyze(
        problem,
        output_array,
        calc_second_order=False,
        print_to_console=False,
    )
    records = []
    for index, name in enumerate(names):
        records.append(
            {
                "parameter": name,
                "S1": float(indices["S1"][index]),
                "S1_conf": float(indices["S1_conf"][index]),
                "ST": float(indices["ST"][index]),
                "ST_conf": float(indices["ST_conf"][index]),
            }
        )

    payload = {
        "method": "Sobol global sensitivity analysis",
        "metric": cfg["metric"],
        "base_sample_size": int(cfg["base_sample_size"]),
        "evaluation_count": int(len(samples)),
        "parameter_multipliers": multiplier_bounds,
        "indices": records,
        "note": "This small default run checks integration. Increase the sample size before scientific interpretation.",
    }
    output = write_json(context.paths.sensitivity / "sobol_sensitivity.json", payload)
    context.artefacts["sensitivity"] = output
    return [output], {"evaluation_count": len(samples), "parameters": names}


# ---------------------------------------------------------------------------
# Stage 6: D3.3-style DoE and test-request contract
# ---------------------------------------------------------------------------


def make_doe_model(pybamm_module: Any, model_name: str) -> Any:
    model_key = model_name.strip().upper()
    if model_key == "DFN":
        return pybamm_module.lithium_ion.DFN()
    if model_key == "SPME":
        return pybamm_module.lithium_ion.SPMe()
    if model_key == "SPM":
        return pybamm_module.lithium_ion.SPM()
    raise WorkflowError("doe.model must be one of DFN, SPMe or SPM")


def make_profile_fitness(
    config: Mapping[str, Any],
) -> Callable[[Sequence[float]], float]:
    """Build the Sobol objective shared by DoE and historical profiles."""

    import numpy as np
    import pybamm
    from SALib.analyze import sobol
    from SALib.sample import saltelli

    sensitivity_parameters = list(config["sensitivity_parameters"])
    base_parameter_values = pybamm.ParameterValues(str(config["parameter_set"]))
    sobol_problem = {
        "num_vars": len(sensitivity_parameters),
        "names": sensitivity_parameters,
        "bounds": [[0.9, 1.1] for _ in sensitivity_parameters],
    }

    def profile_fitness(raw_values: Sequence[float]) -> float:
        duration_second = float(raw_values[0])
        model_current_ampere = float(raw_values[1])
        if duration_second <= 0:
            return 0.0

        samples = saltelli.sample(
            sobol_problem,
            int(config["sobol_base_samples"]),
            calc_second_order=False,
        )
        outputs: list[float] = []
        for sample in samples:
            parameters = base_parameter_values.copy()
            for index, name in enumerate(sensitivity_parameters):
                parameters.update({name: parameters[name] * float(sample[index])})
            parameters.update({"Current function [A]": model_current_ampere})
            simulation = pybamm.Simulation(
                make_doe_model(pybamm, str(config["model"])),
                parameter_values=parameters,
            )
            try:
                solution = simulation.solve(
                    t_eval=np.linspace(
                        0.0,
                        duration_second,
                        int(config["time_points"]),
                    )
                )
                voltage = extract_solution_variable(
                    solution,
                    ["Terminal voltage [V]", "Battery voltage [V]", "Voltage [V]"],
                )
                outputs.append(float(np.var(voltage)))
            except Exception as error:
                LOGGER.debug("DoE candidate simulation failed: %s", error)
                outputs.append(0.0)

        analysis = sobol.analyze(
            sobol_problem,
            np.asarray(outputs),
            calc_second_order=False,
            print_to_console=False,
        )
        return float(np.nansum(analysis["S1"]))

    return profile_fitness


def doe_stage(context: WorkflowContext) -> tuple[Sequence[Path], Mapping[str, Any]]:
    import numpy as np
    import pybop
    from pybop.costs.evaluation import Evaluation

    cfg = context.config["doe"]
    sensitivity_parameters = list(cfg["sensitivity_parameters"])
    profile_fitness = make_profile_fitness(cfg)

    def evaluate_batch(parameter_values: Any) -> Any:
        values = np.atleast_2d(parameter_values)
        return np.asarray([profile_fitness(row) for row in values], dtype=float)

    class SobolProfileProblem(pybop.Problem):
        def __init__(self, parameters: Any) -> None:
            super().__init__(simulator=None, cost=None)
            self._parameters = parameters
            self._has_sensitivities = False
            self._minimising = False

        def evaluate_batch(self, inputs: Sequence[Mapping[str, float]], calculate_sensitivities: bool = False) -> Any:
            if calculate_sensitivities:
                raise NotImplementedError("Gradients are not implemented for this DoE objective")
            values = np.full(len(inputs), -np.inf)
            valid = [
                index
                for index, raw_inputs in enumerate(inputs)
                if self.parameters.verify_inputs(raw_inputs)
            ]
            if valid:
                matrix = np.asarray(
                    [
                        [inputs[index][name] for name in self.parameters.names]
                        for index in valid
                    ],
                    dtype=float,
                )
                values[valid] = evaluate_batch(matrix)
            return Evaluation(values=values)

    duration_bounds = [float(value) for value in cfg["duration_bounds_second"]]
    current_bounds = [float(value) for value in cfg["current_bounds_ampere"]]
    design_parameters = pybop.Parameters(
        {
            "CC duration [s]": pybop.Parameter(
                initial_value=sum(duration_bounds) / 2.0,
                bounds=duration_bounds,
            ),
            "Current [A]": pybop.Parameter(
                initial_value=sum(current_bounds) / 2.0,
                bounds=current_bounds,
            ),
        }
    )
    problem = SobolProfileProblem(design_parameters)
    options = pybop.PintsOptions(
        max_unchanged_iterations=int(cfg["max_unchanged_iterations"]),
        max_iterations=int(cfg["pso_iterations"]),
    )
    result = pybop.PSO(problem, options=options).run()
    best = result.best_inputs
    score = float(problem(best))

    doe_result = {
        "method": "PSO profile optimisation with Sobol fitness",
        "implementation": "Adapted from DigiBatt D3.3 and the supplied PyBOP 26.3 notebook",
        "virtual_model": str(cfg["model"]),
        "parameter_set": str(cfg["parameter_set"]),
        "sensitivity_parameters": sensitivity_parameters,
        "best_profile": {
            "duration_second": float(best["CC duration [s]"]),
            "model_current_ampere": float(best["Current [A]"]),
        },
        "fitness": {
            "name": "sum of first-order Sobol indices",
            "value": score,
        },
        "settings": {
            "sobol_base_samples": int(cfg["sobol_base_samples"]),
            "pso_iterations": int(cfg["pso_iterations"]),
            "time_points": int(cfg["time_points"]),
        },
        "note": "Default settings are deliberately small for integration testing and are not a convergence study.",
    }
    result_path = write_json(context.paths.doe / "doe_result.json", doe_result)
    context.artefacts["doe_result"] = result_path
    context.values["doe_result"] = doe_result

    request = build_test_request(context, doe_result)
    request_path = write_json(context.paths.doe / "test_request.json", request)
    validate_test_request(request_path, resolve_project_path(context.config["trigger"]["schema_file"]))
    context.artefacts["test_request"] = request_path

    trigger_result_path: Path | None = None
    if bool(context.config["trigger"]["submit"]):
        from trigger_interface import submit_test_request

        response = submit_test_request(request)
        trigger_result_path = write_json(context.paths.doe / "trigger_response.json", response)
        context.artefacts["trigger_response"] = trigger_result_path

    artefacts = [result_path, request_path]
    if trigger_result_path:
        artefacts.append(trigger_result_path)
    return artefacts, {
        "fitness": score,
        "request_status": request["status"],
        "submitted": bool(context.config["trigger"]["submit"]),
    }


def hybrid_selection_stage(
    context: WorkflowContext,
) -> tuple[Sequence[Path], Mapping[str, Any]]:
    """Compare battfeed history with the profile generated by the master DoE."""

    if __package__:
        from .hybrid_testing import (
            BattfeedHttpClient,
            TestProfile,
            TestStep,
            evaluate_and_select_profile,
        )
    else:
        from hybrid_testing import (
            BattfeedHttpClient,
            TestProfile,
            TestStep,
            evaluate_and_select_profile,
        )

    hybrid_config = context.config["hybrid_testing"]
    historical_profiles = list(
        context.values.get("battfeed_historical_profiles", [])
    )
    doe_result = context.values["doe_result"]
    test_request = read_json(context.artefacts["test_request"])
    generated_profile = TestProfile(
        profile_id=f"{context.run_id}-doe-candidate",
        requirement=str(hybrid_config["requirement"]),
        protocol=[TestStep.from_payload(step) for step in test_request["protocol"]],
        objective_value=float(doe_result["fitness"]["value"]),
        objective_direction="maximize",
        source="hybrid_testing_pipeline",
        metadata={
            "selection_source": "optimized_candidate",
            "test_request": relative_uri(
                context.artefacts["test_request"], context.paths.hybrid
            ),
        },
    )
    step_fitness = make_profile_fitness(context.config["doe"])

    def evaluate_historical(profile: TestProfile) -> float:
        # Profile currents use the BDF convention; PyBaMM uses positive
        # discharge, so the sign is inverted at the scoring boundary.
        step_scores = [
            step_fitness([step.duration_second, -step.current_ampere])
            for step in profile.protocol
        ]
        return sum(step_scores) / len(step_scores)

    result = evaluate_and_select_profile(
        historical_profiles,
        generated_profile,
        evaluate_historical,
    )
    write_back_enabled = bool(hybrid_config.get("write_back", False))
    write_back = {
        "enabled": write_back_enabled,
        "performed": False,
        "profile_id": None,
        "reason": "disabled" if not write_back_enabled else "historical selected",
    }
    if write_back_enabled and result.selected_source == "generated":
        client = BattfeedHttpClient(
            str(hybrid_config["service_url"]),
            timeout_second=float(hybrid_config["timeout_second"]),
        )
        stored_profile = client.store_profile(result.selected_profile)
        write_back = {
            "enabled": True,
            "performed": True,
            "profile_id": stored_profile.profile_id,
            "reason": "generated profile selected",
        }

    payload = {
        "requirement": generated_profile.requirement,
        "objective": {
            "name": doe_result["fitness"]["name"],
            "direction": generated_profile.objective_direction,
            "multi_step_aggregation": "mean of per-step objective values",
        },
        "write_back": write_back,
        **result.to_payload(),
    }
    output = write_json(context.paths.hybrid / "selection_result.json", payload)
    context.artefacts["hybrid_selection"] = output
    context.values["hybrid_selection"] = result
    return [output], {
        "historical_count": len(historical_profiles),
        "selected_source": result.selected_source,
        "selected_profile_id": result.selected_profile.profile_id,
        "winning_objective": result.selected_profile.objective_value,
        "write_back_performed": write_back["performed"],
    }


def build_test_request(context: WorkflowContext, doe_result: Mapping[str, Any]) -> dict[str, Any]:
    best = doe_result["best_profile"]
    model_current = float(best["model_current_ampere"])

    # The DoE model follows the PyBaMM convention (positive means discharge).
    # The handover request follows BDF/battfeed (positive means charge), so the
    # current sign is inverted at this boundary.
    request_current = -model_current
    identity = context.config["identity"]
    constraints = context.config["trigger"]["constraints"]
    return {
        "schema_version": "0.1",
        "request_id": str(uuid.uuid4()),
        "created_at": utc_now(),
        "cell": {
            "id": identity["twin_id"],
            "label": identity["cell_name"],
            "serial_number": identity["serial_number"],
        },
        "source": {
            "workflow": "DigiBatt D3.4 integration workflow",
            "method": "sobol_pso",
            "virtual_model": doe_result["virtual_model"],
            "objective": doe_result["fitness"]["name"],
            "objective_value": doe_result["fitness"]["value"],
            "doe_result": relative_uri(context.artefacts["doe_result"], context.paths.doe),
        },
        "protocol": [
            {
                "sequence": 1,
                "step_type": "constant_current",
                "current_ampere": request_current,
                "duration_second": float(best["duration_second"]),
                "current_sign_convention": "positive_charge_negative_discharge",
            }
        ],
        "constraints": {
            "minimum_voltage_volt": float(constraints["minimum_voltage_volt"]),
            "maximum_voltage_volt": float(constraints["maximum_voltage_volt"]),
            "maximum_absolute_current_ampere": float(constraints["maximum_absolute_current_ampere"]),
            "maximum_duration_second": float(constraints["maximum_duration_second"]),
        },
        "safety": {
            "requires_operator_approval": True,
            "automatic_hardware_execution_permitted": False,
        },
        "status": "proposed_not_executed",
    }


def validate_test_request(request_path: Path, schema_path: Path) -> None:
    """Validate both the JSON shape and the small cross-field safety contract."""

    from jsonschema import Draft202012Validator, FormatChecker

    schema = read_json(schema_path)
    request = read_json(request_path)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(request), key=lambda item: list(item.absolute_path))
    if errors:
        messages = [f"{'/'.join(map(str, error.absolute_path))}: {error.message}" for error in errors]
        raise WorkflowError("Test request failed JSON Schema validation: " + "; ".join(messages))

    limits = request["constraints"]
    if limits["minimum_voltage_volt"] >= limits["maximum_voltage_volt"]:
        raise WorkflowError("Test-request minimum voltage must be below maximum voltage")

    sequences = [step["sequence"] for step in request["protocol"]]
    expected_sequences = list(range(1, len(sequences) + 1))
    if sequences != expected_sequences:
        raise WorkflowError("Protocol sequence numbers must be contiguous and start at 1")

    for step in request["protocol"]:
        if abs(float(step["current_ampere"])) > float(
            limits["maximum_absolute_current_ampere"]
        ):
            raise WorkflowError("A requested current exceeds the declared current limit")
        if float(step["duration_second"]) > float(limits["maximum_duration_second"]):
            raise WorkflowError("A requested step exceeds the declared duration limit")


# ---------------------------------------------------------------------------
# Stage 7: COLD semantic record
# ---------------------------------------------------------------------------


def semantic_stage(context: WorkflowContext) -> tuple[Sequence[Path], Mapping[str, Any]]:
    from cold.models import core as core_models

    identity = context.config["identity"]
    form_factor = str(identity["form_factor"]).upper()
    if form_factor == "CR2032":
        cell_class = core_models.CR2032Cell
    elif form_factor == "INR18650":
        cell_class = core_models.INR18650Cell
    else:
        cell_class = core_models.BatteryCell

    cell = cell_class(
        identifier=str(identity["twin_id"]),
        label=str(identity["cell_name"]),
        hasDataset=[relative_uri(context.artefacts["bdf"], context.paths.semantic)],
        hasModelParameterSet=[relative_uri(context.artefacts["parameters"], context.paths.semantic)],
        hasSimulationResult=[relative_uri(context.artefacts["simulation"], context.paths.semantic)],
        hasRecommendedTest=[relative_uri(context.artefacts["test_request"], context.paths.semantic)],
    )
    cell.add_property(
        core_models.LinkedDataValue.from_quantity(
            float(identity["nominal_capacity_ah"]),
            "AmpereHour",
            quantity_label="NominalCapacity",
            quantity_iri="https://w3id.org/emmo/domain/battery#NominalCapacity",
        )
    )
    cell.add_property(
        core_models.LinkedDataValue.from_quantity(
            float(identity["nominal_voltage_volt"]),
            "Volt",
            quantity_label="NominalVoltage",
            quantity_iri="https://w3id.org/emmo/domain/battery#NominalVoltage",
        )
    )

    linked_data = cell.to_jsonld()
    # The uploaded COLD 0.1.0 serializer exposes Pydantic field names. Convert
    # the two JSON-LD aliases at the integration boundary while retaining all
    # ontology-generated content unchanged.
    if "identifier" in linked_data and "@id" not in linked_data:
        linked_data["@id"] = linked_data.pop("identifier")
    if "label" in linked_data and "rdfs:label" not in linked_data:
        linked_data["rdfs:label"] = linked_data.pop("label")

    linked_data["digibatt:runId"] = context.run_id
    linked_data["digibatt:generatedAt"] = utc_now()
    output = write_json(context.paths.semantic / "cold_cell_and_workflow.jsonld", linked_data)
    context.artefacts["cold_record"] = output
    return [output], {
        "cold_version": package_version("cold", "cold"),
        "cell_class": cell_class.__name__,
    }


# ---------------------------------------------------------------------------
# Stage 8: battwin envelope
# ---------------------------------------------------------------------------


def battwin_stage(context: WorkflowContext) -> tuple[Sequence[Path], Mapping[str, Any]]:
    import battwin

    identity = context.config["identity"]
    envelope_path = context.paths.twin / f"{identity['cell_name']}.twin.json"
    created = utc_now()

    model_entry = {
        "kind": "pybamm",
        "name": "DigiBatt two-RC Thevenin model",
        "source": relative_uri(context.artefacts["parameters"], context.paths.twin),
        "solver_hint": "PyBaMM default solver",
        "validity": {
            "state_of_charge": [0.0, 1.0],
        },
    }
    state: dict[str, Any] = {
        "as_of": created,
        "method": "PyBaMM forward simulation",
        "source_data": relative_uri(context.artefacts["bdf"], context.paths.twin),
    }
    if context.values.get("final_soc") is not None:
        state["state_of_charge"] = max(0.0, min(1.0, float(context.values["final_soc"])))

    envelope = {
        "bte_version": "0.1.1",
        "id": str(identity["twin_id"]),
        "identity": {
            "label": str(identity["cell_name"]),
            "manufacturer": str(identity["manufacturer"]),
            "model": str(identity["cell_model"]),
            "serial_number": str(identity["serial_number"]),
        },
        "specification": {
            "chemistry": str(identity["chemistry"]),
            "form_factor": str(identity["form_factor"]),
            "nominal_capacity_ah": float(identity["nominal_capacity_ah"]),
            "nominal_voltage_volt": float(identity["nominal_voltage_volt"]),
        },
        "models": [model_entry],
        "state": state,
        "data": [
            {
                "kind": "bdf",
                "uri": relative_uri(context.artefacts["bdf"], context.paths.twin),
                "role": "integration-demonstration",
                "description": "BDF capture produced by the battfeed simulator",
            }
        ],
        "provenance": {
            "created": created,
            "created_by": str(identity["operator"]),
            "tool": f"DigiBatt-D3.4-master/0.2; battwin/{package_version('battwin', 'battwin')}",
            "funding": "Horizon Europe grant agreement 101103997",
        },
        "extensions": {
            "digibatt:cold_record": relative_uri(context.artefacts["cold_record"], context.paths.twin),
            "digibatt:simulation_result": relative_uri(context.artefacts["simulation"], context.paths.twin),
            "digibatt:test_request": relative_uri(context.artefacts["test_request"], context.paths.twin),
            "digibatt:run_id": context.run_id,
        },
        "version": {
            "number": 1,
            # The first envelope has no predecessor. Later versions list only
            # the top-level sections changed from the previous content hash.
            "changed": [],
            "timestamp": created,
        },
    }
    write_json(envelope_path, envelope)

    validation_errors = battwin.validate_file(str(envelope_path))
    if validation_errors:
        raise WorkflowError(
            "battwin validation failed: "
            + "; ".join(str(error) for error in validation_errors)
        )

    loaded = battwin.load(str(envelope_path))
    content_hash_method = getattr(loaded, "content_hash", None)
    content_hash = content_hash_method() if callable(content_hash_method) else file_sha256(envelope_path)
    validation = {
        "validated_at": utc_now(),
        "validator": f"battwin/{package_version('battwin', 'battwin')}",
        "errors": [],
        "content_hash": content_hash,
    }
    validation_path = write_json(context.paths.twin / "battwin_validation.json", validation)
    context.artefacts["twin"] = envelope_path
    context.artefacts["twin_validation"] = validation_path
    return [envelope_path, validation_path], validation


# ---------------------------------------------------------------------------
# Manifest and workflow runner
# ---------------------------------------------------------------------------


def collect_versions() -> dict[str, str | None]:
    return {
        name: package_version(distribution, module)
        for name, distribution, module in (
            ("battfeed", "battfeed", "battfeed"),
            ("bdat", "bdat", "bdat"),
            ("pybop", "pybop", "pybop"),
            ("pybamm", "pybamm", "pybamm"),
            ("SALib", "SALib", "SALib"),
            ("cold", "cold", "cold"),
            ("battwin", "battwin", "battwin"),
        )
    }


def write_manifest(context: WorkflowContext, status: str) -> Path:
    artefacts = {}
    for name, path in context.artefacts.items():
        if path.exists() and path.is_file():
            artefacts[name] = {
                "path": relative_uri(path, context.paths.root),
                "sha256": file_sha256(path),
                "size_bytes": path.stat().st_size,
            }
    manifest = {
        "schema_version": "0.1",
        "run_id": context.run_id,
        "status": status,
        "generated_at": utc_now(),
        "configuration": "workflow_config.used.toml",
        "software": {
            "python": platform.python_version(),
            **collect_versions(),
        },
        "stages": [asdict(stage) for stage in context.stages],
        "artefacts": artefacts,
        "honesty_note": (
            "A completed integration run demonstrates software hand-offs and contract validation. "
            "It does not by itself validate model accuracy, DoE optimality, or safe operation of laboratory hardware."
        ),
    }
    return write_json(context.paths.root / "manifest.json", manifest)


def run_workflow(config_path: Path, run_id_override: str | None, verbose: bool) -> Path:
    config = load_toml(config_path)
    run_name = str(config["project"]["run_name"])
    run_id = run_id_override or f"{run_name}_{timestamp_for_path()}"
    output_root = resolve_project_path(config["project"]["output_root"])
    paths = RunPaths.create(output_root, run_id)
    setup_logging(paths.logs / "workflow.log", verbose)
    context = WorkflowContext(config=config, config_path=config_path, paths=paths, run_id=run_id)

    # Store the exact configuration used for this run. This is preferable to
    # recording only the path, because the source file may change later.
    shutil.copy2(config_path, paths.root / "workflow_config.used.toml")

    try:
        report = preflight_report(config)
        preflight_path = write_json(paths.root / "preflight.json", report)
        context.artefacts["preflight"] = preflight_path
        enforce_preflight(report, strict=bool(config["project"]["strict_preflight"]))

        run_stage(context, "battfeed acquisition", lambda: acquire_battfeed_simulator(context))
        if bool(config["bdat"]["enabled"]):
            run_stage(context, "BDAT structuring", lambda: analyse_with_bdat(context))
        run_stage(context, "parameterisation", lambda: parameterisation_stage(context))
        run_stage(context, "PyBaMM forward simulation", lambda: forward_simulation_stage(context))
        if bool(config["sensitivity"]["enabled"]):
            run_stage(context, "sensitivity analysis", lambda: sensitivity_stage(context))
        if bool(config["hybrid_testing"]["enabled"]):
            run_stage(
                context,
                "battfeed historical profile retrieval",
                lambda: battfeed_profiles_stage(context),
            )
        if bool(config["doe"]["enabled"]):
            run_stage(context, "D3.3 DoE and test request", lambda: doe_stage(context))
        else:
            raise WorkflowError("The D3.4 integration run requires the DoE stage to create a test request")
        if bool(config["hybrid_testing"]["enabled"]):
            run_stage(
                context,
                "Hybrid Testing profile selection",
                lambda: hybrid_selection_stage(context),
            )
        if bool(config["semantic"]["enabled"]):
            run_stage(context, "COLD semantic record", lambda: semantic_stage(context))
        else:
            raise WorkflowError("The D3.4 integration run requires the COLD semantic stage")
        run_stage(context, "battwin envelope", lambda: battwin_stage(context))

        manifest = write_manifest(context, "completed")
        LOGGER.info("Workflow completed: %s", manifest)
        return manifest
    except Exception:
        manifest = write_manifest(context, "failed")
        LOGGER.error("Workflow failed. Partial manifest: %s", manifest)
        raise


def command_preflight(config_path: Path) -> int:
    config = load_toml(config_path)
    report = preflight_report(config)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 2


def command_validate_request(request_path: Path, schema_path: Path) -> int:
    validate_test_request(request_path, schema_path)
    print(f"Valid test request: {request_path}")
    return 0


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the DigiBatt D3.4 integration workflow")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="TOML configuration file")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run the complete integration workflow")
    run_parser.add_argument("--run-id", help="Optional stable run directory name")
    run_parser.add_argument("--verbose", action="store_true", help="Enable debug logging")

    subparsers.add_parser("preflight", help="Check Python and package versions")

    validate_parser = subparsers.add_parser("validate-request", help="Validate a JSON test request")
    validate_parser.add_argument("request", type=Path)
    validate_parser.add_argument(
        "--schema",
        type=Path,
        default=ROOT / "schemas" / "test_request.schema.json",
    )
    return parser.parse_args()


def main() -> int:
    arguments = parse_arguments()
    config_path = arguments.config.expanduser().resolve()
    if not config_path.exists():
        raise SystemExit(f"Configuration file not found: {config_path}")

    if arguments.command == "preflight":
        return command_preflight(config_path)
    if arguments.command == "validate-request":
        return command_validate_request(arguments.request.resolve(), arguments.schema.resolve())
    if arguments.command == "run":
        manifest = run_workflow(config_path, arguments.run_id, arguments.verbose)
        print(manifest)
        return 0
    raise AssertionError(f"Unhandled command: {arguments.command}")


if __name__ == "__main__":
    raise SystemExit(main())
