# The D3.4 workflow and the CG50 example in one container.
#   docker build -t digibatt-d34 .
#   docker run --name d34 digibatt-d34            both; or add "workflow" or "example"
#   docker cp d34:/work/results .
FROM python:3.12.11-slim@sha256:47ae396f09c1303b8653019811a8498470603d7ffefc29cb07c88f1f8cb3d19f
RUN apt-get update \
 && apt-get install -y --no-install-recommends git gcc libc6-dev gcc-mingw-w64-x86-64 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /work

# The two pin different versions of PyBaMM and battwin, so each has an environment of its own.
COPY DigiBatt_D3_4_master_workflow/requirements.txt DigiBatt_D3_4_master_workflow/
COPY DigiBatt_D3_4_master_workflow/dependencies DigiBatt_D3_4_master_workflow/dependencies
COPY DigiBatt_D3_4_master_workflow/scripts DigiBatt_D3_4_master_workflow/scripts
RUN python -m venv /opt/workflow \
 && /opt/workflow/bin/pip install --no-cache-dir -r DigiBatt_D3_4_master_workflow/requirements.txt \
 && /opt/workflow/bin/python DigiBatt_D3_4_master_workflow/scripts/install_dependencies.py --source-root /opt/dependencies
COPY CG50_example/requirements.lock.txt CG50_example/
RUN python -m venv /opt/example \
 && /opt/example/bin/pip install --no-cache-dir -r CG50_example/requirements.lock.txt

COPY DigiBatt_D3_4_master_workflow DigiBatt_D3_4_master_workflow
COPY CG50_example CG50_example
COPY container.sh .
RUN useradd --create-home twin && mkdir results && chown -R twin /work
USER twin
ENTRYPOINT ["sh", "container.sh"]
CMD ["all"]
