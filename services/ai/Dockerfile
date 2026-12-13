FROM python:3.12-slim-trixie

RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-full.txt ./

# Install the CPU-only PyTorch build BEFORE requirements-full.txt.
#
# sentence-transformers pulls torch transitively, and the default PyPI
# wheel bundles the CUDA runtime (~2 GB of nvidia-* packages). This
# service only ever runs inference on CPU -- there is no GPU in the
# compose stack and app/retrieval/embeddings.py never selects a device --
# so those libraries are installed and then never loaded.
#
# Installing torch first from PyTorch's CPU index means the resolver for
# requirements-full.txt sees the requirement already satisfied and does
# not fall back to the CUDA wheel. The pin matches the version the test
# suite is validated against; if that wheel is unavailable for cp312,
# drop the "==" pin rather than switching back to the default index.
#
# This changes packaging only: same model, same embeddings, same index,
# same retrieval behaviour.
RUN pip install --no-cache-dir --upgrade pip setuptools \
 && pip install --no-cache-dir torch==2.13.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements-full.txt

COPY app ./app
RUN mkdir -p /cache/huggingface && chown 65532:65532 /cache/huggingface
USER 65532:65532

# Where the embedding model is cached. docker-compose.yml mounts a named
# volume here so recreating the container does not re-download it.
ENV HF_HOME=/cache/huggingface

EXPOSE 8000
# No access log: corpus search carries the citizen's text in its query
# string, and the API already records method, path and status.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
