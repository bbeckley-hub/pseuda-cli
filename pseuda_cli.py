#!/usr/bin/env python3
"""
pseuda_cli.py - Command-line interface for PSEUDA.

Query the PSEUDA *Pseudomonas aeruginosa* genomic surveillance database
from the terminal. The full dataset ships bundled with the package.

PSEUDA (Pseudomonas aeruginosa Unified Database for Analysis) is part of
the ARGUS initiative for ESKAPE pathogen surveillance.
"""

import argparse
import argparse
import gzip
import hashlib
import json
import os
import re
import signal
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Optional

import pandas as pd

if sys.platform != "win32" and hasattr(signal, "SIGPIPE"):
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)

__version__ = "0.2.0"
__author__ = "Brown Beckley"
__affiliation__ = "University of Ghana Medical School, Accra, Ghana"
__license__ = "MIT"


# ---------------------------------------------------------------------------
# Output format map
# ---------------------------------------------------------------------------

EXT_MAP = {
    "accession":  ".txt",
    "biosample":  "_biosamples.txt",
    "bioproject": "_bioprojects.txt",
    "sra":        "_sra_runs.txt",
    "tsv":        ".tsv",
    "csv":        ".csv",
    "json":       ".json",
}
VALID_FORMATS = set(EXT_MAP.keys())
SRA_FORMATS = {"sra", "biosample", "bioproject"}


# ---------------------------------------------------------------------------
# Color support
# ---------------------------------------------------------------------------

def _supports_color(stream):
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False


class _Palette:
    CODES = {
        "RESET": "\033[0m", "BOLD": "\033[1m", "DIM": "\033[2m",
        "ITALIC": "\033[3m", "UNDER": "\033[4m",
        "RED": "\033[91m", "GREEN": "\033[92m", "YELLOW": "\033[93m",
        "BLUE": "\033[94m", "MAGENTA": "\033[95m", "CYAN": "\033[96m",
        "WHITE": "\033[97m", "GOLD": "\033[33m", "GRAY": "\033[90m",
    }

    def __init__(self, enabled):
        self._on = enabled

    def __getattr__(self, name):
        return self.CODES.get(name, "") if self._on else ""


C = _Palette(_supports_color(sys.stderr))
CO = _Palette(_supports_color(sys.stdout))


# ---------------------------------------------------------------------------
# Banner
# ---------------------------------------------------------------------------

PSEUDA_ASCII = r"""
 ____  ____  _____ _   _ ____
|  _ \/ ___|| ____| | | |  _ \  / \
| |_) \___ \|  _| | | | | | | |/ _ \
|  __/ ___) | |___| |_| | |_| / ___ \
|_|   |____/|_____|\___/|____/_/   \_\
"""


def print_banner(quiet=False):
    """Print the PSEUDA banner to stderr (skipped in quiet mode)."""
    if quiet or not _supports_color(sys.stderr):
        return
    print(f"{C.GOLD}{C.BOLD}{PSEUDA_ASCII}{C.RESET}", file=sys.stderr)
    print(
        f"{C.CYAN}  Pseudomonas aeruginosa Unified Database for Analysis  ·  v{__version__}{C.RESET}",
        file=sys.stderr,
    )
    print(
        f"{C.DIM}  ARGUS initiative  ·  {__affiliation__}  ·  MIT License{C.RESET}",
        file=sys.stderr,
    )
    print("", file=sys.stderr)


# ---------------------------------------------------------------------------
# Data discovery
# ---------------------------------------------------------------------------

def _get_candidates(explicit: Optional[str] = None) -> list[Path]:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser().resolve())
    env = os.environ.get("PSEUDA_DATA_DIR")
    if env:
        candidates.append(Path(env).expanduser().resolve())
    candidates.extend([
        Path.home() / ".pseuda" / "data",
        Path.home() / ".local" / "share" / "pseuda",
        Path.cwd() / "data",
        Path(sys.prefix) / "share" / "pseuda" / "data",
    ])
    return candidates


def find_data_dir(explicit: Optional[str] = None) -> Optional[Path]:
    """Return the first candidate that contains a master table."""
    for c in _get_candidates(explicit):
        try:
            if (c / "master" / "pseuda_all.tsv").exists() or \
               (c / "master" / "pseuda_all.tsv.gz").exists():
                return c
        except (OSError, PermissionError):
            continue
    return None


def read_manifest(data_dir: Path) -> dict:
    """Load the release manifest if it exists."""
    p = data_dir / "master" / "pseuda_manifest.json"
    if not p.exists():
        return {}
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:
        return {}


def read_tsv(path: Path, **kwargs) -> pd.DataFrame:
    """Read a TSV, transparently handling gzip."""
    if not path.exists():
        gz = path.with_suffix(path.suffix + ".gz")
        if gz.exists():
            path = gz
        else:
            raise FileNotFoundError(f"Data file not found: {path}")
    if path.suffix == ".gz":
        return pd.read_csv(path, sep="\t", dtype=str, compression="gzip", **kwargs)
    return pd.read_csv(path, sep="\t", dtype=str, **kwargs)


def load_master(data_dir: Path) -> pd.DataFrame:
    """Load the master table."""
    return read_tsv(data_dir / "master" / "pseuda_all.tsv")


# ---------------------------------------------------------------------------
# Logging helpers
# ---------------------------------------------------------------------------

def log_loading(msg):   print(f"{C.CYAN}🔍  {msg}{C.RESET}", file=sys.stderr)
def log_found(n):       print(f"{C.GREEN}{C.BOLD}✨  Found {n:,} matching genomes{C.RESET}", file=sys.stderr)
def log_debug(msg):     print(f"{C.GRAY}    [debug] {msg}{C.RESET}", file=sys.stderr)
def log_error(msg):     print(f"{C.RED}{C.BOLD}❌  {msg}{C.RESET}", file=sys.stderr)
def log_warn(msg):      print(f"{C.YELLOW}⚠️   {msg}{C.RESET}", file=sys.stderr)
def log_info(msg):      print(f"{C.CYAN}ℹ️   {msg}{C.RESET}", file=sys.stderr)
def log_write(path, rows, fmt):
    print(f"{C.GREEN}💾{C.RESET}  {C.CYAN}{path}{C.RESET}  "
          f"{C.DIM}({rows:,} rows · {fmt.upper()}){C.RESET}", file=sys.stderr)


def debug_step(label, df, enabled):
    """Print a debug trace if --debug is enabled."""
    if enabled:
        log_debug(f"{label}: {len(df):,} rows")


def log_zero():
    print(f"{C.YELLOW}{C.BOLD}⚠️   Found 0 matching genomes{C.RESET}", file=sys.stderr)
    print(f"{C.GRAY}    💡  Try removing a filter, or run with "
          f"{C.BOLD}--debug{C.RESET}{C.GRAY} to see where the count drops.{C.RESET}",
          file=sys.stderr)


