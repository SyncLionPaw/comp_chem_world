FROM comp-chem-world-base
WORKDIR /app

COPY requirements.lock.txt /tmp/ir-requirements.lock.txt
RUN python3 -m venv /opt/ir-science \
 && /opt/ir-science/bin/pip install --default-timeout=120 --retries=8 --require-hashes -r /tmp/ir-requirements.lock.txt \
 && /opt/ir-science/bin/pip check \
 && rm /tmp/ir-requirements.lock.txt

ENV PATH="/opt/ir-science/bin:${PATH}" \
    OPENBLAS_NUM_THREADS=2 \
    OMP_NUM_THREADS=2
