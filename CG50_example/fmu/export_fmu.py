"""Turn a twin with an equivalent-circuit model into an FMU.

    python export_fmu.py TWIN.twin.json OUT.fmu [--model NAME]

The twin has to hold an ECM Parameter Set (battwin's format) inline. Its tables are compiled into the FMU, which
then needs neither Python nor battwin. Tables over the state of charge are supported, tables over temperature are
not. One binary is built for each compiler found: CC or gcc for this machine, and x86_64-w64-mingw32-gcc for
Windows when building on Linux.

The signals are named as in the DigiBatt cell FMU v2.0 (doi:10.5281/zenodo.17234801) where they mean the same.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import platform
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import quoteattr

from battwin import load
from battwin.ecm import ecm_ps_problems

HERE = Path(__file__).resolve().parent
SOURCES = [HERE / "ecm_fmu.c", *sorted((HERE / "include").glob("*.h"))]
UNITS = {"A": 'A="1"', "V": 'kg="1" m="2" s="-3" A="-1"', "W": 'kg="1" m="2" s="-3"', "kW": 'kg="1" m="2" s="-3" factor="1000"',
         "Ohm": 'kg="1" m="2" s="-3" A="-2"', "s": 's="1"', "%": 'factor="0.01"'}


NOTES = [
    "A positive current or power charges the cell.",
    "100 % state of charge is the nominal capacity in the twin, resources/twin.json.",
    "The model holds for the currents and the temperature it was fitted to. The description in the twin names them. The FMU does not check the current.",
    "The FMU reports limits and does not enforce them. Stop the cell when WITHIN_LIMITS is 0: beyond that point the values have no meaning.",
    "A power the cell cannot reach gives its largest power and the status fmi2Warning.",
    "An input is held constant during a step. Use steps no longer than those in which the load changes.",
    "The temperature and ageing have no effect, so there are no inputs for them.",
]


def variables(rc: int) -> list[dict]:
    """The variables in the order of the value references in ecm_fmu.c."""
    given = lambda name, unit, start, text: {"name": name, "causality": "input", "unit": unit, "start": start, "description": text}
    result = lambda name, unit, text: {"name": name, "causality": "output", "unit": unit, "start": None, "description": text}
    listed = [
        given("CURRENT_IN_A", "A", 0, "Cell current, positive when the cell is charged"),
        given("POWER_IN_kW", "kW", 0, "Cell power, positive when the cell is charged. Used when POWER_SWITCH is 1"),
        given("POWER_SWITCH", None, 0, "0 takes the current as input, 1 the power"),
        {**given("SET_START_SOC_pc", "%", 100, "State of charge at the start"), "causality": "parameter"},
        result("Voltage_V", "V", "Cell voltage"),
        result("Current_A", "A", "Cell current, positive when the cell is charged"),
        result("Power_W", "W", "Cell power, positive when the cell is charged"),
        result("SoC_pc", "%", "State of charge"),
        result("OCV_V", "V", "Open-circuit voltage"),
        result("R0_Ohm", "Ohm", "Series resistance"),
        result("WITHIN_LIMITS", None, "1 while voltage and state of charge are within the limits of the model, otherwise 0"),
    ]
    for k in range(1, rc + 1):
        listed += [result(f"R{k}_Ohm", "Ohm", f"Resistance of RC element {k}"), result(f"Tau{k}_s", "s", f"Time constant of RC element {k}")]
    return listed


def table(name: str, value, where: str) -> dict[str, list[float]]:
    if isinstance(value, (int, float)):
        return {"x": [0.0], "y": [float(value)]}
    if "z" in value:
        raise SystemExit(f"{where} is a table over temperature, which the FMU does not support yet")
    x, y = ([float(v) for v in value[axis]] for axis in "xy")
    if len(x) != len(y) or any(b <= a for a, b in zip(x, x[1:])):
        raise SystemExit(f"{where} needs as many values as points, and points that increase")
    return {"x": x, "y": y}


def header(document: dict) -> tuple[str, int]:
    """model_data.h: everything the C code needs from the twin, without the identifier."""
    cell, circuit = document["Parameterisation"]["Cell"], document["Parameterisation"]["Circuit"]
    if "Open-circuit voltage [V]" not in circuit:
        raise SystemExit("the model has separate open-circuit voltages for charge and discharge, which the FMU does not support yet")
    if missing := [name for name in ("Lower voltage cut-off [V]", "Upper voltage cut-off [V]") if name not in cell]:
        raise SystemExit(f"the model states no {' and no '.join(missing)}")
    rc = int(cell["Number of RC elements"])
    lines = ["/* Written by export_fmu.py. Do not edit. */", "typedef struct { int n; const double *x, *y; } Table;", f"#define N_RC {rc}",
             f"#define CAPACITY_AH {float(cell['Nominal cell capacity [A.h]'])!r}", f"#define LOWER_VOLTAGE {float(cell['Lower voltage cut-off [V]'])!r}",
             f"#define UPPER_VOLTAGE {float(cell['Upper voltage cut-off [V]'])!r}", "#define START_SOC_PC 100.0"]

    def array(name: str, parameter: str) -> str:
        data = table(name, circuit[parameter], parameter)
        for axis in "xy":
            lines.append(f"static const double {name}_{axis}[] = {{{', '.join(map(repr, data[axis]))}}};")
        return f"{{{len(data['x'])}, {name}_x, {name}_y}}"

    lines.append(f"static const Table OCV = {array('ocv', 'Open-circuit voltage [V]')};")
    lines.append(f"static const Table R0 = {array('r0', 'R0 [Ohm]')};")
    for symbol, unit in (("R", "Ohm"), ("C", "F")):
        entries = [array(f"{symbol.lower()}{k}", f"{symbol}{k} [{unit}]") for k in range(1, rc + 1)]
        lines.append(f"static const Table {symbol}[N_RC] = {{{', '.join(entries)}}};")
    return "\n".join(lines) + "\n", rc


def description(title: str, text: str, guid: str, listed: list[dict], created: str) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<fmiModelDescription fmiVersion="2.0" modelName={quoteattr(title)} guid="{guid}" description={quoteattr(text)} '
           f'generationTool="export_fmu.py (DigiBatt D3.4)" generationDateAndTime="{created}" variableNamingConvention="flat" numberOfEventIndicators="0">',
           '  <CoSimulation modelIdentifier="ecm_fmu" canHandleVariableCommunicationStepSize="true" canGetAndSetFMUstate="true">',
           '    <SourceFiles><File name="ecm_fmu.c"/></SourceFiles>', "  </CoSimulation>", "  <UnitDefinitions>"]
    out += [f'    <Unit name="{name}"><BaseUnit {base}/></Unit>' for name, base in UNITS.items()]
    out += ["  </UnitDefinitions>", '  <DefaultExperiment startTime="0" stopTime="3600" stepSize="1"/>', "  <ModelVariables>"]
    for number, item in enumerate(listed):
        kind = item["causality"]
        variability = "fixed" if kind == "parameter" else "continuous"
        initial = ' initial="exact"' if kind == "parameter" else ' initial="calculated"' if kind == "output" else ""
        unit = f' unit="{item["unit"]}"' if item["unit"] else ""
        start = f' start="{item["start"]}"' if item["start"] is not None else ""
        out.append(f'    <ScalarVariable name="{item["name"]}" valueReference="{number}" causality="{kind}" variability="{variability}"{initial} '
                   f'description={quoteattr(item["description"])}><Real{unit}{start}/></ScalarVariable>')
    outputs = [n for n, item in enumerate(listed, 1) if item["causality"] == "output"]
    out += ["  </ModelVariables>", "  <ModelStructure>"]
    # An input acts during the next step, so no output depends on it at the same moment. At the start it does.
    for part, known in (("Outputs", ""), ("InitialUnknowns", "1 2 3 4")):
        out += [f"    <{part}>", *[f'      <Unknown index="{n}" dependencies="{known}"/>' for n in outputs], f"    </{part}>"]
    return "\n".join([*out, "  </ModelStructure>", "</fmiModelDescription>"]) + "\n"


def compilers() -> list[tuple[str, str, list[str]]]:
    """(platform folder, file ending, command) for every binary that can be built here."""
    found = []
    own = os.environ.get("CC") or shutil.which("gcc") or shutil.which("cc")
    if platform.machine().lower() in ("amd64", "x86_64"):
        if platform.system() == "Windows" and own:
            found.append(("win64", ".dll", [own]))
        elif platform.system() == "Linux" and own:
            found.append(("linux64", ".so", [own, "-fPIC"]))
    cross = shutil.which("x86_64-w64-mingw32-gcc")
    if cross and platform.system() != "Windows":
        found.append(("win64", ".dll", [cross]))
    return found


def export(twin_path: Path, target: Path, model: str | None = None) -> Path:
    twin = load(twin_path)
    bindings = [m for m in twin.models if m.inline and "ECM-PS version" in m.inline.get("Header", {}) and model in (None, m.name)]
    if len(bindings) != 1:
        raise SystemExit(f"the twin holds {len(bindings)} matching equivalent-circuit models inline, exactly one is needed")
    document = bindings[0].inline
    if problems := ecm_ps_problems(document):
        raise SystemExit(f"not a valid ECM Parameter Set: {problems[0]}")
    data, rc = header(document)
    listed = variables(rc)
    title = document["Header"]["Title"]
    text = f"Equivalent circuit of {title}. {document['Header'].get('Description', '')}".strip()
    content = hashlib.sha256((data + json.dumps(listed) + title + (HERE / "ecm_fmu.c").read_text(encoding="utf-8")).encode("utf-8")).hexdigest()
    guid = f"{{{content[:8]}-{content[8:12]}-{content[12:16]}-{content[16:20]}-{content[20:32]}}}"
    data += f'#define MODEL_GUID "{guid}"\n'
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        for part in ("sources", "documentation", "resources"):
            (folder / part).mkdir()
        for path in SOURCES:
            shutil.copy(path, folder / "sources" / path.name)
        (folder / "sources/model_data.h").write_text(data, encoding="utf-8", newline="\n")
        shutil.copy(twin_path, folder / "resources" / "twin.json")
        rows = "".join(f"<tr><td>{v['name']}</td><td>{v['causality']}</td><td>{v['unit'] or ''}</td><td>{html.escape(v['description'])}</td></tr>" for v in listed)
        (folder / "documentation/index.html").write_text(
            f"<!DOCTYPE html><html lang='en'><meta charset='utf-8'><title>{html.escape(title)}</title><h1>{html.escape(title)}</h1><p>{html.escape(text)}</p>"
            f"<h2>Limits</h2><ul>{''.join(f'<li>{note}</li>' for note in NOTES)}</ul><h2>Signals</h2>"
            f"<table border='1'><tr><th>Name</th><th>Kind</th><th>Unit</th><th>Meaning</th></tr>{rows}</table></html>\n", encoding="utf-8")
        created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        (folder / "modelDescription.xml").write_text(description(title, text, guid, listed, created), encoding="utf-8")
        tools = compilers()
        if not tools:
            raise SystemExit("no C compiler found; install gcc or set CC")
        for system, ending, command in tools:
            binary = folder / "binaries" / system / f"ecm_fmu{ending}"
            binary.parent.mkdir(parents=True)
            subprocess.run([*command, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-static-libgcc", f"-I{folder / 'sources'}",
                            str(folder / "sources/ecm_fmu.c"), "-o", str(binary), "-lm"], check=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(p for p in folder.rglob("*") if p.is_file()):
                archive.write(path, path.relative_to(folder).as_posix())
    print(f"{target.name}: {rc} RC elements, {', '.join(system for system, _, _ in tools)}, {target.stat().st_size / 1e3:.0f} kB")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("twin", type=Path)
    parser.add_argument("fmu", type=Path)
    parser.add_argument("--model", help="name of the model, when the twin holds several")
    arguments = parser.parse_args()
    export(arguments.twin, arguments.fmu, arguments.model)