# ---------------------------------------------------------------------------
# Filter functions
# ---------------------------------------------------------------------------

def _norm_st(value: str) -> str:
    v = str(value).strip()
    if v.upper().startswith("ST"):
        v = v[2:]
    return v


def filter_st(df, value, debug=False):
    """Filter by Pasteur sequence type. Accepts 235 or ST235."""
    t = _norm_st(value)
    col = df["mlst_st"].fillna("").astype(str).str.strip()
    col_clean = col.str.replace(r"^[Ss][Tt]", "", regex=True)
    result = df[col_clean == t]
    debug_step(f"--st {t}", result, debug)
    return result


def filter_serotype(df, value, debug=False):
    """Filter by PAst O serotype. Accepts 6, O6, or o6."""
    v = str(value).strip().upper()
    if not v.startswith("O") or v.startswith("OX"):
        v = "O" + v
    result = df[df["past_o_serotype"].fillna("").str.upper().str.strip() == v]
    debug_step(f"--serotype {v}", result, debug)
    return result


def filter_country(df, value, debug=False):
    c = str(value).strip().lower()
    col_a = df["country"].fillna("").str.lower()
    col_b = df["country_raw"].fillna("").str.lower() if "country_raw" in df.columns else col_a
    result = df[col_a.str.contains(c, na=False, regex=False) | col_b.str.contains(c, na=False, regex=False)]
    debug_step(f"--country '{value}'", result, debug)
    return result


def filter_continent(df, value, debug=False):
    c = str(value).strip().lower()
    result = df[df["continent"].fillna("").str.lower().str.contains(c, na=False, regex=False)]
    debug_step(f"--continent '{value}'", result, debug)
    return result


def filter_region(df, value, debug=False):
    c = str(value).strip().lower()
    result = df[df["region"].fillna("").str.lower().str.contains(c, na=False, regex=False)]
    debug_step(f"--region '{value}'", result, debug)
    return result


def filter_super_group(df, value, debug=False):
    c = str(value).strip().lower()
    result = df[df["super_group"].fillna("").str.lower().str.contains(c, na=False, regex=False)]
    debug_step(f"--super-group '{value}'", result, debug)
    return result


def filter_source(df, value, debug=False):
    s = str(value).strip().lower()
    col_a = df["source"].fillna("").str.lower()
    col_b = df["source_raw"].fillna("").str.lower() if "source_raw" in df.columns else col_a
    result = df[col_a.str.contains(s, na=False, regex=False) | col_b.str.contains(s, na=False, regex=False)]
    debug_step(f"--source '{value}'", result, debug)
    return result


def filter_host(df, value, debug=False):
    h = str(value).strip()
    result = df[df["host"].fillna("").str.contains(h, case=False, na=False, regex=False)]
    debug_step(f"--host '{value}'", result, debug)
    return result


def filter_year(df, value, debug=False):
    yc = df["year"].fillna("").astype(str).str[:4]
    if "-" in str(value):
        a, b = str(value).split("-", 1)
        result = df[(yc >= a.strip()) & (yc <= b.strip())]
        debug_step(f"--year {a}-{b}", result, debug)
    else:
        result = df[yc == str(value).strip()]
        debug_step(f"--year {value}", result, debug)
    return result


def filter_platform(df, value, debug=False):
    p = str(value).strip().lower()
    result = df[df["platform"].fillna("").str.lower().str.contains(p, na=False, regex=False)]
    debug_step(f"--platform '{value}'", result, debug)
    return result


def filter_complete(df, debug=False):
    result = df[df["assembly_level"].fillna("") == "Complete Genome"]
    debug_step("--complete-only", result, debug)
    return result


def filter_has_st(df, debug=False):
    mask = df["mlst_st"].notna() & (df["mlst_st"].fillna("").str.len() > 0)
    result = df[mask]
    debug_step("--has-st", result, debug)
    return result


def filter_has_serotype(df, debug=False):
    mask = df["past_o_serotype"].notna() & (df["past_o_serotype"].fillna("").str.len() > 0)
    result = df[mask]
    debug_step("--has-serotype", result, debug)
    return result


def filter_min_completeness(df, value, debug=False):
    comp = pd.to_numeric(df["checkm_completeness"], errors="coerce")
    result = df[comp >= float(value)]
    debug_step(f"--min-completeness {value}", result, debug)
    return result


def filter_max_contamination(df, value, debug=False):
    cont = pd.to_numeric(df["checkm_contamination"], errors="coerce")
    result = df[cont <= float(value)]
    debug_step(f"--max-contamination {value}", result, debug)
    return result


# ---------------------------------------------------------------------------
# Gene filters (module tables joined by accession at query time)
# ---------------------------------------------------------------------------

def _gene_col(df_gene) -> Optional[str]:
    # plasmid_all.tsv stores its feature name in 'replicon'
    for c in ["gene", "Gene", "gene_name", "Gene_Name",
              "replicon", "Replicon"]:
        if c in df_gene.columns:
            return c
    return None


def _gene_filter(df, gene_path: Path, genes: list[str], match_all: bool,
                 debug_label: str, debug: bool):
    if not gene_path.exists() and not gene_path.with_suffix(gene_path.suffix + ".gz").exists():
        log_error(f"Gene table not found: {gene_path}")
        print("    Reinstall the package to restore bundled data, or set "
              "PSEUDA_DATA_DIR to a complete data directory.", file=sys.stderr)
        sys.exit(1)
    df_gene = read_tsv(gene_path)
    df_gene["accession"] = df_gene["accession"].str.replace(r"\.fna$", "", regex=True)
    gene_col = _gene_col(df_gene)
    if not gene_col:
        log_warn(f"No gene column found in {gene_path.name}")
        return df

    # Loud failures: a gene that matches nothing in the table is a typo,
    # not a zero result (silent wrong answers are worse than exit 1).
    vocab = df_gene[gene_col].fillna("").astype(str)
    unknown = [g for g in genes
               if g and not vocab.str.contains(g, case=False, na=False, regex=False).any()]
    if unknown:
        log_error(f"Unknown gene(s) in {gene_path.name}: {', '.join(unknown)}")
        print(f"    Check the gene table for exact names: {gene_path.name}",
              file=sys.stderr)
        sys.exit(1)

    hit_sets = []
    for g in genes:
        hit_sets.append(set(
            df_gene[df_gene[gene_col].str.contains(g, case=False, na=False, regex=False)]["accession"]
        ))

    if match_all:
        valid = hit_sets[0] if hit_sets else set()
        for s in hit_sets[1:]:
            valid = valid.intersection(s)
    else:
        valid = set()
        for s in hit_sets:
            valid = valid.union(s)

    result = df[df["accession"].isin(valid)]
    debug_step(debug_label, result, debug)
    return result


