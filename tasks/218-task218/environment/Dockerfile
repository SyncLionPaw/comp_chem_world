FROM ccw/hpc-constantph:latest

WORKDIR /app

COPY AGENTS.md /app/AGENTS.md
COPY assets/ /app/environment/assets/
COPY assets/runtime/ /app/tools/

RUN mkdir -p /app/environment \
 && test -x /usr/local/bin/claude \
 && ln -s /app/environment/assets /app/inputs

ENV PATH="/opt/cphmd-analysis/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    OMP_NUM_THREADS=1

COPY assets/output-contract.md /app/output-contract.md
