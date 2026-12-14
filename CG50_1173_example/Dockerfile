# The example as a container. Build it from the root of the repository:
#   docker build -f CG50_1173_example/Dockerfile -t digibatt-cg50 .
#   docker run --name cg50 digibatt-cg50
#   docker cp cg50:/work/CG50_1173_example/results .
FROM python:3.12.11-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends git gcc libc6-dev gcc-mingw-w64-x86-64 \
 && rm -rf /var/lib/apt/lists/*
COPY CG50_1173_example/requirements.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /work/CG50_1173_example
COPY D2_2_PyBOP_26_3_upgrade/data/DigiBatt_CG50_1173_HPPC.parquet /work/D2_2_PyBOP_26_3_upgrade/data/
COPY CG50_1173_example .
RUN useradd --create-home twin && chown -R twin .
USER twin
CMD ["sh", "run.sh"]
