FROM ccw/zeolite-nnp:latest
WORKDIR /app

COPY AGENTS.md /app/AGENTS.md

COPY assets/inputs/ /opt/zeolite-public/inputs/
COPY assets/public/ /opt/zeolite-public/public/
COPY assets/runtime/ /app/runtime/
RUN ln -s /opt/zeolite-public/inputs /app/inputs \
 && ln -s /opt/zeolite-public/public /app/public

ENV PATH="/opt/zeolite-science/bin:${PATH}" \
    MPLCONFIGDIR=/tmp/matplotlib \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONNOUSERSITE=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1
