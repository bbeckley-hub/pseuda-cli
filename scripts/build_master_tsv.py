#!/usr/bin/env python3
"""
build_master_tsv.py - PSEUDA master table builder (v1).

Two-fold data architecture (ARGUS data-release model), same family shape
as the ABYSS builder:

  1. THIS BUILDER - merges ONLY core typing + metadata into the master:
       MLST  (Pasteur ST, status, confidence, allele profile)
     + PAst  (O serotype, coverage, hits, status)
     + metadata (country/region/continent/super-group, source, host,
       strain, year, platform, assembly QC incl. CheckM and BUSCO,
       BioSample/Project, provenance)

  2. GENE ANNOTATIONS - amr / vir / plasmid tables are NOT merged in.
     They stay standalone under data/gene_annotations/ and are joined by
     accession at query time, exactly as abyss_cli.py reads its modules.

  3. NO LINEAGE LAYER - PSEUDA has no lineage query by design. Species
     typing is Pasteur ST + PAst O serotype.

Merge universe: union of mlst + past + metadata accessions (ABYSS v2
model). Accessions typed in mlst/past but absent from metadata are kept
as typing-only rows and listed by name in the validation report.

gca_accession is dropped: in this dataset it is identical to accession.

Reads:  data/mlst/mlst_all.tsv
        data/past/past_all.tsv
        data/metadata/metadata.tsv
Writes: data/master/pseuda_all.tsv
        data/master/pseuda_manifest.json

Run from the repo root:   python3 scripts/build_master_tsv.py
"""

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

# ═══════════════════════════════════════════════════════════════════════
# MASTER SCHEMA - 46 columns
# ═══════════════════════════════════════════════════════════════════════
MASTER_COLUMNS = [
    # identity
    "accession", "gcf_accession", "biosample", "bioproject",
    # MLST typing (Pasteur scheme)
    "mlst_st", "mlst_status", "mlst_confidence", "mlst_allele_profile",
    # PAst O serotyping
    "past_o_serotype", "past_coverage", "past_hits", "past_status",
    # geography & epidemiology
    "country", "country_raw", "region", "continent", "super_group",
    "source", "source_raw", "host", "strain", "year",
    # platform & assembly quality
    "platform", "assembly_level", "genome_length", "contigs", "scaffolds",
    "contig_n50", "scaffold_n50", "gc_content",
    "checkm_completeness", "checkm_contamination", "checkm_marker_set",
    "busco_complete", "busco_single", "busco_duplicated",
    "busco_fragmented", "busco_missing", "busco_lineage",
    # provenance
    "seq_rel_date", "submitter", "refseq_category", "wgs_project",
    # SRA raw-read accessions
    "sra_run", "sra_experiment", "sra_sample",
]

# ── column aliases, first match with a non-empty value wins ──
MLST_ALIASES = {
    "accession":  ["accession", "Accession", "assembly_accession"],
    "st":         ["ST", "st", "st_pasteur", "Pasteur_ST"],
    "status":     ["MLST_Status", "mlst_status", "Status"],
    "confidence": ["Confidence", "confidence"],
    "profile":    ["Allele_Profile", "allele_profile", "Profile"],
}

