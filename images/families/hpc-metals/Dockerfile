FROM --platform=linux/amd64 comp-chem-world-base

WORKDIR /opt/build

COPY assets/wheels/ /tmp/suite29-wheels/
COPY assets/requirements.lock.txt /tmp/suite29-requirements.lock.txt

RUN apt-get update \
 && apt-get install -y --no-install-recommends g++ libgomp1 python3-dev \
 && rm -rf /var/lib/apt/lists/* \
 && python3 -m venv /opt/suite29-science \
 && /opt/suite29-science/bin/pip install --no-cache-dir --no-index --find-links=/tmp/suite29-wheels --require-hashes -r /tmp/suite29-requirements.lock.txt \
 && /opt/suite29-science/bin/pip check \
 && /opt/suite29-science/bin/python -c "import numpy,scipy,ase,calorine,phonopy" \
 && rm -rf /tmp/suite29-wheels /tmp/suite29-requirements.lock.txt