def filter_amr(df, data_dir, genes, match_all, debug=False):
    return _gene_filter(
        df, data_dir / "gene_annotations" / "amr_all.tsv",
        [g.strip() for g in genes.split(",")], match_all,
        f"--amr {genes}", debug,
    )


def filter_vir(df, data_dir, genes, match_all, debug=False):
    return _gene_filter(
        df, data_dir / "gene_annotations" / "vir_all.tsv",
        [g.strip() for g in genes.split(",")], match_all,
        f"--vir {genes}", debug,
    )


def filter_plasmid(df, data_dir, genes, match_all, debug=False):
    return _gene_filter(
        df, data_dir / "gene_annotations" / "plasmid_all.tsv",
        [g.strip() for g in genes.split(",")], match_all,
        f"--plasmid {genes}", debug,
    )


# P. aeruginosa acquired carbapenemases. The intrinsic blaOXA-50 and its
# allele blaOXA-1018 are deliberately NOT in this list.
CARBAPENEMASE_PATTERNS = [
    r"IMP(?!\d)",
    r"VIM(?!\d)",
    r"NDM(?!\d)",
    r"KPC(?!\d)",
    r"GES(?!\d)",
    r"OXA-48(?!\d)",
    r"OXA-181",
    r"OXA-232",
    r"OXA-245",
    r"OXA-405",
]
CARBAPENEMASE_RE = re.compile("|".join(CARBAPENEMASE_PATTERNS), re.IGNORECASE)


def filter_crab(df, data_dir, debug=False):
    """Filter to genomes carrying any acquired carbapenemase."""
    amr_path = data_dir / "gene_annotations" / "amr_all.tsv"
    if not amr_path.exists() and not amr_path.with_suffix(".tsv.gz").exists():
        log_warn("AMR table not found, cannot apply --crab")
        return df
    amr = read_tsv(amr_path)
    amr["accession"] = amr["accession"].str.replace(r"\.fna$", "", regex=True)
    gene_col = _gene_col(amr)
    if not gene_col:
        log_warn("No gene column in AMR table")
        return df
    hits = amr[amr[gene_col].str.contains(CARBAPENEMASE_RE, na=False)]
    crab_accessions = set(hits["accession"])
    result = df[df["accession"].isin(crab_accessions)]
    debug_step(f"--crab ({len(crab_accessions):,} accessions with acquired carbapenemase)", result, debug)
    return result


# ---------------------------------------------------------------------------
# Boolean composition: comma = OR within a flag; --not-* = exclusion
# ---------------------------------------------------------------------------

OR_FN = {
    "st": filter_st, "serotype": filter_serotype,
    "country": filter_country, "continent": filter_continent,
    "region": filter_region, "source": filter_source, "host": filter_host,
    "year": filter_year, "super_group": filter_super_group,
    "platform": filter_platform,
}

GENE_FN = {
    "amr": filter_amr, "vir": filter_vir, "plasmid": filter_plasmid,
}


def apply_or(df, fname, value, debug=False):
    """Comma-separated values in a typing/metadata flag are OR-combined."""
    parts = [p.strip() for p in str(value).split(",") if p.strip()]
    if len(parts) <= 1:
        return OR_FN[fname](df, value, debug=debug)
    mask = pd.Series(False, index=df.index)
    for p in parts:
        sub = OR_FN[fname](df, p, debug=debug)
        mask |= df.index.isin(sub.index)
    result = df[mask]
    debug_step("--" + fname.replace("_", "-") + " " + " | ".join(parts), result, debug)
    return result


def apply_not(df, fname, value, data_dir, debug=False):
    """--not-<field>: drop genomes matching ANY listed value."""
    if fname == "crab":
        sub = filter_crab(df, data_dir, debug=debug)
    elif fname in GENE_FN:
        sub = GENE_FN[fname](df, data_dir, str(value), match_all=False, debug=debug)
    else:
        parts = [p.strip() for p in str(value).split(",") if p.strip()]
        mask = pd.Series(False, index=df.index)
        for p in parts:
            s = OR_FN[fname](df, p, debug=debug)
            mask |= df.index.isin(s.index)
        sub = df[mask]
    result = df[~df.index.isin(sub.index)]
    debug_step("--not-" + fname.replace("_", "-") + " " + str(value), result, debug)
    return result


# ---------------------------------------------------------------------------
# Output serialization
# ---------------------------------------------------------------------------

def serialize(df, fmt):
    if fmt == "accession":
        return "\n".join(df["accession"].tolist()) + ("\n" if len(df) else "")
    if fmt == "tsv":
        return df.to_csv(sep="\t", index=False)
    if fmt == "csv":
        return df.to_csv(index=False)
    if fmt == "json":
        return df.to_json(orient="records", indent=2, force_ascii=False)
    if fmt in SRA_FORMATS:
        return _serialize_list(df, fmt)
    raise ValueError(f"Unknown format: {fmt}")


def _serialize_list(df, fmt):
    col = {"sra": "sra_run", "biosample": "biosample", "bioproject": "bioproject"}[fmt]
    if col not in df.columns:
        return ""
    seen = set()
    for val in df[col].dropna():
        for piece in str(val).split(","):
            piece = piece.strip()
            if piece and piece != "NA":
                seen.add(piece)
    if not seen:
        return ""
    return "\n".join(sorted(seen)) + "\n"


def resolve_output_paths(base_output, formats):
    p = Path(base_output)
    for ext in EXT_MAP.values():
        if p.suffix == ext:
            p = p.with_suffix("")
            break
    return {fmt: Path(str(p) + EXT_MAP[fmt]) for fmt in formats}


def print_footer(quiet=False, count_mode=False):
    if quiet:
        return
    line = f"{C.GRAY}{'─' * 76}{C.RESET}"
    print("", file=sys.stderr)
    print(line, file=sys.stderr)
    if count_mode:
        print(f"{C.CYAN}  🧬  https://argus-db.org/pseuda/  ·  pseuda --about  ·  pseuda --help{C.RESET}",
              file=sys.stderr)
    else:
        print(f"{C.GOLD}{C.BOLD}  🧬  PSEUDA-CLI{C.RESET}  {C.DIM}·  {__affiliation__}{C.RESET}",
              file=sys.stderr)
        print(f"{C.CYAN}  🌐  Web     {C.RESET}https://argus-db.org/pseuda/", file=sys.stderr)
        print(f"{C.GOLD}  ⭐  Star    {C.RESET}https://github.com/bbeckley-hub/pseuda-cli",
              file=sys.stderr)
        print(f"{C.RED}  🐛  Bugs    {C.RESET}https://github.com/bbeckley-hub/pseuda-cli/issues",
              file=sys.stderr)
        print(f"{C.CYAN}  📚  Docs    {C.RESET}pseuda --examples  ·  pseuda --about  ·  pseuda --list <field>",
              file=sys.stderr)
    print(line, file=sys.stderr)


