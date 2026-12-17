#!/bin/sh
# What the container runs: "workflow", "example" or "all". The output is collected in results/.
set -e
part=${1:-all}
case "$part" in workflow|example|all) ;; *) echo "usage: workflow, example or all" >&2; exit 2 ;; esac
if [ "$part" != example ]; then
    (
        cd DigiBatt_D3_4_master_workflow
        PATH=/opt/workflow/bin:$PATH
        python -m unittest discover -s tests
        python master.py run --run-id container
    )
    mkdir -p results/workflow && cp -r DigiBatt_D3_4_master_workflow/outputs/container/. results/workflow
fi
if [ "$part" != workflow ]; then
    (cd CG50_example && PATH=/opt/example/bin:$PATH sh run.sh)
    mkdir -p results/example && cp -r CG50_example/results/. results/example
fi
