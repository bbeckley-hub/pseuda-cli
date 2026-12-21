# PSEUDA-CLI

**Command-line access to the PSEUDA *Pseudomonas aeruginosa* genomic surveillance database.**

[![PyPI](https://img.shields.io/pypi/v/pseuda-cli.svg)](https://pypi.org/project/pseuda-cli/)
[![Docker Hub](https://img.shields.io/docker/v/bbeckleyhub/pseuda-cli?label=Docker%20Hub&logo=docker)](https://hub.docker.com/r/bbeckleyhub/pseuda-cli)
[![Data release](https://img.shields.io/badge/data%20release-v1.0.0-blue)](https://github.com/bbeckley-hub/argus-data/releases/tag/pseuda-data-v1.0.0)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

PSEUDA-CLI queries a master table of **59,409** *Pseudomonas aeruginosa* genomes with **43 fields** per genome: Pasteur MLST sequence types, PAst O serotypes, geographic metadata (country, region, continent), clinical super-groups (ICU vs other wards, environmental, lab), isolation source, host, year, sequencing platform, CheckM and BUSCO quality, plus AMR, virulence and plasmid genes joined by accession at query time, directly from your terminal. It exports accession lists, BioSample and BioProject identifiers for direct integration with NCBI `datasets`.

PSEUDA stands for **P**seudomonas **a**eruginosa **U**nified **D**atabase for **A**nalysis. The dataset ships bundled inside every distribution (data release v1.0.0; 6 files, 4.8 MB, gz-compressed). After installation, queries run locally with no downloads, no API keys, and no network access.

---

## Two ways to access PSEUDA

| Resource | Package | When to use |
|---|---|---|
| [pseuda-db.org](https://pseuda-db.org/) | Web interface | Interactive exploration, one-off queries, verifying a serotype |
| **PSEUDA-CLI** (this package) | `pip install pseuda-cli` | Repeated queries, scripted pipelines, offline work, pinned data versions |

Both read the same data and return the same numbers. Pick the tool that matches your workflow.

---

## What's in v0.1.0

- **The full PSEUDA dataset bundled** - 59,409 genomes, 43 columns, gz-compressed, shipped in the wheel and the Docker image; queries run offline
- **Boolean query layer** - comma = OR within one flag, AND across flags, and a `--not-*` exclusion twin for every filter field
- **Pseudomonas typing** - Pasteur MLST ST (14,828 genomes typed, 1,482 unique STs) and PAst O serotype (14,902 serotyped) in data v1.0.0; `--st` + `--serotype` combine with AND for combo queries (ST235 + O11 = 876)
- **`--crab` acquired-carbapenemase filter** - IMP, VIM, NDM, KPC, GES and OXA-48-like; intrinsic blaOXA-50 and blaOXA-1018 are excluded (see the gene content section for a scope note on GES)
- **`pseuda init`** - installs or refreshes the data bundle from the [argus-data](https://github.com/bbeckley-hub/argus-data) releases, SHA256-verified, with offline `-f/--from-file` installs
- **94-check self-test suite** - every golden count recomputed from the local data, 9 sections (tests/pseuda_selftest.sh)

Full changelog: [CHANGELOG.md](CHANGELOG.md)

---

## Installation

Choose whichever fits your workflow. All methods deliver the same CLI and the same bundled data.

### pip

```bash
pip install pseuda-cli
```

### uv (fastest)

```bash
uv tool install pseuda-cli
```

### pipx (isolated environment)

```bash
pipx install pseuda-cli
```

### Docker

```bash
docker pull bbeckleyhub/pseuda-cli:latest
docker run --rm bbeckleyhub/pseuda-cli:latest --version
```

Verify the installation:

```bash
pseuda --version
# PSEUDA-CLI v0.1.0 - University of Ghana Medical School, Accra, Ghana
#  Data version: 1.0.0  (59,409 genomes)

pseuda --st 235 --count
# Expected: 884
```

---

## Quick Start

The most common workflow is **filter, export, download**:

```bash
# 1. Filter
pseuda --crab --continent Europe --count

# 2. Export accessions
pseuda --crab --continent Europe -o crab_europe.txt

# 3. Download assemblies from NCBI
datasets download genome accession --inputfile crab_europe.txt --filename crab_europe.zip
```

BioSample and BioProject lists for the same selection come out with one flag:

```bash
pseuda --crab --continent Europe --format biosample,bioproject -o crab_europe
# writes crab_europe_biosamples.txt and crab_europe_bioprojects.txt
```

---

## Core Usage

### Typing flags

| Flag | Description | Example |
|---|---|---|
| `--st` | MLST Pasteur sequence type | `--st 235` or `--st ST235` |
| `--serotype` | PAst O serotype | `--serotype O11` or `--serotype 11` |
| `--has-st` | Only genomes with a Pasteur ST assigned | `--has-st` |
| `--has-serotype` | Only genomes with a PAst O serotype assigned | `--has-serotype` |

ST and serotype values accept prefix and case variants (`235`, `ST235`, `o11`, `11` all resolve). Species typing in PSEUDA is the combination: `--st 235 --serotype O11` is the combo query (876 genomes in data v1.0.0).

### Epidemiological metadata

| Flag | Description | Example |
|---|---|---|
| `--country` | Country of origin | `--country Brazil` |
| `--continent` | Continent | `--continent Europe` |
| `--region` | Region or sub-country location | `--region "Hyogo prefecture"` |
| `--source` | Isolation source | `--source blood` |
| `--host` | Host species | `--host "Homo sapiens"` |
| `--year` | Collection year or range | `--year 2019` or `--year 2015-2023` |
| `--super-group` | Super-group label | `--super-group ICU` |
| `--platform` | Sequencing platform | `--platform Illumina` |

### Gene content

| Flag | Description | Example |
|---|---|---|
| `--amr` | AMR gene(s), comma-separated | `--amr blaVIM` |
| `--vir` | Virulence gene(s), comma-separated | `--vir exoS` |
| `--plasmid` | Plasmid replicon(s), comma-separated | `--plasmid IncP1` |
| `--any` | Match ANY of the given genes (default is ALL) | `--amr blaVIM,blaIMP --any` |
| `--crab` | Carbapenemase-producing: carries any acquired carbapenemase (IMP, VIM, NDM, KPC, GES, OXA-48-like) | `--crab` |

Gene names are matched against the static gene-annotation tables shipped with the data release (AMR, VFDB, PlasmidFinder). Unknown genes are a loud error, not a silent zero.

**Scope note on `--crab`:** the pattern set includes GES alleles. A small number of GES variants are not carbapenemases, so `--crab` may include rare isolates carrying non-carbapenemase GES alleles; this is by design and keeps the filter a single reproducible regex pass. Intrinsic blaOXA-50 and blaOXA-1018 are excluded.

### Quality filters

| Flag | Description |
|---|---|
| `--complete-only` | Only complete genomes (assembly_level == 'Complete Genome') |
| `--min-completeness N` | Minimum CheckM completeness (genomes without CheckM are excluded) |
| `--max-contamination N` | Maximum CheckM contamination (genomes without CheckM are excluded) |

### Boolean logic

Filters combine with **AND**. A comma inside one flag means **OR**:

```bash
pseuda --st 235,ST253 --count     # 1,332 (ST235 884 + ST253 448)
```

Every filter has a `--not-` twin that drops genomes matching ANY listed value:

```bash
pseuda --st 235 --not-amr blaNDM --count
pseuda --crab --not-continent Europe --count
pseuda --not-st 235 --count     # 58,525 (total minus ST235)
```

The identities hold by construction and the suite recomputes them on your machine: `X + not-X = total`, and `--crab` + `--not-crab` is always 0.

### Output formats

| Format | Extension | Feeds into |
|---|---|---|
| `accession` | `.txt` | NCBI `datasets download genome accession` |
| `biosample` | `_biosamples.txt` | Metadata lookups, `fastq-dl --group-by-sample` |
| `bioproject` | `_bioprojects.txt` | Study-level bulk downloads |
| `tsv` | `.tsv` | Excel, R, pandas |
| `csv` | `.csv` | Collaborators, spreadsheets |
| `json` | `.json` | Web apps, `jq`, archival |

Request multiple formats in one command:

```bash
pseuda --st 235 --format tsv,accession,biosample -o st235
# writes st235.tsv, st235.txt, st235_biosamples.txt
```

### Output options

| Flag | Description | Default |
|---|---|---|
| `--count` | Print only the number of matching genomes | Off |
| `--format`, `-f` | Output format(s), comma-separated | `accession` |
| `--output`, `-o` | Output base path (extension added per format) | `stdout` |
| `--quiet`, `-q` | Suppress banner and footer (useful for scripts) | Off |
| `--debug` | Show row counts after each filter | Off |

---

## Updating the data

The CLI and the data are versioned independently. The wheel bundles a snapshot at build time; `pseuda init` upgrades the data without touching the code. Data releases are published in the dedicated [argus-data](https://github.com/bbeckley-hub/argus-data) repository under the tag prefix `pseuda-data-` (currently `pseuda-data-v1.0.0`), each carrying the bundle zip and a SHA256 checksum sidecar.

```bash
# Install the latest data release
pseuda init

# Pin a specific data version for reproducibility
pseuda init -v 1.0.0

# Install from a local zip (offline, air-gapped HPC) - requires the .sha256 sidecar
pseuda init -f pseuda-data.zip

# Explicitly install unverified (not recommended); a checksum mismatch is always fatal
pseuda init -f pseuda-data.zip --allow-unverified

# Install to a custom location / force overwrite
pseuda init -o /shared/pseuda_data
pseuda init --force
```

`pseuda init` verifies the SHA256 checksum of every download and writes a `DATA_VERSION` file; `pseuda --version` reports the active data release.

### Where the data lives

The CLI searches the following locations in priority order (highest wins):

| Priority | Location | Use case |
|---|---|---|
| 1 | `--data-dir <path>` | Per-command override |
| 2 | `$PSEUDA_DATA_DIR` | Docker volumes, HPC scratch, shared cluster installs |
| 3 | `~/.pseuda/data` | Default user install (created by `pseuda init`) |
| 4 | `~/.local/share/pseuda` | Alternative user install |
| 5 | `./data` | Development checkouts |
| 6 | `sys.prefix/share/pseuda/data` | Bundled inside pip/Docker |

### Reproducible queries with config files

For recurring surveillance tasks, save your query as a JSON file:

```json
{
  "st": "235",
  "serotype": "O11",
  "count": true
}
```

Run it with `pseuda --config query.json`. Any command-line flag overrides the corresponding config value, so you can reuse a config with a one-off change (`pseuda --config query.json --continent Europe`). Unknown config keys warn and the query runs.

---

## Examples Gallery

All counts are for data release v1.0.0.

### The dominant high-risk clone

```bash
pseuda --st 235 --count                       # 884
pseuda --st 235 --serotype O11 --count        # 876 (ST235-O11 combo)
pseuda --st 235 -o st235.txt
```

### Carbapenem resistance

```bash
pseuda --crab --count                         # 6,280
pseuda --crab --continent Europe --count      # 1,938
pseuda --amr blaVIM --count
```

### Serotypes

```bash
pseuda --serotype O6 --count                  # 4,093 (most common)
pseuda --serotype O11 --count                 # 2,795
pseuda --list serotype
```

### Virulence and plasmids

```bash
pseuda --vir exoS --count                     # 10,933
pseuda --plasmid IncP1 --count                # 12
```

### Geography

```bash
pseuda --continent Europe --count             # 12,532
pseuda --super-group ICU --count
pseuda --list country
```

### Debugging a query that returns zero

```bash
pseuda --st 235 --serotype O6 --debug --count
```

The `--debug` output prints the row count after each filter, so you can see exactly where a query collapsed. Run `pseuda --examples` for the full gallery inside your terminal.

---
## Docker Usage

The Docker image bundles the full dataset and a data-aware entrypoint.

```bash
# Count genomes (zero setup, uses bundled data)
docker run --rm bbeckleyhub/pseuda-cli:0.1.0 --st 235 --count
# 884

# Export to the host directory
docker run --rm -v "$PWD:/work" bbeckleyhub/pseuda-cli:0.1.0 \
    --crab --continent Europe -o crab_europe
```

### Persistent data with a volume

Use a volume to persist `pseuda init` updates across container restarts:

```bash
# First run: the entrypoint seeds /data from the bundled dataset
docker run --rm -v pseuda_data:/data bbeckleyhub/pseuda-cli:0.1.0 --st 235 --count

# Update the data in the same volume
docker run --rm -v pseuda_data:/data bbeckleyhub/pseuda-cli:0.1.0 init --force

# Subsequent runs use the updated data
docker run --rm -v pseuda_data:/data bbeckleyhub/pseuda-cli:0.1.0 --version
```

The entrypoint automatically sets `PSEUDA_DATA_DIR=/data` when a volume is mounted, so all queries and updates use the persistent location. Full Docker Hub README: https://hub.docker.com/r/bbeckleyhub/pseuda-cli

---

## HPC Deployment

For clusters where users share a data directory, install once and export the path:

```bash
# Admin: install to shared scratch (once)
mkdir -p /scratch/pseuda
PSEUDA_DATA_DIR=/scratch/pseuda pseuda init
chmod -R a+r /scratch/pseuda

# Users: point at the shared copy
export PSEUDA_DATA_DIR=/scratch/pseuda
pseuda --crab --count
```

---

## Data Requirements (Development)

If you clone the repository and install in editable mode (`pip install -e .`), the CLI reads from `./data/`. The distributed package bundles the data under `share/pseuda/data/`. The versioned data bundle itself is published in the [argus-data](https://github.com/bbeckley-hub/argus-data) repository, not in this code repository.

```
data/
├── DATA_VERSION                 # Release tag (e.g., 1.0.0)
├── master/
│   ├── pseuda_all.tsv.gz        # Master TSV (all typing + metadata)
│   └── pseuda_manifest.json     # Build manifest (rows, columns, checksums)
├── gene_annotations/
│   ├── amr_all.tsv.gz           # 84,836 AMR gene rows
│   ├── vir_all.tsv.gz           # 528,643 virulence gene rows
│   └── plasmid_all.tsv.gz       # 1,449 plasmid replicon rows
├── mlst/
│   └── mlst_all.tsv             # Build input (15,803 genomes)
├── past/
│   └── past_all.tsv             # Build input (15,803 genomes)
└── metadata/
    └── metadata.tsv             # Build input (59,404 genomes)
```

To rebuild the master TSV from the input tables: `python3 scripts/build_master_tsv.py`

## Testing

```bash
bash tests/pseuda_selftest.sh    # 94 checks in 9 sections, recomputes every golden count
```

The suite pins golden counts to the shipped data release and covers version and UI, golden counts, Boolean identities, all `--list` fields, loud failures and exit codes, export formats, `--config`, `--debug`, and `pseuda init` (from-file install with checksum verification, tampered sidecar refusal, missing sidecar refusal, already-installed detection).

## Built-in Commands

| Command | Purpose |
|---|---|
| `pseuda --examples` | Full gallery of example queries |
| `pseuda --about` | Author, affiliation, citations, and links |
| `pseuda --version` | CLI version and data version |
| `pseuda --help` | Full flag reference |
| `pseuda --list FIELD` | List unique values for any filter field |
| `pseuda init` | Install or refresh the data bundle |

## Citation

If you use PSEUDA-CLI or the PSEUDA dataset in your research, please cite:

- The PSEUDA data release: [pseuda-data-v1.0.0](https://github.com/bbeckley-hub/argus-data/releases/tag/pseuda-data-v1.0.0), bundle SHA256 `b77a7927f7be10b0b1cb14e8ebc0231f3c45cab93a0d00169def98e9bb722265`, master table SHA256 `fecfa7362c4633e34d6d0cf1e0577722fdae6e0740e4cd92b8807dfe927f575a`.

## Part of ARGUS

PSEUDA-CLI is part of the ARGUS initiative, a family of open genomic surveillance tools covering the WHO priority ESKAPE pathogens.

- ARGUS umbrella: https://argus-db.org/
- PSEUDA web resource: https://pseuda-db.org/
- Data releases: https://github.com/bbeckley-hub/argus-data (tag prefix `pseuda-data-`)
- Sibling CLI for *A. baumannii*: https://github.com/bbeckley-hub/abyss-cli
- Sibling CLI for *S. aureus*: https://github.com/bbeckley-hub/saurus-cli

## Contributing

Bug reports and feature requests: https://github.com/bbeckley-hub/pseuda-cli/issues

## License

MIT License. See [LICENSE](LICENSE) for details.

---

**Author**: Brown Beckley, University of Ghana Medical School, Accra, Ghana. ORCID [0009-0005-5414-1305](https://orcid.org/0009-0005-5414-1305). Independent, not funded.