# ---------------------------------------------------------------------------
# Help / examples / about text
# ---------------------------------------------------------------------------

HELP_EPILOG = f"""
{CO.GOLD}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}
{CO.GOLD}{CO.BOLD}  ⚡  QUICK EXAMPLES{CO.RESET}
{CO.GOLD}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}

{CO.CYAN}  Count ST235 genomes:{CO.RESET}
    $ pseuda --st 235 --count

{CO.CYAN}  Carbapenemase-producing P. aeruginosa in Europe:{CO.RESET}
    $ pseuda --crab --continent Europe --count

{CO.CYAN}  VIM producers in Germany:{CO.RESET}
    $ pseuda --amr blaVIM --country Germany --count

{CO.CYAN}  Export ST235 bloodstream isolates:{CO.RESET}
    $ pseuda --st 235 --source blood -o st235_blood.txt

{CO.CYAN}  Export SRA raw-read accessions:{CO.RESET}
    $ pseuda --has-sra --count
    $ pseuda --st 235 --format sra -o st235_runs
    $ pseuda --st 235 --format tsv,accession,sra,biosample,bioproject -o st235_results

{CO.CYAN}  Filter by O serotype:{CO.RESET}
    $ pseuda --serotype O11 --count

{CO.CYAN}  Boolean: ST235 or ST253, excluding NDM carriers:{CO.RESET}
    $ pseuda --st 235,ST253 --not-amr blaNDM --count

{CO.CYAN}  Combined typing (ST + serotype):{CO.RESET}
    $ pseuda --st 235 --serotype O11 --count

{CO.CYAN}  List available values for a field:{CO.RESET}
    $ pseuda --list st
    $ pseuda --list serotype
    $ pseuda --list continent

{CO.GOLD}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}
{CO.GOLD}{CO.BOLD}  📚  MORE INFORMATION{CO.RESET}
{CO.GOLD}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}

    pseuda --examples      Full gallery of example queries
    pseuda --about         Author, affiliation, citations, and links
    pseuda --list FIELD    List unique values in a column (st, serotype, ...)
    pseuda --version       CLI version and data version
"""


EXAMPLES_GALLERY = f"""
{CO.CYAN}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}
{CO.CYAN}{CO.BOLD}  🧬  PSEUDA CLI - Example Queries{CO.RESET}
{CO.GRAY}      Copy-paste these into your terminal.{CO.RESET}
{CO.CYAN}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}

{CO.GOLD}{CO.BOLD}  📊  Counting genomes{CO.RESET}

    {CO.CYAN}$ pseuda --st 235 --count{CO.RESET}
    {CO.CYAN}$ pseuda --serotype O6 --count{CO.RESET}
    {CO.CYAN}$ pseuda --crab --count{CO.RESET}
    {CO.CYAN}$ pseuda --vir exoS --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  📤  Exporting accessions{CO.RESET}

    {CO.CYAN}$ pseuda --st 235 -o st235.txt{CO.RESET}
    {CO.CYAN}$ pseuda --crab --format tsv,accession -o crab_results{CO.RESET}
    {CO.CYAN}$ pseuda --amr blaVIM --format csv,json,accession -o vim{CO.RESET}

{CO.GOLD}{CO.BOLD}  📥  SRA raw reads{CO.RESET}

    {CO.CYAN}$ pseuda --has-sra --count{CO.RESET}
    {CO.CYAN}$ pseuda --st 235 --format sra -o st235_runs{CO.RESET}
    {CO.CYAN}$ pseuda --st 235 --format biosample -o st235_samples{CO.RESET}
    {CO.CYAN}$ pseuda --st 235 --format bioproject -o st235_projects{CO.RESET}
    {CO.CYAN}$ pseuda --st 235 --format tsv,accession,sra,biosample -o st235{CO.RESET}

{CO.GOLD}{CO.BOLD}  🧬  Typing filters{CO.RESET}

    {CO.CYAN}$ pseuda --st 235 --count{CO.RESET}
    {CO.CYAN}$ pseuda --serotype O11 --count{CO.RESET}
    {CO.CYAN}$ pseuda --st 235 --serotype O11 --count{CO.RESET}
{CO.GRAY}    Species typing in PSEUDA is Pasteur ST + PAst O serotype.{CO.RESET}
{CO.GRAY}    Combining --st and --serotype with AND is the combo query.{CO.RESET}

{CO.GOLD}{CO.BOLD}  🌍  Geography and source{CO.RESET}

    {CO.CYAN}$ pseuda --continent Europe --count{CO.RESET}
    {CO.CYAN}$ pseuda --country Brazil --source blood --count{CO.RESET}
    {CO.CYAN}$ pseuda --region "Hyogo prefecture" --count{CO.RESET}
    {CO.CYAN}$ pseuda --super-group ICU --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  💊  Resistance and gene content{CO.RESET}

    {CO.CYAN}$ pseuda --crab --count{CO.RESET}
    {CO.CYAN}$ pseuda --amr blaVIM --count{CO.RESET}
    {CO.CYAN}$ pseuda --amr blaVIM,blaIMP --any --count{CO.RESET}
    {CO.CYAN}$ pseuda --plasmid IncP1 --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  ⚙️  Quality filters{CO.RESET}

    {CO.CYAN}$ pseuda --complete-only --count{CO.RESET}
    {CO.CYAN}$ pseuda --min-completeness 95 --count{CO.RESET}
    {CO.CYAN}$ pseuda --complete-only --max-contamination 2 --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  🔍  Exploring the data{CO.RESET}

    {CO.CYAN}$ pseuda --list st{CO.RESET}
    {CO.CYAN}$ pseuda --list serotype{CO.RESET}
    {CO.CYAN}$ pseuda --list country{CO.RESET}
    {CO.CYAN}$ pseuda --list continent{CO.RESET}
    {CO.CYAN}$ pseuda --list source{CO.RESET}
    {CO.CYAN}$ pseuda --list platform{CO.RESET}
"""

