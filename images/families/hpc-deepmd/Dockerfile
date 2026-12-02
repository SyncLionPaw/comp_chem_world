FROM comp-chem-world-base

COPY wheels/ /opt/wheels/
COPY requirements.lock.txt /tmp/requirements.lock

RUN python3 -m venv /opt/ccb-venv \
 && /opt/ccb-venv/bin/python -m pip install --no-cache-dir --no-index --find-links=/opt/wheels --only-binary=:all: --require-hashes -r /tmp/requirements.lock \
 && rm -rf /opt/wheels /tmp/requirements.lock

ENV PATH="/opt/ccb-venv/bin:${PATH}"
