# PSEUDA-CLI

**Command-line access to the PSEUDA *Pseudomonas aeruginosa* genomic surveillance database.**

[![PyPI](https://img.shields.io/pypi/v/pseuda-cli.svg)](https://pypi.org/project/pseuda-cli/)
[![PyPI Downloads](https://img.shields.io/pypi/dm/pseuda-cli.svg)](https://pypi.org/project/pseuda-cli/)
[![Docker Hub](https://img.shields.io/docker/v/bbeckleyhub/pseuda-cli?label=Docker%20Hub&logo=docker)](https://hub.docker.com/r/bbeckleyhub/pseuda-cli)
[![Docker Pulls](https://img.shields.io/docker/pulls/bbeckleyhub/pseuda-cli?label=docker%20pulls&logo=docker)](https://hub.docker.com/r/bbeckleyhub/pseuda-cli)
[![Docker Image Size](https://img.shields.io/docker/image-size/bbeckleyhub/pseuda-cli/latest?label=image%20size&logo=docker)](https://hub.docker.com/r/bbeckleyhub/pseuda-cli)
[![Data release](https://img.shields.io/badge/data%20release-v1.2.0-blue)](https://github.com/bbeckley-hub/argus-data/releases/tag/pseuda-data-v1.2.0)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

PSEUDA-CLI queries a master table of **59,409** *Pseudomonas aeruginosa* genomes with **46 fields** per genome: Pasteur MLST sequence types, PAst O serotypes, geographic metadata, clinical super-groups, isolation source, host, year, sequencing platform, assembly quality, and SRA raw-read identifiers. AMR, virulence, and plasmid genes are joined by accession at query time.

It exports accession lists, BioSample and BioProject identifiers, and SRA run accessions for direct integration with NCBI tools.

PSEUDA stands for **P**seudomonas **a**eruginosa **U**nified **D**atabase for **A**nalysis. The dataset ships bundled inside every distribution using data release **v1.2.0**. After installation, queries run locally with no downloads, no API keys, and no network access.

---

## Two ways to access PSEUDA

| Resource | Package | When to use |
|---|---|---|
| [pseuda-db.org](https://pseuda-db.org/) | Web interface | Interactive exploration and one-off queries |
| **PSEUDA-CLI** (this package) | `pip install pseuda-cli` | Repeated queries, scripted pipelines, offline work, and pinned data versions |

Both read the same data and return the same numbers. Pick the tool that matches your workflow.

---

## What's in v0.2.0

- **The full PSEUDA dataset bundled** — 59,409 genomes, 46 columns, data release v1.2.0, gz-compressed tables shipped in the wheel and Docker image; queries run offline
- **SRA raw-read support** — new `sra_run`, `sra_experiment`, and `sra_sample` fields, `--has-sra` filtering, and `--format sra` exports
- **Multi-format output** — export TSV, CSV, JSON, accessions, BioSamples, BioProjects, and SRA runs in one command
- **Boolean query layer** — comma = OR within one flag, AND across flags, and `--not-*` exclusion twins for typing, metadata, and gene filters
- **Pseudomonas typing** — Pasteur MLST ST and PAst O serotype; `--st` + `--serotype` combine with AND for combo queries
- **`--crab` acquired-carbapenemase filter** — IMP, VIM, NDM, KPC, GES, and OXA-48-like; intrinsic blaOXA-50 and blaOXA-1018 are excluded
- **`pseuda init`** — installs or refreshes the data bundle from the [argus-data](https://github.com/bbeckley-hub/argus-data) releases, SHA256-verified, with offline `-f/--from-file` installs
- **Self-test suite** — `tests/pseuda_selftest.sh`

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
# PSEUDA-CLI v0.2.0 - University of Ghana Medical School, Accra, Ghana
#  Data version: 1.2.0  (59,409 genomes)

pseuda --st 235 --count
# Expected: 3,674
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

BioSample, BioProject, and SRA run lists for the same selection come out with format flags:

```bash
pseuda --crab --continent Europe --format biosample,bioproject,sra -o crab_europe
# writes crab_europe_biosamples.txt
# writes crab_europe_bioprojects.txt
# writes crab_europe_sra_runs.txt
```

Empty list files are skipped when the selection has no matching identifiers.

---

## Core Usage

### Typing flags

| Flag | Description | Example |
|---|---|---|
| `--st` | MLST Pasteur sequence type | `--st 235` or `--st ST235` |
| `--serotype` | PAst O serotype | `--serotype O11` or `--serotype 11` |
| `--has-st` | Only genomes with a Pasteur ST assigned | `--has-st` |
| `--has-serotype` | Only genomes with a PAst O serotype assigned | `--has-serotype` |

ST and serotype values accept prefix and case variants (`235`, `ST235`, `o11`, `11` all resolve). Species typing in PSEUDA is the combination: `--st 235 --serotype O11` is the combo query.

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
| `--crab` | Carries any acquired carbapenemase | `--crab` |

Gene names are matched against the static gene-annotation tables shipped with the data release. Unknown genes are a loud error, not a silent zero.

**Scope note on `--crab`:** the pattern set includes GES alleles. A small number of GES variants are not carbapenemases, so `--crab` may include rare isolates carrying non-carbapenemase GES alleles. Intrinsic blaOXA-50 and blaOXA-1018 are excluded.

### Quality filters

| Flag | Description | Example |
|---|---|---|
| `--complete-only` | Only complete genomes (`assembly_level == 'Complete Genome'`) | `--complete-only` |
| `--min-completeness N` | Minimum CheckM completeness; genomes without CheckM are excluded | `--min-completeness 95` |
| `--max-contamination N` | Maximum CheckM contamination; genomes without CheckM are excluded | `--max-contamination 2` |
| `--has-sra` | Only genomes with retrievable SRA raw reads | `--has-sra` |

`--has-sra` requires a master table containing the `sra_run` column, as provided by data release v1.2.0.

### Boolean logic

Filters combine with **AND**. A comma inside one flag means **OR**:

```bash
pseuda --st 235,ST253 --count
# 5,524 (ST235: 3,674 + ST253: 1,850)
```

Typing, metadata, and gene filters have a `--not-` twin that drops genomes matching ANY listed value:

```bash
pseuda --st 235 --not-amr blaNDM --count
pseuda --crab --not-continent Europe --count
pseuda --not-st 235 --count
pseuda --crab --not-crab --count
```

The last command always returns zero because it selects carbapenemase carriers and then excludes them.

### Output formats

| Format | Extension | Feeds into |
|---|---|---|
| `accession` | `.txt` | NCBI `datasets download genome accession` |
| `biosample` | `_biosamples.txt` | Metadata lookups and sample-level downloads |
| `bioproject` | `_bioprojects.txt` | Study-level bulk downloads |
| `sra` | `_sra_runs.txt` | NCBI SRA Toolkit and raw-read downloads |
| `tsv` | `.tsv` | Excel, R, pandas |
| `csv` | `.csv` | Collaborators and spreadsheets |
| `json` | `.json` | Web apps, `jq`, and archival |

Request multiple formats in one command:

```bash
pseuda --st 235 --format tsv,accession,sra,biosample,bioproject -o st235
# writes st235.tsv
# writes st235.txt
# writes st235_sra_runs.txt
# writes st235_biosamples.txt
# writes st235_bioprojects.txt
```

SRA, BioSample, and BioProject lists are sorted and deduplicated.

### Output options

| Flag | Description | Default |
|---|---|---|
| `--count` | Print only the number of matching genomes | Off |
| `--format`, `-f` | Output format(s), comma-separated | `accession` |
| `--output`, `-o` | Output base path; extension added per format | `stdout` |
| `--quiet`, `-q` | Suppress banner and footer | Off |
| `--debug` | Show row counts after each filter | Off |

Multiple formats require `--output`; writing several formats to stdout is rejected.

---

## Updating the data

The CLI and the data are versioned independently. The wheel bundles a snapshot at build time; `pseuda init` upgrades the data without touching the code. Data releases are published in the dedicated [argus-data](https://github.com/bbeckley-hub/argus-data) repository under the tag prefix `pseuda-data-` (currently `pseuda-data-v1.2.0`), each carrying the bundle zip and a SHA256 checksum sidecar.

```bash
# Install the latest data release
pseuda init

# Pin a specific data version for reproducibility
pseuda init -v 1.2.0

# Install from a local zip (offline, air-gapped HPC)
# Requires the .sha256 sidecar
pseuda init -f pseuda-data.zip

# Explicitly install without verification when no sidecar is available
# Not recommended; a checksum mismatch is always fatal
pseuda init -f pseuda-data.zip --allow-unverified

# Install to a custom location
pseuda init -o /shared/pseuda_data

# Overwrite an existing installation
pseuda init --force
```

`pseuda init` verifies the SHA256 checksum of every download and writes a `DATA_VERSION` file; `pseuda --version` reports the active data release.

### Where the data lives

The CLI searches the following locations in priority order, highest first:

| Priority | Location | Use case |
|---|---|---|
| 1 | `--data-dir <path>` | Per-command override |
| 2 | `$PSEUDA_DATA_DIR` | Docker volumes, HPC scratch, shared cluster installs |
| 3 | `~/.pseuda/data` | Default user install created by `pseuda init` |
| 4 | `~/.local/share/pseuda` | Alternative user install |
| 5 | `./data` | Development checkouts |
| 6 | `sys.prefix/share/pseuda/data` | Bundled inside pip and Docker |

### Reproducible queries with config files

For recurring surveillance tasks, save your query as a JSON file:

```json
{
  "st": ["235", "ST253"],
  "has-sra": true,
  "format": ["tsv", "accession", "sra", "biosample", "bioproject"],
  "output": "st_results"
}
```

Run it with:

```bash
pseuda --config query.json
```

List values are accepted for filter and format fields. Config values are applied after command-line parsing, and unknown config keys produce a warning.

---

## Examples Gallery

Counts shown below are for data release v1.2.0.

### High-risk clones

```bash
pseuda --st 235 --count                # 3,674
pseuda --st 235,ST253 --count          # 5,524
pseuda --st 235 --serotype O11 --count
pseuda --st 235 -o st235.txt
```

### Carbapenem resistance

```bash
pseuda --crab --count
pseuda --crab --continent Europe --count
pseuda --amr blaVIM --count
pseuda --amr blaVIM,blaIMP --any --count
```

### Serotypes

```bash
pseuda --serotype O6 --count           # 13,346
pseuda --serotype O11 --count          # 13,148
pseuda --list serotype
```

### Virulence and plasmids

```bash
pseuda --vir exoS --count
pseuda --plasmid IncP1 --count
```

### Geography

```bash
pseuda --continent Europe --count      # 12,532
pseuda --super-group ICU --count
pseuda --country Brazil --source blood --count
pseuda --list country
```

### SRA raw reads

```bash
pseuda --has-sra --count
pseuda --st 235 --format sra -o st235
pseuda --st 235 --format biosample -o st235
pseuda --st 235 --format bioproject -o st235
pseuda --st 235 --format tsv,accession,sra,biosample,bioproject -o st235_results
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
# Count genomes with zero setup, using bundled data
docker run --rm bbeckleyhub/pseuda-cli:0.2.0 --st 235 --count
# 3,674

# Export to the host directory
docker run --rm -v "$PWD:/work" bbeckleyhub/pseuda-cli:0.2.0 \
    --crab --continent Europe -o crab_europe
```

### Persistent data with a volume

Use a volume to persist `pseuda init` updates across container restarts:

```bash
# First run: the entrypoint seeds /data from the bundled dataset
docker run --rm -v pseuda_data:/data bbeckleyhub/pseuda-cli:0.2.0 --st 235 --count

# Update the data in the same volume
docker run --rm -v pseuda_data:/data bbeckleyhub/pseuda-cli:0.2.0 init --force

# Subsequent runs use the updated data
docker run --rm -v pseuda_data:/data bbeckleyhub/pseuda-cli:0.2.0 --version
```

The entrypoint automatically sets `PSEUDA_DATA_DIR=/data` when a volume is mounted, so queries and updates use the persistent location.

Full Docker Hub README: https://hub.docker.com/r/bbeckleyhub/pseuda-cli

---

## HPC Deployment

For clusters where users share a data directory, install once and export the path:

```bash
# Admin: install to shared scratch
mkdir -p /scratch/pseuda
PSEUDA_DATA_DIR=/scratch/pseuda pseuda init
chmod -R a+r /scratch/pseuda

# Users: point at the shared copy
export PSEUDA_DATA_DIR=/scratch/pseuda
pseuda --crab --count
```

---

## Data Requirements (Development)

If you clone the repository and install in editable mode (`pip install -e .`), the CLI can read from `./data/`. Distributed packages bundle the data under `share/pseuda/data/`.

The versioned data bundle is published in the [argus-data](https://github.com/bbeckley-hub/argus-data) repository, not in this code repository. The v1.2.0 release contains 13 files:

```text
data/
├── DATA_VERSION
├── accessions/
│   └── accessions.txt.gz
├── metadata/
│   └── metadata.tsv.gz          # includes sra_run, sra_experiment, sra_sample
├── mlst/
│   └── mlst_all.tsv.gz
├── past/
│   └── past_all.tsv.gz
├── master/
│   ├── pseuda_all.tsv.gz        # 59,409 rows × 46 columns
│   └── pseuda_manifest.json
└── gene_annotations/
    ├── amr_all.tsv.gz
    ├── amr_gene_freq.tsv.gz
    ├── vir_all.tsv.gz
    ├── vir_gene_freq.tsv.gz
    ├── plasmid_all.tsv.gz
    └── plasmid_gene_freq.tsv.gz
```

Development checkouts may also contain plain TSV build inputs. Published distributions contain the gz-compressed release files, not the raw build inputs.

To rebuild the master TSV from the input tables:

```bash
python3 scripts/build_master_tsv.py
```

To rebuild the release bundle:

```bash
python3 scripts/build_data_bundle.py
```

---

## Testing

```bash
bash tests/pseuda_selftest.sh
```

The suite covers version and UI, golden counts, Boolean identities, `--list` fields, failure modes and exit codes, export formats, config files, debug output, and `pseuda init` checksum handling. Golden counts are pinned to the shipped data release.

---

## Built-in Commands

| Command | Purpose |
|---|---|
| `pseuda --examples` | Full gallery of example queries |
| `pseuda --about` | Author, affiliation, citations, and links |
| `pseuda --version` | CLI version and data version |
| `pseuda --help` | Full flag reference |
| `pseuda --list FIELD` | List unique values for a supported master-table field |
| `pseuda init` | Install or refresh the data bundle |
| `pseuda init --help` | Data installation options |

Supported `--list` fields are `st`, `serotype`, `mlst_status`, `country`, `continent`, `region`, `source`, `host`, `super_group`, `year`, `platform`, `assembly_level`, and `refseq_category`.

---

## Citation

If you use PSEUDA-CLI or the PSEUDA dataset in your research, please cite the PSEUDA data release:

- [pseuda-data-v1.2.0](https://github.com/bbeckley-hub/argus-data/releases/tag/pseuda-data-v1.2.0), bundle SHA256 `08bc611f551302f3880b365f29323fe8eda2deaf6e16e42fc6d0d6b38c70b281`.

## Part of ARGUS

PSEUDA-CLI is part of the ARGUS initiative, a family of open genomic surveillance tools covering the WHO priority ESKAPE pathogens.

- ARGUS umbrella: https://argus-db.org/
- PSEUDA web resource: https://pseuda-db.org/
- Data releases: https://github.com/bbeckley-hub/argus-data
- Sibling CLI for *A. baumannii*: https://github.com/bbeckley-hub/abyss-cli
- Sibling CLI for *S. aureus*: https://github.com/bbeckley-hub/saurus-cli

## Contributing

Bug reports and feature requests: https://github.com/bbeckley-hub/pseuda-cli/issues

## License

MIT License. See [LICENSE](LICENSE) for details.

---

**Author**: Brown Beckley, University of Ghana Medical School, Accra, Ghana.  
ORCID: [0009-0005-5414-1305](https://orcid.org/0009-0005-5414-1305). Independent, not funded.
