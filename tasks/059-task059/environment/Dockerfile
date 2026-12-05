FROM comp-chem-world-base
WORKDIR /app
COPY AGENTS.md /app/AGENTS.md
RUN sed -i 's#http://ports.ubuntu.com#https://ports.ubuntu.com#g' /etc/apt/sources.list.d/ubuntu.sources \
    && apt-get -o Acquire::Retries=3 update \
    && apt-get install -y --no-install-recommends build-essential=12.10ubuntu1 python3.12-dev=3.12.3-1ubuntu0.17 cmake \
    && rm -rf /var/lib/apt/lists/*
RUN python3.12 -m venv /opt/case05-venv
ENV PATH="/opt/case05-venv/bin:${PATH}" PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
COPY wheels/ /opt/wheels/
COPY requirements.lock.txt /tmp/requirements.lock
# pymatgen depends on spglib, but the lock omits it. Install the prebuilt cp312
# wheel directly so pip never falls back to building the sdist.
RUN python -m pip install --no-cache-dir --no-index --no-deps \
         /opt/wheels/spglib-2.8.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl \
    && python -m pip install --no-cache-dir --no-index --find-links=/opt/wheels --only-binary=:all: --require-hashes -r /tmp/requirements.lock \
    && python -c 'import importlib.metadata as m, numpy, scipy, pymatgen, spglib; assert m.version("pymatgen") == "2024.5.1"' \
    && rm -rf /opt/wheels
RUN apt-get -o Acquire::Retries=3 update \
    && apt-get install -y --no-install-recommends tmux=3.4-1ubuntu0.2 \
    && rm -rf /var/lib/apt/lists/*
COPY assets/ /app/assets/
RUN rm -rf /app/assets/build
