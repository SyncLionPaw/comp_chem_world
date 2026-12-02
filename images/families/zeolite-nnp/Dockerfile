FROM ccw/zeolite-science:latest
WORKDIR /app

COPY assets/wheels/nnp/ /tmp/nnp-wheels/
COPY assets/wheels/nnp-requirements.lock.txt /tmp/nnp-requirements.lock.txt
RUN UV_PYTHON_INSTALL_DIR=/opt/uv-python uv python install 3.9.25 \
 && UV_PYTHON_INSTALL_DIR=/opt/uv-python uv venv --python 3.9.25 /opt/zeolite-nnp \
 && uv pip install --python /opt/zeolite-nnp/bin/python --no-index --find-links=/tmp/nnp-wheels --require-hashes -r /tmp/nnp-requirements.lock.txt \
 && /opt/zeolite-nnp/bin/python -c 'import sys,ase,numpy,scipy,torch,schnetpack,importlib.metadata; assert sys.version_info[:3]==(3,9,25) and ase.__version__=="3.22.1" and numpy.__version__=="1.21.5" and scipy.__version__=="1.10.1" and torch.__version__.split("+")[0]=="1.13.1" and importlib.metadata.version("schnetpack")=="1.0.1"'