PAST_ALIASES = {
    "accession": ["accession", "Accession"],
    "serotype":  ["O_Serotype", "o_serotype", "O_antigen", "serotype"],
    "coverage":  ["Coverage", "coverage"],
    "hits":      ["Hits", "hits"],
    "status":    ["Past_Status", "past_status", "Status"],
}
META_ALIASES = {
    "accession":      ["accession", "Accession"],
    "gcf_accession":  ["gcf_accession"],
    "country":        ["country"],
    "country_raw":    ["country_raw"],
    "region":         ["region"],
    "source":         ["source"],
    "source_raw":     ["source_raw"],
    "host":           ["host"],
    "strain":         ["strain"],
    "year":           ["year"],
    "biosample":      ["biosample"],
    "bioproject":     ["bioproject"],
    "sra_run":        ["sra_run"],
    "sra_experiment": ["sra_experiment"],
    "sra_sample":     ["sra_sample"],
    "assembly_level": ["assembly_level"],
    "seq_rel_date":   ["seq_rel_date"],
    "submitter":      ["submitter"],
    "refseq_category": ["refseq_category"],
    "wgs_project":    ["wgs_project"],
    "total_length":   ["total_length", "genome_length", "total_len", "length"],
    "n_contigs":      ["n_contigs", "contigs", "contig_count"],
    "n_scaffolds":    ["n_scaffolds", "scaffolds", "scaffold_count"],
    "n50_contig":     ["n50_contig", "contig_n50", "n50"],
    "n50_scaffold":   ["n50_scaffold", "scaffold_n50"],
    "gc_percent":     ["gc_percent", "gc", "gc_content", "gc_pct"],
    "checkm_completeness":  ["checkm_completeness", "checkm_comp"],
    "checkm_contamination": ["checkm_contamination", "checkm_contam"],
    "checkm_marker_set":    ["checkm_marker_set"],
    "busco_complete":   ["busco_complete"],
    "busco_single":     ["busco_single"],
    "busco_duplicated": ["busco_duplicated"],
    "busco_fragmented": ["busco_fragmented"],
    "busco_missing":    ["busco_missing"],
    "busco_lineage":    ["busco_lineage"],
    "sequencing_tech":  ["seq_tech", "sequencing_tech", "platform"],
}

# ═══════════════════════════════════════════════════════════════════════
# CLEANING / MAPPING TABLES - must stay byte-identical with the web
# generators and with pseuda_cli.py. CONTINENT and SUPER_GROUPS are ported
# verbatim from the ABYSS builder (same ARGUS family).
# ═══════════════════════════════════════════════════════════════════════
NA_VALUES = frozenset({
    "", "—", "-", "?", "NA", "ND", "N/A", "NONE", "NAN", "NULL",
    "NOT ASSIGNED", "NOT DETERMINED", "NOT COLLECTED", "NOT PROVIDED",
    "NOT APPLICABLE", "UNKNOWN", "MISSING",
})

