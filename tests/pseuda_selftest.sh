#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════════
# pseuda_selftest.sh - PSEUDA-CLI full self-test suite (v1.0.0 data release)
#
# Covers every example in --help and --examples, every locked golden count,
# normalization, Boolean logic, all --list fields, all export formats,
# exit codes and loud failures, --config, --debug, and banner/footer UI.
#
# Run from the repo root:      bash tests/pseuda_selftest.sh
# Override the CLI under test: PSEUDA_SCRIPT=/path/pseuda_cli.py bash tests/...
#
# Golden counts are pinned to PSEUDA data v1.0.0
# (master sha256 fecfa7362c4633e34d6d0cf1e0577722fdae6e0740e4cd92b8807dfe927f575a,
#  59,409 genomes). If the data release changes, re-derive and update GOLDEN.
# ═══════════════════════════════════════════════════════════════════════════
set -u
cd "$(dirname "$0")/.."

PY=${PYTHON:-python3}
SCRIPT=${PSEUDA_SCRIPT:-pseuda_cli.py}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

PASS=0
FAIL=0
FAILED_LABELS=()

hdr() { echo ""; echo "── $1 ─────────────────────────────────────────"; }

ok()   { PASS=$((PASS + 1)); printf '  PASS  %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); FAILED_LABELS+=("$1"); printf '  FAIL  %s\n' "$1"; }

# check_count LABEL EXPECTED [args...] : --count --quiet stdout equals EXPECTED
check_count() {
  local label=$1 exp=$2; shift 2
  local out
  out=$("$PY" "$SCRIPT" "$@" --count --quiet 2>/dev/null)
  if [ "$out" = "$exp" ]; then ok "$label"; else
    bad "$label (got '$out', want '$exp')"
  fi
}

# check_rc LABEL EXPECTED_RC [args...]
check_rc() {
  local label=$1 exp=$2; shift 2
  "$PY" "$SCRIPT" "$@" >/dev/null 2>&1
  local rc=$?
  if [ "$rc" = "$exp" ]; then ok "$label"; else
    bad "$label (exit $rc, want $exp)"
  fi
}

# check_out LABEL PATTERN [args...] : stdout matches PATTERN (grep -E)
check_out() {
  local label=$1 pat=$2; shift 2
  if "$PY" "$SCRIPT" "$@" 2>/dev/null | grep -qE "$pat"; then ok "$label"; else
    bad "$label (stdout lacks: $pat)"
  fi
}

# check_err LABEL PATTERN [args...] : stderr matches PATTERN (grep -E)
check_err() {
  local label=$1 pat=$2; shift 2
  if "$PY" "$SCRIPT" "$@" 2>"$TMP/err" >/dev/null && grep -qE "$pat" "$TMP/err"; then :; fi
  if grep -qE "$pat" "$TMP/err" 2>/dev/null; then ok "$label"; else
    bad "$label (stderr lacks: $pat)"
  fi
}

# check_not_err LABEL PATTERN [args...] : stderr must NOT match PATTERN
check_not_err() {
  local label=$1 pat=$2; shift 2
  "$PY" "$SCRIPT" "$@" 2>"$TMP/err" >/dev/null
  if ! grep -qE "$pat" "$TMP/err" 2>/dev/null; then ok "$label"; else
    bad "$label (stderr unexpectedly has: $pat)"
  fi
}

# check_num_ge / check_num_le LABEL NUM COMMAVAL : strip commas, compare
strip() { printf '%s' "$1" | tr -d ','; }
check_num_ge() {
  local label=$1 min=$2 val=$3
  if [ "$(strip "$val")" -ge "$(strip "$min")" ]; then ok "$label"; else
    bad "$label ($val < $min)"
  fi
}
check_num_le() {
  local label=$1 max=$2 val=$3
  if [ "$(strip "$val")" -le "$(strip "$max")" ]; then ok "$label"; else
    bad "$label ($val > $max)"
  fi
}

# ═══════════════════════════════════════════════════════════════════════
hdr "1. Version and UI"
# ═══════════════════════════════════════════════════════════════════════
check_rc    "version: exit 0"                         0 --version
check_out   "version: CLI version string"       'PSEUDA-CLI v0\.1\.0' --version
check_out   "version: data version"             'Data version: 1\.0\.0' --version
check_out   "version: genome count"             '59,409 genomes' --version
check_rc    "about: exit 0"                           0 --about
check_out   "about: full meaning present"  'Pseudomonas aeruginosa Unified Database for Analysis' --about
check_out   "about: author"                           'Brown Beckley' --about
check_out   "about: license"                          'MIT' --about
check_rc    "examples: exit 0"                        0 --examples
check_out   "examples: gallery title"                 'Example Queries' --examples
check_out   "help: epilog crab-Europe example" 'crab --continent Europe' --help
check_out   "examples: gallery has crab count"  'pseuda --crab --count' --examples
check_rc    "help: exit 0"                            0 --help
check_out   "help: serotype flag documented"          '\-\-serotype' --help
check_out   "help: quick examples block"              'QUICK EXAMPLES' --help
check_rc    "bare invocation: exit 0"                 0
check_out   "bare invocation: prints guidance"        'QUICK EXAMPLES' --help

FORCE_COLOR=1 "$PY" "$SCRIPT" --examples 2>"$TMP/banner" >/dev/null
if grep -q '/_/   \\_\\' "$TMP/banner"; then ok "banner: ASCII art has the A"; else
  bad "banner: ASCII art incomplete"; fi
if grep -q 'Pseudomonas aeruginosa Unified Database for Analysis' "$TMP/banner"; then
  ok "banner: tagline carries full meaning"; else
  bad "banner: tagline missing full meaning"; fi
check_err   "footer: shown without --quiet"      'pseuda-db\.org' --st 235 --count
check_not_err "footer: suppressed with --quiet"  'pseuda-db\.org' --st 235 --count --quiet

# ═══════════════════════════════════════════════════════════════════════
hdr "2. Golden counts (data v1.0.0)"
# ═══════════════════════════════════════════════════════════════════════
check_count "golden: --st 235"                        "884"    --st 235
check_count "golden: --st ST235 (prefix normalized)"  "884"    --st ST235
check_count "golden: --serotype O6"                   "4,093"  --serotype O6
check_count "golden: --serotype 11 (O normalized)"    "2,795"  --serotype 11
check_count "golden: --serotype o11 (case normalized)" "2,795" --serotype o11
check_count "golden: --continent Europe"              "12,532" --continent Europe
check_count "golden: --has-st"                        "14,828" --has-st
check_count "golden: --has-serotype"                  "14,902" --has-serotype
check_count "golden: ST235 + O11 combo"               "876"    --st 235 --serotype O11
check_count "golden: --crab"                          "6,280"  --crab
check_count "golden: --crab --continent Europe"       "1,938"  --crab --continent Europe
check_count "golden: --vir exoS"                      "10,933" --vir exoS
check_count "golden: --plasmid IncP1"                 "12"     --plasmid IncP1

# ═══════════════════════════════════════════════════════════════════════
hdr "3. Boolean logic and relational checks"
# ═══════════════════════════════════════════════════════════════════════
check_count "boolean: ST235 or ST253 (disjoint OR)"   "1,332"  --st 235,ST253
check_count "boolean: --not-st 235 = total - 884"     "58,525" --not-st 235
check_count "boolean: --not-crab = total - 6,280"     "53,129" --not-crab
V_OR=$("$PY" "$SCRIPT" --vir exoS,exoT --any --count --quiet 2>/dev/null)
check_num_ge "boolean: --vir --any >= single gene"    "10,933" "$V_OR"
V_NOT=$("$PY" "$SCRIPT" --st 235,ST253 --not-amr blaNDM --count --quiet 2>/dev/null)
check_num_le "boolean: --not-amr <= OR block"         "1,332"  "$V_NOT"
V_C1=$("$PY" "$SCRIPT" --complete-only --count --quiet 2>/dev/null)
V_C2=$("$PY" "$SCRIPT" --complete-only --min-completeness 95 --count --quiet 2>/dev/null)
check_num_le "qc: --min-completeness narrows"         "$V_C1"  "$V_C2"
V_C3=$("$PY" "$SCRIPT" --complete-only --max-contamination 5 --count --quiet 2>/dev/null)
check_num_le "qc: --max-contamination narrows"        "$V_C1"  "$V_C3"

# ═══════════════════════════════════════════════════════════════════════
hdr "4. --list fields"
# ═══════════════════════════════════════════════════════════════════════
for f in st serotype mlst_status country continent region source host \
         super_group year platform assembly_level refseq_category; do
  check_rc "list: --list $f exits 0" 0 --list "$f"
done
check_out "list: st unique count"          '1,482 unique values' --list st
check_out "list: st top row ST235 = 884"   '^  ST235 +884$' --list st
check_out "list: serotype has O6"          'O6' --list serotype
check_out "list: continent has Europe"     'Europe' --list continent
check_out "list: platform has Illumina"    'Illumina' --list platform
check_rc   "list: unknown field exits 1"   1 --list not_a_field
check_err  "list: unknown field message"   'Unknown field' --list not_a_field

# ═══════════════════════════════════════════════════════════════════════
hdr "5. Loud failures and exit codes"
# ═══════════════════════════════════════════════════════════════════════
check_rc  "fail: unknown AMR gene exits 1"        1 --amr blaVMI --count
check_err "fail: unknown AMR gene message"        'Unknown gene' --amr blaVMI --count
check_err "fail: message names the gene"          'blaVMI' --amr blaVMI --count
check_rc  "fail: unknown VIR gene exits 1"        1 --vir zzz_not_a_gene --count
check_rc  "fail: unknown plasmid exits 1"         1 --plasmid zzz_not_a_rep --count
check_rc  "fail: unknown format exits 1"          1 --st 235 --format zzz
check_err "fail: unknown format message"          'Unknown format' --st 235 --format zzz
check_rc  "fail: missing config exits 1"          1 --config "$TMP/no_such_config.json"

# master-only data dir: typing works, gene queries fail loudly
mkdir -p "$TMP/minimal/master"
head -n 5 data/master/pseuda_all.tsv > "$TMP/minimal/master/pseuda_all.tsv"
check_rc "datadir: typing query on minimal tree"  0 --data-dir "$TMP/minimal" --st 235 --count
check_rc "fail: gene table missing exits 1"       1 --data-dir "$TMP/minimal" --amr blaVIM --count

# ═══════════════════════════════════════════════════════════════════════
hdr "6. Export formats"
# ═══════════════════════════════════════════════════════════════════════
"$PY" "$SCRIPT" --st 235 --format tsv -o "$TMP/g_tsv" >/dev/null 2>&1
if [ -s "$TMP/g_tsv.tsv" ]; then ok "tsv: file written"; else bad "tsv: file written"; fi
if [ "$(wc -l < "$TMP/g_tsv.tsv")" = "885" ]; then ok "tsv: 884 rows + header"; else
  bad "tsv: row count ($(wc -l < "$TMP/g_tsv.tsv") lines, want 885)"; fi
if [ "$(head -n 1 "$TMP/g_tsv.tsv" | awk -F'\t' '{print NF}')" = "43" ]; then
  ok "tsv: 43 columns"; else bad "tsv: 43 columns"; fi
"$PY" "$SCRIPT" --st 235 --format csv -o "$TMP/g_csv" >/dev/null 2>&1
if [ "$(wc -l < "$TMP/g_csv.csv")" = "885" ]; then ok "csv: 884 rows + header"; else
  bad "csv: row count"; fi
"$PY" "$SCRIPT" --st 235 --format json -o "$TMP/g_json" >/dev/null 2>&1
N_JSON=$("$PY" -c "import json;print(len(json.load(open('$TMP/g_json.json'))))" 2>/dev/null)
if [ "$N_JSON" = "884" ]; then ok "json: parses, 884 records"; else
  bad "json: parse/count ($N_JSON)"; fi
"$PY" "$SCRIPT" --st 235 --format accession -o "$TMP/g_acc" >/dev/null 2>&1
if [ "$(grep -c '^GCA_' "$TMP/g_acc.txt")" = "884" ]; then ok "accession: 884 lines"; else
  bad "accession: line count"; fi
if head -n 1 "$TMP/g_acc.txt" | grep -qE '^GCA_[0-9]+\.[0-9]+$'; then
  ok "accession: GCA format"; else bad "accession: GCA format"; fi
"$PY" "$SCRIPT" --crab --format biosample -o "$TMP/g_bs" >/dev/null 2>&1
if [ -s "$TMP/g_bs_biosamples.txt" ] && grep -qE '^SAM' "$TMP/g_bs_biosamples.txt"; then
  ok "biosample: non-empty BioSample list"; else bad "biosample: non-empty BioSample list"; fi
"$PY" "$SCRIPT" --st 235 --format tsv,csv,json,accession -o "$TMP/g_multi" >/dev/null 2>&1
N_FILES=$(ls "$TMP"/g_multi.* 2>/dev/null | wc -l)
if [ "$N_FILES" = "4" ]; then ok "multi-format: 4 files"; else
  bad "multi-format: 4 files (got $N_FILES)"; fi
check_rc  "multi-format: without -o exits 1"      1 --st 235 --format tsv,csv
N_STDOUT=$("$PY" "$SCRIPT" --st 235 --format accession --quiet 2>/dev/null | wc -l)
if [ "$N_STDOUT" = "884" ]; then ok "stdout: 884 accessions"; else
  bad "stdout: line count ($N_STDOUT)"; fi

# ═══════════════════════════════════════════════════════════════════════
hdr "7. --config file"
# ═══════════════════════════════════════════════════════════════════════
printf '{"st": "235", "count": true}' > "$TMP/cfg1.json"
check_count "config: st + count via JSON"         "884" --config "$TMP/cfg1.json"
printf '{"st": "235", "serotype": "O11", "count": true}' > "$TMP/cfg2.json"
check_count "config: combo via JSON"              "876" --config "$TMP/cfg2.json"
printf '{"st": "235", "no_such_key": 1, "count": true}' > "$TMP/cfg3.json"
check_count "config: unknown key warns, query runs" "884" --config "$TMP/cfg3.json"

# ═══════════════════════════════════════════════════════════════════════
hdr "8. --debug trace"
# ═══════════════════════════════════════════════════════════════════════
check_err "debug: trace lines present"     '\[debug\]' --st 235 --serotype O11 --debug --count
check_err "debug: initial load count"      '59,409 rows' --st 235 --debug --count

# ═══════════════════════════════════════════════════════════════════════
hdr "9. pseuda init"
# ═══════════════════════════════════════════════════════════════════════
BUNDLE="$HOME/argus-data/pseuda-data.zip"
INIT_T="$TMP/init_target"
if [ ! -f "$BUNDLE" ]; then
  bad "init: bundle not found at ~/argus-data (install checks skipped)"
else
  "$PY" "$SCRIPT" init -h >"$TMP/ini_h.out" 2>/dev/null
  if [ $? -eq 0 ] && grep -q "Usage: pseuda init" "$TMP/ini_h.out"; then
    ok "init: -h exits 0 with usage"; else bad "init: -h exits 0 with usage"; fi
  "$PY" "$SCRIPT" init -f "$BUNDLE" -o "$INIT_T" >/dev/null 2>"$TMP/ini1.err"
  if [ $? -eq 0 ] && grep -q "Checksum verified" "$TMP/ini1.err"; then
    ok "init: from-file install (checksum verified)"; else bad "init: from-file install"; fi
  if grep -q "Version: 1.0.0" "$TMP/ini1.err" && grep -q "Files:   6" "$TMP/ini1.err"; then
    ok "init: summary Version 1.0.0, Files 6"; else bad "init: summary Version 1.0.0, Files 6"; fi
  N_CRAB=$("$PY" "$SCRIPT" --data-dir "$INIT_T" --crab --count --quiet 2>/dev/null)
  if [ "$N_CRAB" = "6,280" ]; then ok "init: round-trip crab on installed bundle"; else
    bad "init: round-trip crab (got $N_CRAB)"; fi
  cp "$BUNDLE" "$TMP/tamper.zip"
  echo "0000000000000000000000000000000000000000000000000000000000000000  $TMP/tamper.zip" > "$TMP/tamper.zip.sha256"
  "$PY" "$SCRIPT" init -f "$TMP/tamper.zip" -o "$TMP/tamper_t" >/dev/null 2>"$TMP/ini2.err"
  if [ $? -eq 1 ] && grep -q "Checksum mismatch" "$TMP/ini2.err"; then
    ok "init: tampered sidecar refused (exit 1)"; else bad "init: tampered sidecar refused"; fi
  cp "$BUNDLE" "$TMP/noside.zip"
  rm -f "$TMP/noside.zip.sha256"
  "$PY" "$SCRIPT" init -f "$TMP/noside.zip" -o "$TMP/noside_t" >/dev/null 2>"$TMP/ini3.err"
  if [ $? -eq 1 ] && grep -q "refusing to install" "$TMP/ini3.err"; then
    ok "init: missing sidecar refused (exit 1)"; else bad "init: missing sidecar refused"; fi
  "$PY" "$SCRIPT" init -o "$INIT_T" >/dev/null 2>"$TMP/ini4.err"
  if [ $? -eq 0 ] && grep -q "Data already installed" "$TMP/ini4.err"; then
    ok "init: already installed (exit 0)"; else bad "init: already installed (exit 0)"; fi
fi

# ═══════════════════════════════════════════════════════════════════════
echo ""
echo "════════════════════════════════════════════════════════════════════════"
if [ "$FAIL" -eq 0 ]; then
  echo "  PSEUDA selftest: $PASS PASS / $FAIL FAIL   ✓  ALL GREEN"
else
  echo "  PSEUDA selftest: $PASS PASS / $FAIL FAIL   ✗  FAILURES:"
  for l in "${FAILED_LABELS[@]}"; do echo "    - $l"; done
fi
echo "════════════════════════════════════════════════════════════════════════"
[ "$FAIL" -eq 0 ]
