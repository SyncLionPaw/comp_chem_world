FROM comp-chem-world-base
RUN apt-get update \
 && apt-get install -y --no-install-recommends tmux=3.4-1ubuntu0.2 asciinema=2.4.0-1 \
 && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/numpy25-science \
 && printf '%s\n' \
      'numpy==2.5.3 --hash=sha256:b7e18c623bb5c95acb3b3328861272816ba199fb531921c5d6d0b675f1fde9e3 --hash=sha256:76c2c1e6bfa5c84adc6434dfbf013aa92096a7985221762c8f11fedfd20fff58' \
    | /opt/numpy25-science/bin/python -m pip install --no-cache-dir --default-timeout=120 --retries=8 --only-binary=:all: --require-hashes -r /dev/stdin \
 && /opt/numpy25-science/bin/python -m pip check

ENV PATH="/opt/numpy25-science/bin:${PATH}"
WORKDIR /app
