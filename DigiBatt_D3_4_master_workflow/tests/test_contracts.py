from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import sys
from types import SimpleNamespace
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from master import (  # noqa: E402
    WorkflowError,
    make_ecm_parameter_values,
    semantic_stage,
    validate_test_request,
)


class FakeParameterValues(dict):
    """Small test double for the PyBaMM ParameterValues methods used here."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name
        self.initial_state = None

    def update(self, values, check_already_exists=True) -> None:
        del check_already_exists
        super().update(values)

    def set_initial_state(self, state: str) -> None:
        self.initial_state = state


class ContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.schema = PROJECT_ROOT / "schemas" / "test_request.schema.json"

    def _request(self) -> dict:
        return {
            "schema_version": "0.1",
            "request_id": "f3fcd810-2f9b-4cdd-a587-0e991fa43255",
            "created_at": "2026-08-03T09:00:00Z",
            "cell": {
                "id": "urn:bte:digibatt:demo-cell-001",
                "label": "DemoCell-001",
                "serial_number": "SIMULATED-001",
            },
            "source": {
                "workflow": "DigiBatt D3.4 integration workflow",
                "method": "sobol_pso",
                "virtual_model": "SPM",
                "objective": "sum of first-order Sobol indices",
                "objective_value": 0.9,
                "doe_result": "doe_result.json",
            },
            "protocol": [
                {
                    "sequence": 1,
                    "step_type": "constant_current",
                    "current_ampere": -1.0,
                    "duration_second": 60.0,
                    "current_sign_convention": "positive_charge_negative_discharge",
                }
            ],
            "constraints": {
                "minimum_voltage_volt": 2.0,
                "maximum_voltage_volt": 3.4,
                "maximum_absolute_current_ampere": 2.0,
                "maximum_duration_second": 180.0,
            },
            "safety": {
                "requires_operator_approval": True,
                "automatic_hardware_execution_permitted": False,
            },
            "status": "proposed_not_executed",
        }

    def _write_and_validate(self, request: dict) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "request.json"
            path.write_text(json.dumps(request), encoding="utf-8")
            validate_test_request(path, self.schema)


    def _simulation_config(self, mode: str = "configured_soc") -> dict:
        return {
            "identity": {
                "minimum_voltage_volt": 2.0,
                "maximum_voltage_volt": 3.4,
                "nominal_capacity_ah": 0.22,
            },
            "simulation": {
                "initialisation_mode": mode,
                "initial_soc": 0.85,
            },
        }

    def _ecm_parameters(self) -> dict:
        return {
            "R0 [Ohm]": 0.01,
            "R1 [Ohm]": 0.01,
            "R2 [Ohm]": 0.02,
            "Tau1 [s]": 1.0,
            "Tau2 [s]": 10.0,
        }

    def test_configured_soc_does_not_infer_state_from_voltage(self) -> None:
        fake_pybamm = SimpleNamespace(ParameterValues=FakeParameterValues)
        with patch.dict(sys.modules, {"pybamm": fake_pybamm}):
            values = make_ecm_parameter_values(
                self._simulation_config("configured_soc"),
                self._ecm_parameters(),
                observed_voltage=[2.0, 2.1],
            )
        self.assertEqual(values["Initial SoC"], 0.85)
        self.assertIsNone(values.initial_state)

    def test_observed_voltage_mode_calls_set_initial_state(self) -> None:
        fake_pybamm = SimpleNamespace(ParameterValues=FakeParameterValues)
        with patch.dict(sys.modules, {"pybamm": fake_pybamm}):
            values = make_ecm_parameter_values(
                self._simulation_config("observed_voltage"),
                self._ecm_parameters(),
                observed_voltage=[3.1, 3.0],
            )
        self.assertEqual(values.initial_state, "3.1 V")

    def test_unknown_simulation_initialisation_mode_is_rejected(self) -> None:
        fake_pybamm = SimpleNamespace(ParameterValues=FakeParameterValues)
        with patch.dict(sys.modules, {"pybamm": fake_pybamm}):
            with self.assertRaises(WorkflowError):
                make_ecm_parameter_values(
                    self._simulation_config("guess"),
                    self._ecm_parameters(),
                    observed_voltage=[3.1],
                )

    def test_cached_parameter_file_has_required_values(self) -> None:
        path = PROJECT_ROOT / "inputs" / "cached_ecm_parameters.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        required = {"R0 [Ohm]", "R1 [Ohm]", "R2 [Ohm]", "Tau1 [s]", "Tau2 [s]"}
        self.assertEqual(set(payload["parameters"]), required)
        self.assertTrue(all(float(value) > 0 for value in payload["parameters"].values()))

    def test_example_request_validates(self) -> None:
        self._write_and_validate(self._request())

    def test_request_above_current_limit_is_rejected(self) -> None:
        request = self._request()
        request["protocol"][0]["current_ampere"] = -2.5
        with self.assertRaises(WorkflowError):
            self._write_and_validate(request)

    def test_invalid_uuid_is_rejected(self) -> None:
        request = self._request()
        request["request_id"] = "not-a-uuid"
        with self.assertRaises(WorkflowError):
            self._write_and_validate(request)

    def test_battinfo_records_keep_values_and_links(self) -> None:
        import battinfo
        from rdflib import Graph, Literal, URIRef

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "semantic").mkdir()
            contents = {
                "bdf": "data.bdf.csv",
                "parameters": "parameters.json",
                "simulation": "simulation.csv",
                "test_request": "request.json",
            }
            artefacts = {name: root / file for name, file in contents.items()}
            for path in artefacts.values():
                path.write_text("{}", encoding="utf-8")
            artefacts["test_request"].write_text(json.dumps(self._request()), encoding="utf-8")
            context = SimpleNamespace(
                config={
                    "identity": {
                        "twin_id": "urn:bte:digibatt:test-cell",
                        "cell_name": "TestCell",
                        "serial_number": "TEST-001",
                        "cell_model": "Model",
                        "manufacturer": "Manufacturer",
                        "chemistry": "NCA",
                        "cell_format": "cylindrical",
                        "nominal_capacity_ah": 4.25,
                        "nominal_voltage_volt": 3.65,
                    }
                },
                run_id="test",
                paths=SimpleNamespace(semantic=root / "semantic"),
                artefacts=artefacts,
            )
            files, details = semantic_stage(context)
            documents = json.loads(files[0].read_text(encoding="utf-8"))["@graph"]
            graph = Graph()
            for path in files[1:]:
                record = json.loads(path.read_text(encoding="utf-8"))
                # The inline context lets the test run without a network.
                linked = battinfo.record_to_jsonld(record, path.parent.name, context="inline")
                graph.parse(data=json.dumps(linked), format="json-ld")

        self.assertEqual(len(documents), 9)
        numbers = {str(value) for value in graph.objects() if isinstance(value, Literal)}
        # Capacity, voltage, and current and duration of the proposed step.
        for expected in ("4.25", "3.65", "1.0", "60.0"):
            self.assertIn(expected, numbers)
        linked_to_cell = set(graph.subjects(object=URIRef(details["cell"])))
        # Two completed tests, one planned test and three datasets.
        self.assertEqual(len(linked_to_cell), 6)


if __name__ == "__main__":
    unittest.main()