ABOUT_TEXT = f"""
{CO.CYAN}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}

  {CO.CYAN}Author:{CO.RESET}       {__author__}
  {CO.CYAN}Affiliation:{CO.RESET}  {__affiliation__}
  {CO.CYAN}License:{CO.RESET}      {__license__}
  {CO.CYAN}Version:{CO.RESET}      v{__version__}

{CO.GOLD}{CO.BOLD}  📖  About PSEUDA{CO.RESET}
{CO.GRAY}  ─────────────────────────────────────────────────────────────{CO.RESET}

  PSEUDA (Pseudomonas aeruginosa Unified Database for Analysis) is
  part of the ARGUS initiative for ESKAPE pathogen surveillance. It
  provides interactive access to typing, gene annotation, and
  epidemiological metadata for P. aeruginosa genomes from the NCBI
  Assembly database.

  Data are typed with a species-optimized pipeline that covers
  Pasteur MLST, PAst O-antigen serotyping, and gene content from
  standard databases (AMRFinderPlus/CARD/ResFinder, VFDB,
  PlasmidFinder).

{CO.GOLD}{CO.BOLD}  🔗  Links{CO.RESET}
{CO.GRAY}  ─────────────────────────────────────────────────────────────{CO.RESET}

    {CO.CYAN}🌐  Web platform:{CO.RESET}    https://argus-db.org/pseuda/
    {CO.CYAN}📦  PyPI:{CO.RESET}            https://pypi.org/project/pseuda-cli/
    {CO.CYAN}📚  CLI repo:{CO.RESET}        https://github.com/bbeckley-hub/pseuda-cli
    {CO.CYAN}🧬  ARGUS umbrella:{CO.RESET}  https://argus-db.org/
    {CO.CYAN}🐛  Report bugs:{CO.RESET}     https://github.com/bbeckley-hub/pseuda-cli/issues
"""


# ---------------------------------------------------------------------------
# --version
# ---------------------------------------------------------------------------

def _version_str():
    base = f"PSEUDA-CLI v{__version__} - {__affiliation__}"
    try:
        d = find_data_dir()
        if d:
            manifest = read_manifest(d)
            version = manifest.get("version") or manifest.get("data_version")
            if not version:
                dv = d / "DATA_VERSION"
                if dv.exists():
                    version = dv.read_text().strip()
            count = manifest.get("rows") or manifest.get("genome_count")
            bits = [f"Data version: {version or 'unknown'}"]
            if count:
                bits.append(f"{int(count):,} genomes")
            base += f"\n Data version: {version or 'unknown'}" \
                    + (f"  ({int(count):,} genomes)" if count else "") \
                    + f"  ({d})"
    except Exception:
        pass
    return base


# ---------------------------------------------------------------------------
# --list command
# ---------------------------------------------------------------------------

LIST_FIELDS = {
    "st": "mlst_st",
    "serotype": "past_o_serotype",
    "mlst_status": "mlst_status",
    "country": "country",
    "continent": "continent",
    "region": "region",
    "source": "source",
    "host": "host",
    "super_group": "super_group",
    "year": "year",
    "platform": "platform",
    "assembly_level": "assembly_level",
    "refseq_category": "refseq_category",
}


def cmd_list(field: str, data_dir: Path, top: int = 50) -> int:
    col = LIST_FIELDS.get(field.lower())
    if not col:
        log_error(f"Unknown field '{field}'.")
        print(f"    Available: {', '.join(sorted(LIST_FIELDS))}", file=sys.stderr)
        return 1
    df = load_master(data_dir)
    if col not in df.columns:
        log_error(f"Column '{col}' not found in master table.")
        return 1
    values = df[col].fillna("").astype(str).str.strip()
    values = values[values != ""]
    counts = values.value_counts()
    print(f"{field}: {len(counts):,} unique values")
    print("─" * 60)
    for value, count in counts.head(top).items():
        print(f"  {value:<40} {count:>10,}")
    if len(counts) > top:
        print(f"  ... and {len(counts) - top:,} more")
    return 0


# ---------------------------------------------------------------------------
# pseuda init: data bundle install / refresh
# ---------------------------------------------------------------------------

DATA_REPO = "bbeckley-hub/argus-data"
DATA_ASSET_NAME = "pseuda-data.zip"
DATA_TAG_PREFIX = "pseuda-data-"


def _download_with_progress(url: str, dest: Path) -> None:
    """Download a URL to dest, printing a progress bar to stderr."""
    print(f"{C.CYAN}📥{C.RESET}  Downloading...", file=sys.stderr)
    last_pct = -1

    def _hook(blocks, block_size, total_size):
        nonlocal last_pct
        if total_size <= 0:
            return
        downloaded = blocks * block_size
        pct = int(100 * downloaded / total_size)
        if pct != last_pct and pct % 5 == 0:
            mb_done = downloaded / 1_048_576
            mb_total = total_size / 1_048_576
            bar_len = 30
            filled = int(bar_len * pct / 100)
            bar = "█" * filled + "░" * (bar_len - filled)
            print(
                f"    {C.CYAN}{bar}{C.RESET}  {pct:3d}%  "
                f"({mb_done:.1f}/{mb_total:.1f} MB)",
                file=sys.stderr,
                end="\r",
            )
            last_pct = pct

    urllib.request.urlretrieve(url, str(dest), reporthook=_hook)
    print("", file=sys.stderr)


def _sha256(path: Path) -> str:
    """Return the hex SHA256 digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _latest_data_tag() -> Optional[str]:
    """Return the newest release tag for this CLI's data product.

    The argus-data repo hosts data releases for several ARGUS products, so
    the repo-wide 'latest' release is not necessarily a PSEUDA one; products
    are namespaced by tag prefix (e.g. 'pseuda-data-v1.0.0')."""
    url = f"https://api.github.com/repos/{DATA_REPO}/releases?per_page=100"
    try:
        req = urllib.request.Request(
            url, headers={"Accept": "application/vnd.github+json"}
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            releases = json.load(r)
    except Exception:
        return None
    for rel in releases:
        tag = rel.get("tag_name", "")
        if tag.startswith(DATA_TAG_PREFIX):
            return tag
    return None


def _resolve_data_url(version: Optional[str]) -> tuple[str, str]:
    """Return (zip_url, sha256_url) for the requested data version."""
    if version and version.lower() not in ("latest", "main"):
        tag = version.strip()
        if not tag.startswith("v") and not tag.startswith(DATA_TAG_PREFIX):
            tag = "v" + tag
        if not tag.startswith(DATA_TAG_PREFIX):
            tag = DATA_TAG_PREFIX + tag
        base = (f"https://github.com/{DATA_REPO}/releases/download/"
                f"{tag}/{DATA_ASSET_NAME}")
        return base, f"{base}.sha256"
    tag = _latest_data_tag()
    if tag:
        base = (f"https://github.com/{DATA_REPO}/releases/download/"
                f"{tag}/{DATA_ASSET_NAME}")
        return base, f"{base}.sha256"
    base = (f"https://github.com/{DATA_REPO}/releases/latest/download/"
            f"{DATA_ASSET_NAME}")
    return base, f"{base}.sha256"


def _resolve_init_target(output: Optional[str]) -> Path:
    """Decide where `pseuda init` should write.

    Prefers an existing writable data directory (so updates overwrite in
    place). Read-only locations are skipped, falling through to the
    ~/.pseuda/data default."""
    if output:
        return Path(output).expanduser().resolve()

    env_dir = os.environ.get("PSEUDA_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()

    for candidate in _get_candidates():
        try:
            has_data = (
                (candidate / "master" / "pseuda_all.tsv").exists()
                or (candidate / "master" / "pseuda_all.tsv.gz").exists()
            )
            if has_data and os.access(candidate, os.W_OK):
                return candidate
        except (OSError, PermissionError):
            continue

    return Path.home() / ".pseuda" / "data"

def _installed_data_version(target: Path) -> str:
    """Installed data version: DATA_VERSION file first, then the manifest."""
    vf = target / "DATA_VERSION"
    if vf.exists():
        return vf.read_text().strip() or "unknown"
    manifest = read_manifest(target)
    return manifest.get("version") or manifest.get("data_version") or "unknown"


def cmd_init(argv):
    """Handle the `pseuda init` subcommand."""
    output: Optional[str] = None
    version: Optional[str] = None
    force = False
    from_file: Optional[Path] = None
    quiet = False
    allow_unverified = "--allow-unverified" in argv

    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-o", "--output", "--path", "--data-dir"):
            output = argv[i + 1]
            i += 2
        elif a in ("-v", "--version"):
            version = argv[i + 1]
            i += 2
        elif a in ("-f", "--from-file"):
            from_file = Path(argv[i + 1]).expanduser()
            i += 2
        elif a in ("--force", "--allow-unverified"):
            if a == "--force":
                force = True
            i += 1
        elif a in ("-q", "--quiet"):
            quiet = True
            i += 1
        elif a in ("-h", "--help"):
            print("""Usage: pseuda init [OPTIONS]

