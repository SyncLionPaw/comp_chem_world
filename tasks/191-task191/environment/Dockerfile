FROM ccw/hpc-metals:latest

WORKDIR /app

COPY AGENTS.md /app/AGENTS.md
COPY assets/ /app/assets/

RUN mkdir -p /app/results \
 && rm -rf /app/assets/wheels /app/assets/requirements.lock.txt \
 && ln -s /app/assets/inputs /app/inputs \
 && /opt/suite29-science/bin/python -c "import numpy,scipy,ase,calorine,phonopy"

ENV PATH="/opt/suite29-science/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    OMP_NUM_THREADS=1
