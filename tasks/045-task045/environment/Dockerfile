FROM ccw/hpc-deepmd:latest

# Harbor Terminus requires terminal tools before the Agent phase begins.
RUN apt-get update && apt-get install -y --no-install-recommends tmux asciinema \
    && rm -rf /var/lib/apt/lists/*

ENV PATH="/opt/ccb-venv/bin:${PATH}"

WORKDIR /app
COPY AGENTS.md /app/AGENTS.md
COPY assets/inputs/ /app/inputs/
COPY assets/output-contract.json /app/output-contract.json
COPY assets/runtime-resource-endpoints.json /app/runtime-resource-endpoints.json
COPY assets/compute-budget.yaml /app/compute-budget.yaml