Download or refresh the PSEUDA data bundle.

Where does it write?
  1. --output <path>
  2. $PSEUDA_DATA_DIR
  3. Existing writable data location
  4. ~/.pseuda/data (default for new installs)

Options:
  -o, --output PATH       Install to PATH (default: auto)
  -v, --version VERSION   Specific data version (default: latest); re-downloads
                          even when data is already installed
  -f, --from-file ZIP     Install from a local zip. The companion ZIP.sha256
                          must exist and match, otherwise the install is
                          refused.
  --force                 Overwrite without asking
  --allow-unverified      Proceed without checksum verification when the
                          checksum file is missing or cannot be downloaded
                          (checksum mismatch is always fatal)
  -q, --quiet             Suppress banner
""")
            return 0
        else:
            i += 1

    target = _resolve_init_target(output)

    if not quiet:
        print_banner(quiet=False)

    master_tsv = target / "master" / "pseuda_all.tsv"
    master_gz = target / "master" / "pseuda_all.tsv.gz"
    has_data = master_tsv.exists() or master_gz.exists()

    if has_data and not force and from_file is None and version is None:
        print(f"{C.GREEN}✓{C.RESET}  Data already installed at {target}",
              file=sys.stderr)
        print(f"    Installed version: {_installed_data_version(target)}",
              file=sys.stderr)
        print(
            f"    Use {C.CYAN}--force{C.RESET} to reinstall, "
            f"or {C.CYAN}-v <version>{C.RESET} to install a specific version.",
            file=sys.stderr,
        )
        print_footer(quiet, count_mode=True)
        return 0

    target.mkdir(parents=True, exist_ok=True)
    tmp_zip: Optional[Path] = None

    try:
        if from_file is not None:
            if not from_file.exists():
                log_error(f"Local zip not found: {from_file}")
                return 1
            zip_path = from_file
            print(f"{C.CYAN}📦{C.RESET}  Installing from local file: "
                  f"{zip_path}", file=sys.stderr)
            sidecar = Path(str(from_file) + ".sha256")
            if sidecar.exists():
                expected = sidecar.read_text().split()[0].strip()
                actual = _sha256(zip_path)
                if expected.lower() != actual.lower():
                    log_error("Checksum mismatch - file may be corrupted")
                    return 1
                print(f"{C.GREEN}✓{C.RESET}  Checksum verified",
                      file=sys.stderr)
            elif allow_unverified:
                log_warn(
                    f"No checksum sidecar ({sidecar.name}) - proceeding "
                    "without verification (--allow-unverified)"
                )
            else:
                log_error(f"No checksum sidecar ({sidecar.name}) - "
                          "refusing to install")
                print(
                    f"    Create it with: {C.CYAN}sha256sum {zip_path} > "
                    f"{sidecar}{C.RESET}",
                    file=sys.stderr,
                )
                print(
                    f"    Or re-run with {C.CYAN}--allow-unverified{C.RESET} "
                    "to install without verification.",
                    file=sys.stderr,
                )
                return 1
        else:
            zip_url, sha_url = _resolve_data_url(version)
            print(f"{C.CYAN}📥{C.RESET}  Downloading PSEUDA data",
                  file=sys.stderr)
            print(f"    {C.DIM}URL:    {zip_url}{C.RESET}", file=sys.stderr)
            print(f"    {C.DIM}Target: {target}{C.RESET}", file=sys.stderr)
            print("", file=sys.stderr)

            tmp_dir = Path(tempfile.mkdtemp(prefix="pseuda-init-"))
            zip_path = tmp_dir / DATA_ASSET_NAME

            try:
                _download_with_progress(zip_url, zip_path)
            except urllib.error.HTTPError as e:
                log_error(f"Download failed: HTTP {e.code}")
                if e.code == 404:
                    print("    The release or asset does not exist.",
                          file=sys.stderr)
                    print(f"    Check: https://github.com/{DATA_REPO}/releases",
                          file=sys.stderr)
                return 1
            except Exception as e:
                log_error(f"Download failed: {e}")
                return 1

            try:
                with urllib.request.urlopen(sha_url, timeout=30) as r:
                    expected = r.read().decode().split()[0].strip()
                actual = _sha256(zip_path)
                if expected.lower() != actual.lower():
                    log_error("Checksum mismatch - download may be corrupted")
                    return 1
                print(f"{C.GREEN}✓{C.RESET}  Checksum verified",
                      file=sys.stderr)
            except Exception:
                if allow_unverified:
                    log_warn("Checksum not available - proceeding "
                             "(--allow-unverified)")
                else:
                    log_error("Checksum file could not be downloaded - "
                              "aborting")
                    print(
                        f"    Re-run with {C.CYAN}--allow-unverified{C.RESET} "
                        f"to skip checksum verification.",
                        file=sys.stderr,
                    )
                    return 1

            tmp_zip = zip_path

        print(f"{C.CYAN}📂{C.RESET}  Extracting...", file=sys.stderr)
        with zipfile.ZipFile(zip_path, "r") as z:
            names = z.namelist()
            z.extractall(target)

        installed_version = _installed_data_version(target)

        if not master_tsv.exists() and not master_gz.exists():
            log_error("Zip extracted, but master/pseuda_all.tsv is missing")
            return 1

        n_files = len([n for n in names if not n.endswith("/")])
        total_bytes = sum((target / n).stat().st_size
                          for n in names if (target / n).is_file())
        total_mb = total_bytes / 1_048_576

        print(
            f"{C.GREEN}✓{C.RESET}  Data installed → {target}\n"
            f"    Version: {installed_version}\n"
            f"    Files:   {n_files}\n"
            f"    Size:    {total_mb:.1f} MB",
            file=sys.stderr,
        )
        print_footer(quiet, count_mode=True)
        return 0

    except zipfile.BadZipFile:
        log_error("Downloaded file is not a valid zip")
        return 1
    except Exception as e:
        log_error(f"Unexpected error: {e}")
        return 1
    finally:
        if tmp_zip and tmp_zip.exists():
            try:
                tmp_zip.unlink()
                tmp_zip.parent.rmdir()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    if argv and argv[0] in ("init", "setup"):
        sys.exit(cmd_init(argv[1:]))

    parser = argparse.ArgumentParser(
        description="PSEUDA CLI - query Pseudomonas aeruginosa genomes from your terminal.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("--config", "-c", help="JSON config file with query parameters.")
    parser.add_argument("--data-dir", default=None,
                        help="Path to PSEUDA data directory (default: auto-detect)")
    parser.add_argument("--debug", action="store_true", help="Show row counts after each filter.")
    parser.add_argument("--quiet", "-q", action="store_true",
                        help="Suppress banner and footer.")
    parser.add_argument("--examples", action="store_true",
                        help="Print example gallery and exit.")
    parser.add_argument("--about", action="store_true",
                        help="Print author and citation info and exit.")
    parser.add_argument("--list", metavar="FIELD",
                        help="List unique values for a field and exit. "
                             "Fields: st, serotype, mlst_status, country, continent, region, "
                             "source, host, super_group, year, platform, assembly_level, "
                             "refseq_category.")
    parser.add_argument("--version", action="version", version=_version_str())

    grp_type = parser.add_argument_group("Typing filters")
    grp_type.add_argument("--st", help="MLST Pasteur sequence type (e.g., 235)")
    grp_type.add_argument("--serotype", help="PAst O serotype (e.g., O11, 6)")

    grp_meta = parser.add_argument_group("Epidemiological metadata")
    grp_meta.add_argument("--country", help="Country of origin")
    grp_meta.add_argument("--continent", help="Continent (Europe, Asia, Africa, ...)")
    grp_meta.add_argument("--region", help="Region or sub-country location")
    grp_meta.add_argument("--source", help="Isolation source (e.g., blood, sputum)")
    grp_meta.add_argument("--host", help="Host species")
    grp_meta.add_argument("--year", help="Collection year or range (e.g., 2019, 2015-2023)")
    grp_meta.add_argument("--super-group", help="Super-group label (e.g., ICU, Environmental)")
    grp_meta.add_argument("--platform", help="Sequencing platform (e.g., Illumina)")

    grp_gene = parser.add_argument_group("Gene content")
    grp_gene.add_argument("--amr", help="AMR gene(s), comma-separated (e.g., blaVIM)")
    grp_gene.add_argument("--vir", help="Virulence gene(s), comma-separated (VFDB; e.g., exoS)")
    grp_gene.add_argument("--plasmid", help="Plasmid replicon(s), comma-separated (e.g., IncP1)")
    grp_gene.add_argument("--any", action="store_true",
                          help="Match ANY of the given genes (default: ALL)")
    grp_gene.add_argument("--crab", action="store_true",
                          help="Carbapenemase-producing: has any acquired carbapenemase "
                               "(IMP, VIM, NDM, KPC, GES, OXA-48-like). Intrinsic "
                               "blaOXA-50 is excluded.")

    grp_qc = parser.add_argument_group("Quality filters")
    grp_qc.add_argument("--complete-only", action="store_true",
                        help="Only complete genomes (assembly_level == 'Complete Genome')")
    grp_qc.add_argument("--min-completeness", type=float,
                        help="Minimum CheckM completeness (genomes without CheckM are excluded)")
    grp_qc.add_argument("--max-contamination", type=float,
                        help="Maximum CheckM contamination (genomes without CheckM are excluded)")
    grp_qc.add_argument("--has-st", action="store_true",
                        help="Only genomes with a Pasteur ST assigned")
    grp_qc.add_argument("--has-serotype", action="store_true",
                        help="Only genomes with a PAst O serotype assigned")
    grp_qc.add_argument("--has-sra", action="store_true",
                        help="Only genomes with retrievable SRA raw reads")

    grp_bool = parser.add_argument_group(
        "Boolean logic (comma = OR within a flag; --not-* excludes)",
        "Filters combine with AND. Commas in one filter mean OR "
        "(e.g., --st 235,ST253). --not-<field> drops genomes matching ANY "
        "listed value (e.g., --not-amr blaNDM,blaIMP).")
    for _bf in ("st", "serotype",
                "country", "continent", "region", "source", "host", "year",
                "super_group", "platform", "amr", "vir", "plasmid"):
        grp_bool.add_argument(
            "--not-" + _bf.replace("_", "-"),
            dest="not_" + _bf, default=None,
            help="Exclude genomes whose --" + _bf.replace("_", "-") +
                 " matches any listed value (comma = OR)")
    grp_bool.add_argument("--not-crab", dest="not_crab", action="store_true",
                          help="Exclude genomes carrying any acquired carbapenemase")

    grp_out = parser.add_argument_group("Output options")
    grp_out.add_argument("--format", "-f", default="accession",
                         help="Output format(s), comma-separated: accession, tsv, csv, json, "
                              "sra, biosample, bioproject. Default: accession.")
    grp_out.add_argument("--output", "-o", default="stdout",
                         help="Output base path (extension added per format)")
    grp_out.add_argument("--count", action="store_true",
                         help="Only print the number of matching genomes")

    args = parser.parse_args(argv)

    # Short-circuit flags
    if args.examples:
        print_banner(quiet=args.quiet)
        print(EXAMPLES_GALLERY)
        print_footer(args.quiet, count_mode=True)
        sys.exit(0)
    if args.about:
        print_banner(quiet=args.quiet)
        print(ABOUT_TEXT)
        print_footer(args.quiet, count_mode=True)
        sys.exit(0)

    # Resolve data directory
    data_dir = find_data_dir(args.data_dir)
    if data_dir is None:
        log_error("PSEUDA data not found.")
        print("    Searched:", file=sys.stderr)
        for c in _get_candidates(args.data_dir):
            print(f"      • {c}", file=sys.stderr)
        print("", file=sys.stderr)
        print("    Fix one of these ways:", file=sys.stderr)
        print(f"      {C.CYAN}export PSEUDA_DATA_DIR=/path/to/data{C.RESET}  "
              "(point at an installed bundle)", file=sys.stderr)
        print(f"      {C.CYAN}pseuda init{C.RESET}  "
              "(download the latest data release)", file=sys.stderr)
        print(f"      {C.CYAN}pip install --force-reinstall pseuda-cli{C.RESET}  "
              "(restore bundled data)", file=sys.stderr)
        sys.exit(1)

    # --list command
    if args.list:
        sys.exit(cmd_list(args.list, data_dir))

    # Validate formats
    formats = [f.strip().lower() for f in str(args.format).split(",") if f.strip()]
    for f in formats:
        if f not in VALID_FORMATS:
            log_error(f"Unknown format '{f}'. Valid: {', '.join(sorted(VALID_FORMATS))}")
            sys.exit(1)
    if not formats:
        formats = ["accession"]

    # Load config file
    if args.config:
        cp = Path(args.config)
        if not cp.exists():
            log_error(f"Config file {cp} not found.")
            sys.exit(1)
        with open(cp) as f:
            cfg = json.load(f)
        log_info(f"Loaded config from {cp}")
        for k, v in cfg.items():
            key = k.replace("-", "_")
            if hasattr(args, key):
                if isinstance(v, list) and key in {
                    "st", "serotype", "country", "continent", "region",
                    "source", "host", "year", "super_group", "platform",
                    "amr", "vir", "plasmid", "format",
                }:
                    v = ",".join(str(x).strip() for x in v)
                setattr(args, key, v)
            elif k == "any" and v:
                args.any = True
            else:
                log_warn(f"Unknown config key '{k}'")
        formats = [f.strip().lower() for f in str(args.format).split(",") if f.strip()]
        for f in formats:
            if f not in VALID_FORMATS:
                log_error(f"Unknown format '{f}'. Valid: {', '.join(sorted(VALID_FORMATS))}")
                sys.exit(1)
        if not formats:
            formats = ["accession"]

    # Bare invocation: help
    has_filter = any([
        args.st, args.serotype,
        args.country, args.continent, args.region, args.source, args.host,
        args.year, args.super_group, args.platform,
        args.amr, args.vir, args.plasmid, args.crab,
        args.complete_only, args.min_completeness, args.max_contamination,
        args.has_st, args.has_serotype, args.has_sra,
        any(getattr(args, "not_" + f) for f in (
            "st", "serotype",
            "country", "continent", "region", "source", "host", "year",
            "super_group", "platform", "amr", "vir", "plasmid")),
        args.not_crab,
    ])
    if not has_filter and not args.count and args.output == "stdout":
        print_banner(quiet=args.quiet)
        print(parser.format_help())
        print(f"\n{C.YELLOW}💡  Add a filter, e.g.:{C.RESET}", file=sys.stderr)
        print(f"      {C.CYAN}pseuda --st 235 --count{C.RESET}", file=sys.stderr)
        print(f"      {C.CYAN}pseuda --crab --continent Europe --count{C.RESET}", file=sys.stderr)
        print(f"\n   {C.CYAN}pseuda --examples{C.RESET} for a full gallery.\n", file=sys.stderr)
        sys.exit(0)

    # Banner
    if not args.quiet and _supports_color(sys.stderr):
        print_banner(quiet=False)

    # Load data
    log_loading("Loading PSEUDA master table...")
    df = load_master(data_dir)
    debug_step("Initial load", df, args.debug)

    # Apply filters
    for _f in ("st", "serotype",
               "country", "continent", "region", "source", "host", "year",
               "super_group", "platform"):
        _val = getattr(args, _f)
        if _val:
            df = apply_or(df, _f, _val, debug=args.debug)

    if args.crab:        df = filter_crab(df, data_dir, args.debug)
    if args.amr:         df = filter_amr(df, data_dir, args.amr, match_all=not args.any, debug=args.debug)
    if args.vir:         df = filter_vir(df, data_dir, args.vir, match_all=not args.any, debug=args.debug)
    if args.plasmid:     df = filter_plasmid(df, data_dir, args.plasmid, match_all=not args.any, debug=args.debug)

    if args.complete_only:      df = filter_complete(df, args.debug)
    if args.min_completeness:   df = filter_min_completeness(df, args.min_completeness, args.debug)
    if args.max_contamination:  df = filter_max_contamination(df, args.max_contamination, args.debug)
    if args.has_st:             df = filter_has_st(df, args.debug)
    if args.has_serotype:       df = filter_has_serotype(df, args.debug)
    if args.has_sra:
        if "sra_run" not in df.columns:
            log_warn("Column 'sra_run' not in data - rebuild the master TSV to use --has-sra")
        else:
            sra_mask = df["sra_run"].fillna("").astype(str).str.strip()
            df = df[(sra_mask != "") & (sra_mask != "NA")]
        debug_step("--has-sra", df, args.debug)

    # Boolean NOT (applied last: positive matches, minus exclusions)
    for _f in ("st", "serotype",
               "country", "continent", "region", "source", "host", "year",
               "super_group", "platform", "amr", "vir", "plasmid"):
        _val = getattr(args, "not_" + _f, None)
        if _val:
            df = apply_not(df, _f, _val, data_dir, debug=args.debug)
    if args.not_crab:
        df = apply_not(df, "crab", "", data_dir, debug=args.debug)

    # Count mode
    if args.count:
        print(f"{len(df):,}", flush=True)
        print_footer(args.quiet, count_mode=True)
        sys.exit(0)

    if len(df) == 0:
        log_zero()
        print_footer(args.quiet, count_mode=True)
        sys.exit(0)

    log_found(len(df))

    # Write output
    if args.output == "stdout" and len(formats) > 1:
        log_error("Please specify --output (-o) when requesting multiple formats.")
        sys.exit(1)

    if args.output == "stdout":
        print(serialize(df, formats[0]))
        if not args.quiet:
            print(f"{C.GRAY}    (streamed {len(df):,} rows to stdout · {formats[0]}){C.RESET}",
                  file=sys.stderr)
    else:
        paths = resolve_output_paths(args.output, formats)
        for fmt, path in paths.items():
            content = serialize(df, fmt)
            if fmt in SRA_FORMATS and not content.strip():
                log_warn(f"Skipping '{path}' - 0 {fmt} accessions in the selected rows")
                continue
            count = len(content.strip().split("\n")) if fmt in SRA_FORMATS else len(df)
            path.write_text(content)
            log_write(path, count, fmt)

    print_footer(args.quiet, count_mode=False)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
    except KeyboardInterrupt:
        print(f"\n{C.YELLOW}⚠️   Interrupted.{C.RESET}", file=sys.stderr)
        sys.exit(130)
