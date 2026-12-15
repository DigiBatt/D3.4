#!/bin/sh
# The whole example. The first step reads from the project database and needs a network connection.
set -e
step() { echo; echo "== $*"; }
step "Data: the cell and its rate test from the project database"; python data.py
step "Model: fit to two of the five discharges"; python model.py
step "Prediction: the other three, and their records"; python predict.py
step "How much the result depends on choices"; python checks.py
step "The twin as an FMU"; python fmu/export_fmu.py results/cg50-44.twin.json results/cg50-44.fmu
python check_fmu.py results/cg50-44.fmu --profiles results/simulink
step "Figure"; python figure.py results/cg50_44.pdf