CONTINENT = {
    "Algeria":"Africa","Angola":"Africa","Benin":"Africa","Botswana":"Africa",
    "Burkina Faso":"Africa","Burundi":"Africa","Cameroon":"Africa",
    "Cape Verde":"Africa","Central African Republic":"Africa","Chad":"Africa",
    "Comoros":"Africa","Congo":"Africa","DR Congo":"Africa",
    "Democratic Republic of the Congo":"Africa","Djibouti":"Africa",
    "Egypt":"Africa","Equatorial Guinea":"Africa","Eritrea":"Africa",
    "Eswatini":"Africa","Ethiopia":"Africa","Gabon":"Africa","Gambia":"Africa",
    "Ghana":"Africa","Guinea":"Africa","Guinea-Bissau":"Africa",
    "Ivory Coast":"Africa","Côte d'Ivoire":"Africa","Kenya":"Africa",
    "Lesotho":"Africa","Liberia":"Africa","Libya":"Africa","Madagascar":"Africa",
    "Malawi":"Africa","Mali":"Africa","Mauritania":"Africa","Mauritius":"Africa",
    "Morocco":"Africa","Mozambique":"Africa","Namibia":"Africa","Niger":"Africa",
    "Nigeria":"Africa","Rwanda":"Africa","Senegal":"Africa","Seychelles":"Africa",
    "Sierra Leone":"Africa","Somalia":"Africa","South Africa":"Africa",
    "South Sudan":"Africa","Sudan":"Africa","Tanzania":"Africa","Togo":"Africa",
    "Tunisia":"Africa","Uganda":"Africa","Zambia":"Africa","Zimbabwe":"Africa",
    "Afghanistan":"Asia","Armenia":"Asia","Azerbaijan":"Asia","Bahrain":"Asia",
    "Bangladesh":"Asia","Bhutan":"Asia","Brunei":"Asia","Cambodia":"Asia",
    "China":"Asia","Cyprus":"Asia","Georgia":"Asia","Hong Kong":"Asia",
    "India":"Asia","Indonesia":"Asia","Iran":"Asia","Iraq":"Asia",
    "Israel":"Asia","Japan":"Asia","Jordan":"Asia","Kazakhstan":"Asia",
    "Kuwait":"Asia","Kyrgyzstan":"Asia","Laos":"Asia","Lebanon":"Asia",
    "Macau":"Asia","Malaysia":"Asia","Maldives":"Asia","Mongolia":"Asia",
    "Myanmar":"Asia","Nepal":"Asia","North Korea":"Asia","Oman":"Asia",
    "Pakistan":"Asia","Palestine":"Asia","Philippines":"Asia","Qatar":"Asia",
    "Saudi Arabia":"Asia","Singapore":"Asia","South Korea":"Asia",
    "Sri Lanka":"Asia","Syria":"Asia","Taiwan":"Asia","Tajikistan":"Asia",
    "Thailand":"Asia","Timor-Leste":"Asia","Turkey":"Asia","Turkmenistan":"Asia",
    "United Arab Emirates":"Asia","Uzbekistan":"Asia","Vietnam":"Asia",
    "Yemen":"Asia",
    "Albania":"Europe","Andorra":"Europe","Austria":"Europe","Belarus":"Europe",
    "Belgium":"Europe","Bosnia and Herzegovina":"Europe","Bulgaria":"Europe",
    "Croatia":"Europe","Czechia":"Europe","Denmark":"Europe","Estonia":"Europe",
    "Finland":"Europe","France":"Europe","Germany":"Europe","Greece":"Europe",
    "Hungary":"Europe","Iceland":"Europe","Ireland":"Europe","Italy":"Europe",
    "Kosovo":"Europe","Latvia":"Europe","Liechtenstein":"Europe",
    "Lithuania":"Europe","Luxembourg":"Europe","Malta":"Europe","Moldova":"Europe",
    "Monaco":"Europe","Montenegro":"Europe","Netherlands":"Europe",
    "North Macedonia":"Europe","Norway":"Europe","Poland":"Europe",
    "Portugal":"Europe","Romania":"Europe","Russia":"Europe","San Marino":"Europe",
    "Serbia":"Europe","Slovakia":"Europe","Slovenia":"Europe","Spain":"Europe",
    "Sweden":"Europe","Switzerland":"Europe","Ukraine":"Europe",
    "United Kingdom":"Europe","Vatican City":"Europe",
    "Antigua and Barbuda":"North America","Bahamas":"North America",
    "Barbados":"North America","Belize":"North America","Canada":"North America",
    "Costa Rica":"North America","Cuba":"North America","Dominica":"North America",
    "Dominican Republic":"North America","El Salvador":"North America",
    "Grenada":"North America","Guatemala":"North America","Haiti":"North America",
    "Honduras":"North America","Jamaica":"North America","Mexico":"North America",
    "Nicaragua":"North America","Panama":"North America",
    "Puerto Rico":"North America","Saint Kitts and Nevis":"North America",
    "Saint Lucia":"North America","Trinidad and Tobago":"North America",
    "United States":"North America",
    "Argentina":"South America","Bolivia":"South America","Brazil":"South America",
    "Chile":"South America","Colombia":"South America","Ecuador":"South America",
    "Guyana":"South America","Paraguay":"South America","Peru":"South America",
    "Suriname":"South America","Uruguay":"South America","Venezuela":"South America",
    "Australia":"Oceania","Fiji":"Oceania","Kiribati":"Oceania",
    "Marshall Islands":"Oceania","Micronesia":"Oceania","Nauru":"Oceania",
    "New Zealand":"Oceania","Palau":"Oceania","Papua New Guinea":"Oceania",
    "Samoa":"Oceania","Solomon Islands":"Oceania","Tonga":"Oceania",
    "Tuvalu":"Oceania","Vanuatu":"Oceania",
    "Greenland":"North America","Gaza Strip":"Asia",
    "West Bank":"Asia","Guernsey":"Europe","Jersey":"Europe",
    "Isle of Man":"Europe","Reunion":"Africa",
}

