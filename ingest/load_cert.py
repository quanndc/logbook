"""Extract CERT r4.2 Insider Threat dataset and bulk-load its CSVs into Elasticsearch.

Usage:
    python3 ingest/load_cert.py extract   # extract tar.bz2 (only needs to run once)
    python3 ingest/load_cert.py load      # stream CSVs into ES in chunks
    python3 ingest/load_cert.py load --only logon,device   # load a subset (faster iteration)

Index naming: insider-<csv-basename>, e.g. insider-logon, insider-device, insider-file,
insider-email, insider-http, insider-psychometric, insider-ldap.

CSV files for logon/device/file/email/http/psychometric are loaded directly.
The `LDAP/` folder contains one CSV snapshot per month (org roster); all snapshots are
concatenated into a single insider-ldap index, tagged with the snapshot month.
"""
import argparse
import sys
import tarfile
from pathlib import Path

import pandas as pd
from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk

ES_URL = "http://localhost:9200"
ES_KWARGS = dict(request_timeout=60, retry_on_timeout=True, max_retries=3)
RAW_DIR = Path(__file__).parent.parent / "data/raw"
ARCHIVE = RAW_DIR / "r4.2.tar.bz2"
EXTRACT_DIR = RAW_DIR / "r4.2"

CHUNK_SIZE = 20_000
DIRECT_CSVS = ["logon", "device", "file", "email", "http", "psychometric"]

# Explicit mappings for indices whose fields the insider-*/infra-* dynamic
# template would otherwise mistype. psychometric.csv's Big Five scores
# (o/c/e/a/n) are numeric but don't match any dynamic-template date/keyword
# trigger pattern meaningfully - they'd fall through to keyword (string),
# which blocks any numeric range query or aggregation on them.
EXPLICIT_MAPPINGS = {
    "insider-psychometric": {
        "employee_name": {"type": "keyword"},
        "user_id": {"type": "keyword"},
        "o": {"type": "float"},
        "c": {"type": "float"},
        "e": {"type": "float"},
        "a": {"type": "float"},
        "n": {"type": "float"},
    },
}


def extract():
    if EXTRACT_DIR.exists() and any(EXTRACT_DIR.iterdir()):
        print(f"{EXTRACT_DIR} already extracted, skipping.")
        return
    EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Extracting {ARCHIVE} -> {EXTRACT_DIR} (this can take a few minutes)...")
    with tarfile.open(ARCHIVE, "r:bz2") as tf:
        tf.extractall(EXTRACT_DIR)
    print("Extraction complete. Top-level contents:")
    for p in sorted(EXTRACT_DIR.rglob("*")):
        if p.is_file():
            print(" ", p.relative_to(EXTRACT_DIR), f"({p.stat().st_size / 1e6:.1f} MB)")


def find_file(name: str):
    matches = list(EXTRACT_DIR.rglob(f"{name}.csv"))
    return matches[0] if matches else None


def index_csv(es: Elasticsearch, csv_path: Path, index: str, max_rows: int = None, skip_rows: int = 0):
    if skip_rows == 0:
        if es.indices.exists(index=index):
            es.indices.delete(index=index)
        if index in EXPLICIT_MAPPINGS:
            es.indices.create(index=index, body={
                "settings": {"number_of_shards": 1, "number_of_replicas": 0},
                "mappings": {"properties": EXPLICIT_MAPPINGS[index]},
            })
    else:
        print(f"  [{index}] resuming after row {skip_rows} (keeping existing index)")

    total = skip_rows
    # skiprows needs to skip data rows but keep the header (row 0)
    skip_arg = range(1, skip_rows + 1) if skip_rows else None
    for chunk in pd.read_csv(csv_path, chunksize=CHUNK_SIZE, dtype=str, keep_default_na=False, skiprows=skip_arg):
        if max_rows is not None and total >= max_rows:
            break
        if max_rows is not None and total + len(chunk) > max_rows:
            chunk = chunk.iloc[: max_rows - total]
        chunk.columns = [c.strip().lower() for c in chunk.columns]
        records = chunk.to_dict(orient="records")
        actions = ({"_index": index, "_source": r} for r in records)
        for attempt in range(3):
            try:
                success, errors = bulk(es, actions, stats_only=False, raise_on_error=False, request_timeout=60)
                break
            except Exception as e:  # noqa: BLE001
                print(f"\n  [{index}] bulk error on attempt {attempt + 1}: {e}")
                if attempt == 2:
                    raise
        total += success
        if errors:
            print(f"  [{index}] {len(errors)} errors in this chunk, e.g.: {errors[0]}")
        print(f"  [{index}] indexed {total} docs so far...", end="\r")
    print(f"  [{index}] DONE: {total} docs indexed.")


def index_ldap(es: Elasticsearch):
    index = "insider-ldap"
    ldap_dir = EXTRACT_DIR.rglob("LDAP")
    ldap_dir = next(ldap_dir, None)
    if not ldap_dir:
        print("  [ldap] LDAP/ folder not found, skipping.")
        return
    if es.indices.exists(index=index):
        es.indices.delete(index=index)
    total = 0
    for csv_path in sorted(ldap_dir.glob("*.csv")):
        snapshot_month = csv_path.stem  # e.g. "2010-01"
        df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
        df.columns = [c.strip().lower() for c in df.columns]
        df["snapshot_month"] = snapshot_month
        records = df.to_dict(orient="records")
        actions = ({"_index": index, "_source": r} for r in records)
        success, errors = bulk(es, actions, stats_only=False, raise_on_error=False)
        total += success
        if errors:
            print(f"  [ldap] {len(errors)} errors, e.g.: {errors[0]}")
    print(f"  [ldap] DONE: {total} docs indexed from {index}.")


def load(only=None, limits=None, skip=0):
    limits = limits or {}
    es = Elasticsearch(ES_URL, **ES_KWARGS)
    names = only if only else DIRECT_CSVS
    for name in names:
        if name == "ldap":
            continue
        csv_path = find_file(name)
        if not csv_path:
            print(f"  [{name}] csv not found under {EXTRACT_DIR}, skipping.")
            continue
        max_rows = limits.get(name)
        suffix = f" (limit {max_rows} rows)" if max_rows else ""
        print(f"Loading {csv_path} -> insider-{name}{suffix}")
        index_csv(es, csv_path, f"insider-{name}", max_rows=max_rows, skip_rows=skip)
    if not only or "ldap" in only:
        index_ldap(es)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["extract", "load"])
    parser.add_argument("--only", type=str, default=None, help="comma-separated subset, e.g. logon,device")
    parser.add_argument("--limit", type=int, default=None, help="max rows to load for EACH csv named in --only (e.g. --only http --limit 5000000)")
    parser.add_argument("--skip", type=int, default=0, help="resume: skip this many data rows already indexed (keeps existing index instead of recreating)")
    args = parser.parse_args()

    if args.action == "extract":
        extract()
    else:
        only = args.only.split(",") if args.only else None
        limits = {n: args.limit for n in (only or [])} if args.limit else None
        load(only=only, limits=limits, skip=args.skip)
