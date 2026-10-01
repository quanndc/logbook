"""Load the ground-truth insider scenario labels (insiders.csv) into ES as `insider-answers`.
Used later to validate/score the agent's detections, not exposed as an agent tool itself.
"""
from pathlib import Path

import pandas as pd
from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk

ES_URL = "http://localhost:9200"
INDEX = "insider-answers"
CSV_PATH = Path(__file__).parent.parent / "data/raw/answers/answers/insiders.csv"


def main():
    es = Elasticsearch(ES_URL)
    if es.indices.exists(index=INDEX):
        es.indices.delete(index=INDEX)
    # Explicit mapping (rather than relying on the insider-*/infra-* dynamic
    # template) because `start`/`end` don't match the template's "date"/
    # "@timestamp" trigger names and were previously falling through to
    # keyword - silently losing date-range query support on this index.
    es.indices.create(index=INDEX, body={
        "settings": {"number_of_shards": 1, "number_of_replicas": 0},
        "mappings": {
            "properties": {
                "dataset": {"type": "keyword"},
                "scenario": {"type": "keyword"},
                "details": {"type": "keyword"},
                "user": {"type": "keyword"},
                "start": {"type": "date", "format": "M/d/yyyy H:mm:ss"},
                "end": {"type": "date", "format": "M/d/yyyy H:mm:ss"},
            }
        },
    })
    df = pd.read_csv(CSV_PATH, dtype=str, keep_default_na=False)
    df.columns = [c.strip().lower() for c in df.columns]
    # insiders.csv actually mixes ground truth from every CERT release the
    # authors ever published (r2, r3.x, r4.x, r5.x, r6.x), not just r4.2 - but
    # only r4.2's own behavioral logs are ingested into the insider-* indices,
    # so any other row here has no corresponding queryable evidence. Keep only
    # the rows this deployment can actually back up with real log data.
    before = len(df)
    df = df[df["dataset"] == "4.2"]
    print(f"Keeping {len(df)}/{before} rows with dataset == '4.2' (the rest reference CERT releases not ingested here).")
    records = df.to_dict(orient="records")
    actions = ({"_index": INDEX, "_source": r} for r in records)
    success, errors = bulk(es, actions, stats_only=False, raise_on_error=False)
    print(f"Indexed {success} ground-truth rows into '{INDEX}', errors: {len(errors)}")
    es.indices.refresh(index=INDEX)


if __name__ == "__main__":
    main()