# Country spellings seen in fresh NCBI metadata that differ from the
# CONTINENT keys; resolved before the continent lookup.
COUNTRY_ALIASES = {
    "USA": "United States",
    "UK": "United Kingdom",
    "UAE": "United Arab Emirates",
    "Viet Nam": "Vietnam",
    "Burma": "Myanmar",
    "Swaziland": "Eswatini",
    "Czech Republic": "Czechia",
    "Macedonia": "North Macedonia",
    "East Timor": "Timor-Leste",
    "Macao": "Macau",
    "The Gambia": "Gambia",
    "Republic of the Congo": "Congo",
    "Cote d'Ivoire": "Ivory Coast",
    "Cabo Verde": "Cape Verde",
    "Türkiye": "Turkey",
    "Vatican": "Vatican City",
    "Russian Federation": "Russia",
    "Tokyo": "Japan",
}

SUPER_GROUPS = {
    "respiratory":            "Clinical · ICU",
    "blood":                  "Clinical · ICU",
    "catheter/device":        "Clinical · ICU",
    "healthcare setting":     "Clinical · ICU",
    "skin/wound":             "Clinical · other",
    "urinary":                "Clinical · other",
    "gastrointestinal":       "Clinical · other",
    "clinical (unspecified)": "Clinical · other",
    "tissue (unspecified)":   "Clinical · other",
    "bodily fluid":           "Clinical · other",
    "nasal/screening":        "Clinical · other",
    "oral":                   "Clinical · other",
    "bone/joint":             "Clinical · other",
    "csf":                    "Clinical · other",
    "aspirate":               "Clinical · other",
    "ot":                     "Clinical · other",
    "operating theatre":      "Clinical · other",
    "surveillance":           "Surveillance",
    "environmental":          "Environmental",
    "food":                   "Food",
    "animal/livestock":       "Animal",
    "culture/lab":            "Lab",
    "ear":                    "Clinical · other",
    "ocular":                 "Clinical · other",
    "genital":                "Clinical · other",
}

PLATFORM_TOKENS = [
    ("ILLUMINA",          "Illumina"),
    ("OXFORD_NANOPORE",   "Oxford Nanopore"),
    ("NANOPORE",          "Oxford Nanopore"),
    ("PACBIO",            "PacBio"),
    ("ION_TORRENT",       "Ion Torrent"),
    ("ION_PGM",           "Ion Torrent"),
    ("ION",               "Ion Torrent"),
    ("ABI_SOLID",         "SOLiD"),
    ("BGISEQ",            "BGI"),
    ("DNBSEQ",            "BGI"),
    ("CAPILLARY",         "Capillary"),
    ("LS454",             "454"),
    ("COMPLETE_GENOMICS", "Complete Genomics"),
    ("ELEMENT",           "Element AVITI"),
]


# ═══════════════════════════════════════════════════════════════════════
# CLEANING
# ═══════════════════════════════════════════════════════════════════════
def clean_st(raw):
    """'549' → 'ST549'; 'ST549' stays; UNKNOWN/missing → ''."""
    s = str(raw or "").strip()
    if not s or s.upper() in NA_VALUES:
        return ""
    m = re.match(r"^ST\s*(\d+)$", s, re.I)
    if m:
        return f"ST{m.group(1)}"
    if re.match(r"^\d+$", s):
        return f"ST{s}"
    return s


def clean_str(raw):
    s = str(raw or "").strip()
    if not s or s.upper() in NA_VALUES:
        return ""
    return s


def clean_conf(raw):
    """Confidence: strip trailing '?' ('Trusted?' → 'Trusted')."""
    s = clean_str(raw)
    return s.rstrip("?").strip()


def clean_num(raw):
    s = str(raw or "").strip().rstrip("%").strip()
    if not s or s.upper() in NA_VALUES:
        return ""
    return s


def norm_platform(raw):
    """'ILLUMINA' → 'Illumina'; 'Ion PGM' → 'Ion Torrent'; unknown passes through."""
    v = clean_str(raw)
    if not v:
        return ""
    u = v.upper()
    for token, label in PLATFORM_TOKENS:
        if token in u:
            return label
    return v


def normalize_acc(raw):
    """Strip file suffixes and isolate the GCA/GCF accession part."""
    s = str(raw or "").strip()
    for ext in (".fna", ".fasta", ".fa", ".gz"):
        if s.endswith(ext):
            s = s[: -len(ext)]
    m = re.match(r"^(GC[AF]_\d+\.\d+)", s)
    return m.group(1) if m else s


