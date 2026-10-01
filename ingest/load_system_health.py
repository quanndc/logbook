"""Parse the Loghub Linux syslog sample (/var/log/messages format) and index into
Elasticsearch as `infra-syslog`.

Log line format (syslog, no year in timestamp -> we assume current year 2026 for demo):
  Jun 14 15:16:01 combo sshd(pam_unix)[19939]: authentication failure; ...
"""
import re
import sys
from datetime import datetime
from pathlib import Path

from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk

ES_URL = "http://localhost:9200"
INDEX = "infra-syslog"
LOG_FILE = Path(__file__).parent.parent / "data/raw/system_health/Linux_2k.log"

LINE_RE = re.compile(
    r"^(?P<month>\w{3})\s+(?P<day>\d+)\s+(?P<time>\d{2}:\d{2}:\d{2})\s+"
    r"(?P<host>\S+)\s+(?P<process>[^:\[]+)(?:\[(?P<pid>\d+)\])?:\s*(?P<message>.*)$"
)

SEVERITY_KEYWORDS = [
    ("crash", "critical"),
    ("segfault", "critical"),
    ("panic", "critical"),
    ("fatal", "critical"),
    ("authentication failure", "warning"),
    ("failed", "warning"),
    ("error", "warning"),
    ("denied", "warning"),
]


def classify_severity(message: str) -> str:
    lower = message.lower()
    for keyword, severity in SEVERITY_KEYWORDS:
        if keyword in lower:
            return severity
    return "info"


def parse_line(line: str, year: int):
    m = LINE_RE.match(line.strip())
    if not m:
        return None
    d = m.groupdict()
    ts = datetime.strptime(f"{year} {d['month']} {d['day']} {d['time']}", "%Y %b %d %H:%M:%S")
    return {
        "@timestamp": ts.isoformat(),
        "host": d["host"],
        "process": d["process"].strip(),
        "pid": int(d["pid"]) if d["pid"] else None,
        "message": d["message"],
        "severity": classify_severity(d["message"]),
    }


def generate_docs(year: int):
    with open(LOG_FILE, "r", errors="ignore") as f:
        for line in f:
            doc = parse_line(line, year)
            if doc:
                yield {"_index": INDEX, "_source": doc}


def main():
    year = 2026
    es = Elasticsearch(ES_URL)
    if es.indices.exists(index=INDEX):
        es.indices.delete(index=INDEX)
    success, errors = bulk(es, generate_docs(year), stats_only=False, raise_on_error=False)
    print(f"Indexed {success} docs into '{INDEX}', errors: {len(errors)}")
    if errors:
        print(errors[:3])
    es.indices.refresh(index=INDEX)
    count = es.count(index=INDEX)["count"]
    print(f"Total docs in {INDEX}: {count}")


if __name__ == "__main__":
    main()
