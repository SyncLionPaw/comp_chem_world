FROM comp-chem-world-base

WORKDIR /tmp/spainn

COPY assets/build/requirements.in assets/build/requirements.lock.txt /tmp/spainn/
COPY assets/build/sources/SPaiNN-461b414a.tar.gz /tmp/spainn/sources/SPaiNN-461b414a.tar.gz
COPY assets/build/wheels/schnetpack-2.0.4-py3-none-any.whl /tmp/spainn/wheels/schnetpack-2.0.4-py3-none-any.whl
COPY wheels/ /opt/wheels/
COPY assets/build/sources/antlr4-python3-runtime-4.9.3.tar.gz /opt/wheels/antlr4-python3-runtime-4.9.3.tar.gz

# The lock pins torch==2.6.0, whose PyPI x86_64 wheel is the CUDA build: it
# declares nvidia-*-cu12 and triton, none of which are in the offline
# wheelhouse, and importing it without them fails on libcudart.so.12. Install
# the CPU build of the same version from the PyTorch CPU index, then the rest
# of the lock offline with hashes.
ARG TORCH_CPU_INDEX=https://download.pytorch.org/whl/cpu

RUN uv venv /opt/case03-runtime \
 && python3 -c 'from pathlib import Path; p=Path("/tmp/spainn/requirements.lock.txt"); lines=p.read_text().splitlines(True); prefixes=("./sources/SPaiNN-","antlr4-python3-runtime==","torch=="); skip={"v":False}; out=[line for line in lines if not (skip.update(v=line.startswith(prefixes) or (skip["v"] and line[:1] in " \t#")) or skip["v"])]; p.with_name("wheels.lock").write_text("".join(out))' \
 && uv pip install --python /opt/case03-runtime/bin/python --no-cache --no-deps --no-index --find-links=/opt/wheels --only-binary=:all: --require-hashes -r /tmp/spainn/wheels.lock \
 && uv pip install --python /opt/case03-runtime/bin/python --no-cache torch==2.6.0 --index-url "${TORCH_CPU_INDEX}" \
 && echo "d28335c19b8f88bb604bfbde610aa2110c50b41ee48b11fd65b2d11f935a286d  /tmp/spainn/sources/SPaiNN-461b414a.tar.gz" | sha256sum -c - \
 && echo "f224469b4168294902bb1efa80a8bf7855f24c99aef99cbefc1bcd3cce77881b  /opt/wheels/antlr4-python3-runtime-4.9.3.tar.gz" | sha256sum -c - \
 && uv pip install --python /opt/case03-runtime/bin/python --no-cache --no-index --find-links=/opt/wheels --no-build-isolation --no-deps /tmp/spainn/sources/SPaiNN-461b414a.tar.gz /opt/wheels/antlr4-python3-runtime-4.9.3.tar.gz \
 && /opt/case03-runtime/bin/python -c 'import ase, h5py, numpy, scipy, schnetpack, spainn, torch, yaml; assert "+cpu" in torch.__version__, torch.__version__' \
 && rm -rf /opt/wheels /tmp/spainn

ENV PATH="/opt/case03-runtime/bin:${PATH}"
