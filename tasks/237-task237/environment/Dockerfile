FROM ccw/hpc-soap:latest

WORKDIR /app

COPY AGENTS.md /app/AGENTS.md
COPY assets/ /app/environment/assets/
COPY assets/runtime/ /app/runtime/

RUN rm -rf /app/environment/assets/wheels /app/environment/assets/dependencies \
 && ln -s environment/assets /app/inputs

ENV PATH="/opt/science/bin:${PATH}" \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY assets/output-contract.md /app/output-contract.md
