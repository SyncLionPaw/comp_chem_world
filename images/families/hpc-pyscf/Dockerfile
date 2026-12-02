FROM comp-chem-world-base

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/opt/organic-emitter-rate-constants \
    PATH="/opt/organic-emitter-rate-constants/bin:${PATH}"

RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 libstdc++6 poppler-utils \
 && rm -rf /var/lib/apt/lists/*

COPY wheels/ /opt/wheels/
COPY assets/requirements.lock.txt /tmp/requirements.lock.txt

RUN uv venv "$VIRTUAL_ENV" --python /usr/bin/python3 \
 && uv pip install --python "$VIRTUAL_ENV/bin/python" \
    --no-index --find-links=/opt/wheels \
    --require-hashes -r /tmp/requirements.lock.txt \
 && uv pip check --python "$VIRTUAL_ENV/bin/python" \
 && rm -rf /opt/wheels /tmp/requirements.lock.txt
