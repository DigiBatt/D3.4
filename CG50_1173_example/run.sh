#!/bin/sh
# The whole example. SKIP_DATABASE=1 leaves out the step that needs a network connection.
set -e
step() { echo; echo "== $*"; }
if [ -z "$SKIP_DATABASE" ]; then
    step "Data access: a twin from the database"; python database_cell44.py
fi
step "Data analysis: the steps of the pulse test"; python steps_1173.py
step "Model: fit and test on unseen data"; python fit_1173.py
step "How much the result depends on choices"; python sensitivity_1173.py
step "Prediction: the stored twin, run with battwin"; python twin_1173.py
step "Prediction: the twin as an FMU"; python fmu/export_fmu.py results/cg50-1173.twin.json results/cg50-1173.fmu
python check_fmu.py results/cg50-1173.fmu --profiles results/simulink
step "Figure"; python figure_1173.py results/cg50_1173.pdf