# ═══════════════════════════════════════════════════════════════════════
# TSV READERS
# ═══════════════════════════════════════════════════════════════════════
def read_tsv_rows(path):
    """Read a TSV. Returns (rows as dicts, header list, ragged as
    [(lineno, n_fields, expected)]). Ragged rows are SKIPPED and reported -
    a short row shifts every later field left by one, which corrupts data
    without any error."""
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f, delimiter="\t")
        try:
            header = next(reader)
        except StopIteration:
            return [], [], []
        header = [h.replace("\ufeff", "").strip() for h in header]
        normalized_header = []
        for name in header:
            if re.fullmatch(r"sra_run.*?sra_experiment", name.strip()):
                normalized_header.extend(["sra_run", "sra_experiment"])
            else:
                normalized_header.append(name)
        header = normalized_header
        ncol = len(header)
        rows, ragged = [], []
        for lineno, raw in enumerate(reader, start=2):
            if not raw or all(v.strip() == "" for v in raw):
                continue
            if len(raw) != ncol:
                ragged.append((lineno, len(raw), ncol))
                continue
            rows.append(dict(zip(header, raw)))
        return rows, header, ragged


def build_lookup(header):
    return {h.strip().lower(): h for h in header}


def getf(row, lut, *aliases):
    for a in aliases:
        key = lut.get(a.lower())
        if key is not None:
            v = (row.get(key) or "").strip()
            if v:
                return v
    return ""


def resolve_aliases(alias_map, header):
    """Which alias actually exists in this file's header; None if unresolved."""
    lut = build_lookup(header)
    resolved = {}
    for canon, alts in alias_map.items():
        resolved[canon] = next((a for a in alts if a.lower() in lut), None)
    return resolved


def _cells(row, lut, res, canon, cleaner):
    """clean field canon via its resolved alias (or '' if unresolved)."""
    a = res[canon]
    return cleaner(getf(row, lut, *(a and [a] or [])))


# ═══════════════════════════════════════════════════════════════════════
# LOADERS
# ═══════════════════════════════════════════════════════════════════════
def load_mlst(path):
    rows, header, ragged = read_tsv_rows(path)
    res = resolve_aliases(MLST_ALIASES, header)
    lut = build_lookup(header)
    missing = [c for c, a in res.items() if a is None]
    if missing:
        print(f"   ⚠️  mlst_all.tsv: columns not found (left empty): {', '.join(missing)}")
    out, dups = {}, Counter()
    for r in rows:
        acc = normalize_acc(_cells(r, lut, res, "accession", clean_str))
        if not acc:
            continue
        if acc in out:
            dups[acc] += 1
            continue
        out[acc] = {
            "st":         clean_st(_cells(r, lut, res, "st", clean_str)),
            "status":     clean_str(_cells(r, lut, res, "status", clean_str)),
            "confidence": clean_conf(_cells(r, lut, res, "confidence", clean_str)),
            "profile":    clean_str(_cells(r, lut, res, "profile", clean_str)),
        }
    return out, dups, ragged, len(rows)


def load_past(path):
    rows, header, ragged = read_tsv_rows(path)
    res = resolve_aliases(PAST_ALIASES, header)
    lut = build_lookup(header)
    missing = [c for c, a in res.items() if a is None]
    if missing:
        print(f"   ⚠️  past_all.tsv: columns not found (left empty): {', '.join(missing)}")
    out, dups = {}, Counter()
    for r in rows:
        acc = normalize_acc(_cells(r, lut, res, "accession", clean_str))
        if not acc:
            continue
        if acc in out:
            dups[acc] += 1
            continue
        out[acc] = {
            "serotype": clean_str(_cells(r, lut, res, "serotype", clean_str)),
            "coverage": clean_num(_cells(r, lut, res, "coverage", clean_str)),
            "hits":     clean_num(_cells(r, lut, res, "hits", clean_str)),
            "status":   clean_str(_cells(r, lut, res, "status", clean_str)),
        }
    return out, dups, ragged, len(rows)


