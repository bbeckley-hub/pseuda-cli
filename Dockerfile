# syntax=docker/dockerfile:1

# ============================================================
# Stage 1 - build the wheel (with bundled data)
# ============================================================
FROM python:3.12-slim AS builder

WORKDIR /build
COPY pyproject.toml MANIFEST.in LICENSE README.md pseuda_cli.py ./
COPY data ./data

RUN test -f data/master/pseuda_all.tsv.gz && \
    test -f data/DATA_VERSION || \
    (echo "ERROR: data files missing from build context. Check .dockerignore." && \
     ls -la data/ && exit 1)

RUN pip install --no-cache-dir build && \
    python -m build --wheel && \
    python -c "import glob, zipfile, sys; \
w = glob.glob('dist/*.whl')[0]; \
f = zipfile.ZipFile(w); \
names = [x for x in f.namelist() if 'share/pseuda/data' in x]; \
bad = [x for x in names if x.endswith(('.tsv', '.txt'))]; \
print(f'Data files in wheel: {len(names)}, plain data files: {bad}'); \
sys.exit(0 if (len(names) == 13 and not bad) else 1)"

# ============================================================
# Stage 2 - runtime
# ============================================================
FROM python:3.12-slim

LABEL org.opencontainers.image.title="pseuda-cli" \
      org.opencontainers.image.description="Command-line interface for querying the PSEUDA Pseudomonas aeruginosa genomic surveillance database (data bundled)" \
      org.opencontainers.image.authors="Brown Beckley <brownbeckley94@gmail.com>" \
      org.opencontainers.image.source="https://github.com/bbeckley-hub/pseuda-cli" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="0.2.0" \
      org.opencontainers.image.documentation="https://pseuda-db.org"

RUN apt-get update && \
    apt-get install -y --no-install-recommends unzip && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

COPY --from=builder /build/dist/*.whl /tmp/
RUN ls -lh /tmp/*.whl && \
    unzip -l /tmp/*.whl | grep -c "share/pseuda/data" && \
    pip install --no-cache-dir /tmp/*.whl && rm -f /tmp/*.whl

RUN test -d /usr/local/share/pseuda/data/master && \
    test -d /usr/local/share/pseuda/data/gene_annotations && \
    test -f /usr/local/share/pseuda/data/DATA_VERSION || \
    (echo "Data bundle incomplete - check pyproject.toml data-files entries" && exit 1)

RUN test -z "$(find /usr/local/share/pseuda/data -name '*.tsv' -o -name '*.txt')" || \
    (echo "GZ-ONLY VIOLATION: plain data file found in bundled data" && \
     find /usr/local/share/pseuda/data -name '*.tsv' -o -name '*.txt' && exit 1)



RUN pseuda --version | grep -q "Data version: 1.2.0" && \
    pseuda --st 235 --count --quiet | grep -Eq '^[0-9,]+$' && \
    pseuda --crab --count --quiet | grep -Eq '^[0-9,]+$'

COPY entrypoint.sh /usr/local/bin/pseuda-entrypoint
RUN chmod +x /usr/local/bin/pseuda-entrypoint

WORKDIR /work
ENTRYPOINT ["pseuda-entrypoint"]
CMD ["--version"]
