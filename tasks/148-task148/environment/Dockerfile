FROM ccw/hpc-pyscf:latest

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    DISABLE_AUTOUPDATER=1 \
    DISABLE_UPDATES=1 \
    VIRTUAL_ENV=/opt/organic-emitter-rate-constants \
    PATH="/opt/organic-emitter-rate-constants/bin:${PATH}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       bash ca-certificates curl git python3 python3-pip python3-venv \
       libgomp1 libstdc++6 poppler-utils \
    && rm -rf /var/lib/apt/lists/*

COPY assets/inputs/ /app/inputs/
WORKDIR /app

COPY AGENTS.md /app/AGENTS.md