def load_metadata(path):
    rows, header, ragged = read_tsv_rows(path)
    res = resolve_aliases(META_ALIASES, header)
    lut = build_lookup(header)
    missing = [c for c, a in res.items() if a is None]
    if missing:
        print(f"   ⚠️  metadata.tsv: columns not found (left empty): {', '.join(missing)}")
    out, dups = {}, Counter()
    for r in rows:
        acc = normalize_acc(_cells(r, lut, res, "accession", clean_str))
        if not acc:
            continue
        if acc in out:
            dups[acc] += 1
            continue
        out[acc] = {canon: _cells(r, lut, res, canon, clean_str)
                    for canon in META_ALIASES if canon != "accession"}
    return out, dups, ragged, len(rows)


# ═══════════════════════════════════════════════════════════════════════
# MERGE + REPORT
# ═══════════════════════════════════════════════════════════════════════
def merge(mlst, past, meta):
    all_accs = sorted(set(mlst) | set(past) | set(meta))
    rows, no_meta = [], []
    for acc in all_accs:
        m, p, d = mlst.get(acc, {}), past.get(acc, {}), meta.get(acc, {})

        row = {c: "" for c in MASTER_COLUMNS}
        row.update({
            "accession": acc,
            "gcf_accession": d.get("gcf_accession", ""),
            "biosample": d.get("biosample", ""),
            "bioproject": d.get("bioproject", ""),
            "mlst_st": m.get("st", ""),
            "mlst_status": m.get("status", ""),
            "mlst_confidence": m.get("confidence", ""),
            "mlst_allele_profile": m.get("profile", ""),
            "past_o_serotype": p.get("serotype", ""),
            "past_coverage": p.get("coverage", ""),
            "past_hits": p.get("hits", ""),
            "past_status": p.get("status", ""),
            "country": d.get("country", ""),
            "country_raw": d.get("country_raw", ""),
            "region": d.get("region", ""),
            "continent": (CONTINENT.get(
                              COUNTRY_ALIASES.get(d["country"], d["country"]),
                              "Other")
                          if d.get("country") else ""),
            "super_group": (SUPER_GROUPS.get(d["source"].lower(), "Other")
                            if d.get("source") else ""),
            "source": d.get("source", ""),
            "source_raw": d.get("source_raw", ""),
            "host": d.get("host", ""),
            "strain": d.get("strain", ""),
            "year": d.get("year", ""),
            "platform": norm_platform(d.get("sequencing_tech", "")),
            "assembly_level": d.get("assembly_level", ""),
            "genome_length": d.get("total_length", ""),
            "contigs": d.get("n_contigs", ""),
            "scaffolds": d.get("n_scaffolds", ""),
            "contig_n50": d.get("n50_contig", ""),
            "scaffold_n50": d.get("n50_scaffold", ""),
            "gc_content": d.get("gc_percent", ""),
            "checkm_completeness": d.get("checkm_completeness", ""),
            "checkm_contamination": d.get("checkm_contamination", ""),
            "checkm_marker_set": d.get("checkm_marker_set", ""),
            "busco_complete": d.get("busco_complete", ""),
            "busco_single": d.get("busco_single", ""),
            "busco_duplicated": d.get("busco_duplicated", ""),
            "busco_fragmented": d.get("busco_fragmented", ""),
            "busco_missing": d.get("busco_missing", ""),
            "busco_lineage": d.get("busco_lineage", ""),
            "seq_rel_date": d.get("seq_rel_date", ""),
            "submitter": d.get("submitter", ""),
            "refseq_category": d.get("refseq_category", ""),
            "wgs_project": d.get("wgs_project", ""),
            "sra_run": d.get("sra_run", ""),
            "sra_experiment": d.get("sra_experiment", ""),
            "sra_sample": d.get("sra_sample", ""),
        })
        if not d:
            no_meta.append(acc)
        rows.append(row)
    return rows, no_meta


def report(rows, mlst, past, meta, mcount, pcount, dcount, no_meta):
    total = len(rows)
    if not total:
        return
    st_c    = Counter(r["mlst_st"] for r in rows if r["mlst_st"])
    sero_c  = Counter(r["past_o_serotype"] for r in rows if r["past_o_serotype"])
    cont_c  = Counter(r["continent"] for r in rows)
    plat_c  = Counter(r["platform"] for r in rows)
    super_c = Counter(r["super_group"] for r in rows)

    def pct(n):
        return f"{n / total * 100:.1f}%"

    print("\n" + "═" * 64)
    print("VALIDATION REPORT")
    print("═" * 64)
    print(f"   Input rows:           mlst={mcount:,}  past={pcount:,}  metadata={dcount:,}")
    print(f"   Merged accessions:    {total:,} (union)")
    print(f"   Metadata but no ST:   {sum(1 for r in rows if r['genome_length'] and not r['mlst_st']):,}")
    print(f"   Metadata but no sero: {sum(1 for r in rows if r['genome_length'] and not r['past_o_serotype']):,}")
    print(f"   ST coverage:          {pct(sum(1 for r in rows if r['mlst_st']))}")
    print(f"   Serotype coverage:    {pct(sum(1 for r in rows if r['past_o_serotype']))}")
    print(f"   Country coverage:     {pct(sum(1 for r in rows if r['country']))}")
    print(f"   Continent coverage:   {pct(sum(1 for r in rows if r['continent'] and r['continent'] != 'Other'))}")
    print(f"   Source coverage:      {pct(sum(1 for r in rows if r['source']))}")
    print(f"   Platform coverage:    {pct(sum(1 for r in rows if r['platform']))}")
    print(f"   CheckM coverage:      {pct(sum(1 for r in rows if r['checkm_completeness']))}")
    print(f"   BUSCO coverage:       {pct(sum(1 for r in rows if r['busco_complete']))}")
    print(f"   SRA coverage:         {pct(sum(1 for r in rows if r['sra_run']))}")
    if no_meta:
        print(f"   ⚠️  {len(no_meta)} typed accessions have NO metadata row "
              f"(kept as typing-only rows):")
        for a in no_meta[:10]:
            print(f"       {a}")
        if len(no_meta) > 10:
            print(f"       … (+{len(no_meta) - 10} more)")
    cont_ok  = [(k, v) for k, v in cont_c.most_common() if k]
    plat_ok  = [(k, v) for k, v in plat_c.most_common(8) if k]
    super_ok = [(k, v) for k, v in super_c.most_common(8) if k]
    print("   Continents:           " +
          "  ".join(f"{k}={v:,}" for k, v in cont_ok))
    print("   Platforms (top 8):    " +
          "  ".join(f"{k}={v:,}" for k, v in plat_ok))
    print("   Super-groups:         " +
          "  ".join(f"{k}={v:,}" for k, v in super_ok))
    print("   Top STs:              " +
          "  ".join(f"{k}={v:,}" for k, v in st_c.most_common(5)))
    print("   Top O serotypes:      " +
          "  ".join(f"{k}={v:,}" for k, v in sero_c.most_common(8)))
    unmatched_cont = sum(1 for r in rows
                         if r["continent"] == "Other")
    if unmatched_cont:
        samples = sorted({r["country"] for r in rows
                          if r["continent"] == "Other"})[:5]
        print(f"   ⚠️  {unmatched_cont:,} rows have a country outside the "
              f"CONTINENT map (→ 'Other'); first few: {samples}")
    unknown_super = super_c.get("Other", 0)
    if unknown_super:
        samples = [r["source"] for r in rows if r["super_group"] == "Other"][:5]
        print(f"   ⚠️  {unknown_super:,} rows have a source outside SUPER_GROUPS "
              f"(→ 'Other'); first few: {samples}")

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ═══════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════
def main():
    script_dir = Path(__file__).resolve().parent
    default_root = script_dir.parent if (script_dir.parent / "data").exists() \
        else Path(".")

    ap = argparse.ArgumentParser(description="Build the PSEUDA master TSV (v1)")
    ap.add_argument("--data-root", default=str(default_root),
                    help="directory containing data/ (default: repo root)")
    ap.add_argument("--mlst", default=None,
                    help="default: <data-root>/data/mlst/mlst_all.tsv")
    ap.add_argument("--past", default=None,
                    help="default: <data-root>/data/past/past_all.tsv")
    ap.add_argument("--metadata", default=None,
                    help="default: <data-root>/data/metadata/metadata.tsv")
    ap.add_argument("--out", default=None,
                    help="default: <data-root>/data/master/pseuda_all.tsv")
    args = ap.parse_args()

    root = Path(args.data_root)
    mlst_path = Path(args.mlst) if args.mlst else root / "data/mlst/mlst_all.tsv"
    past_path = Path(args.past) if args.past else root / "data/past/past_all.tsv"
    meta_path = Path(args.metadata) if args.metadata else root / "data/metadata/metadata.tsv"
    out_path = Path(args.out) if args.out else root / "data/master/pseuda_all.tsv"
    manifest_path = out_path.parent / "pseuda_manifest.json"

    print("═" * 64)
    print("PSEUDA MASTER TABLE BUILDER (v1 - typing + metadata, no genes)")
    print("═" * 64)

    if not mlst_path.exists():
        sys.exit(f"❌ Required file missing: {mlst_path}")
    if not past_path.exists():
        sys.exit(f"❌ Required file missing: {past_path}")
    if not meta_path.exists():
        print("⚠️  metadata file missing - building typing-only master")

    print(f"📖 {mlst_path}")
    mlst, mdup, mrag, mcount = load_mlst(mlst_path)
    print(f"   {len(mlst):,} unique accessions ({mcount:,} rows)")
    if mdup:
        print(f"   ⚠️  {len(mdup)} duplicate MLST accessions ignored (kept first)")
    if mrag:
        print(f"   ⚠️  {len(mrag)} RAGGED MLST rows skipped, e.g. {mrag[:3]}")

    print(f"📖 {past_path}")
    pp, pdup, prag, pcount = load_past(past_path)
    print(f"   {len(pp):,} unique accessions ({pcount:,} rows)")
    if pdup:
        print(f"   ⚠️  {len(pdup)} duplicate PAst accessions ignored (kept first)")
    if prag:
        print(f"   ⚠️  {len(prag)} RAGGED PAst rows skipped, e.g. {prag[:3]}")

    if meta_path.exists():
        print(f"📖 {meta_path}")
        dd, ddup, drag, dcount = load_metadata(meta_path)
        print(f"   {len(dd):,} unique accessions ({dcount:,} rows)")
        if ddup:
            print(f"   ⚠️  {len(ddup)} duplicate metadata accessions ignored")
        if drag:
            print(f"   ⚠️  {len(drag)} RAGGED metadata rows skipped, e.g. {drag[:3]}")
            bad = sorted({ln for ln, nf, exp in drag})
            print(f"      → fix these in the metadata pipeline; line numbers: "
                  f"{', '.join(map(str, bad[:10]))}"
                  + (f" … (+{len(bad) - 10} more)" if len(bad) > 10 else ""))
    else:
        print("⚠️  metadata missing")
        dd, ddup, drag, dcount = {}, Counter(), [], 0

    print("🔗 Merging…")
    rows, no_meta = merge(mlst, pp, dd)
    if not rows:
        sys.exit("❌ No rows merged - nothing written")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(MASTER_COLUMNS)
        for r in rows:
            w.writerow([r[c] for c in MASTER_COLUMNS])

    report(rows, mlst, pp, dd, mcount, pcount, dcount, no_meta)

    digest = sha256_of(out_path)
    size_mb = out_path.stat().st_size / 1024 / 1024

    manifest = {
        "dataset": "pseuda",
        "schema": "v1",
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "rows": len(rows),
        "columns": len(MASTER_COLUMNS),
        "sha256": digest,
        "source_files": {
            str(p): sha256_of(p) for p in (mlst_path, past_path, meta_path)
            if p.exists()
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n",
                             encoding="utf-8")

    print("\n✅ Written: " + str(out_path) +
          f"  ({size_mb:.1f} MB, {len(rows):,} rows × {len(MASTER_COLUMNS)} cols)")
    print(f"✅ Manifest: {manifest_path}")
    print(f"   sha256: {digest}")
    print(f"\nVerify column count:  head -n 1 {out_path} | awk -F'\\t' '{{print NF}}'   # expect {len(MASTER_COLUMNS)}")


if __name__ == "__main__":
    main()
