"""ClickHouse-backed persistence for agent run history (question, answer, tool
calls, tokens, grading verdict). Analytical queries (avg tokens, accuracy over
time, per-category breakdown) are cheap here even as the log grows, which is
the point of using an OLAP store instead of just keeping this in the Swift
app's in-memory session state.
"""
import json
import math
from datetime import datetime, timezone

import clickhouse_connect

_client = None

TABLE_DDL = """
CREATE TABLE IF NOT EXISTS agent_runs (
    ts DateTime64(3) DEFAULT now64(3),
    source LowCardinality(String),      -- 'chat' | 'debug'
    category LowCardinality(String),    -- eval category, or '' if not graded
    question String,
    answer String,
    tool_calls String,                  -- JSON-encoded list
    prompt_tokens UInt32,
    completion_tokens UInt32,
    total_tokens UInt32,
    verdict LowCardinality(String),      -- 'correct' | 'partial' | 'wrong' | '' if not graded
    elapsed_ms UInt32,
    expected_facts String DEFAULT '',    -- JSON-encoded expected_facts, '' if not graded
    grading_reason String DEFAULT ''     -- e.g. "expected=6, found 6 (exact match)"
) ENGINE = MergeTree
ORDER BY ts
"""

# Columns added after the table already existed in earlier runs of this app -
# ALTER TABLE ADD COLUMN IF NOT EXISTS keeps existing rows instead of dropping them.
MIGRATIONS = [
    "ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS expected_facts String DEFAULT ''",
    "ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS grading_reason String DEFAULT ''",
]


def get_client():
    global _client
    if _client is None:
        _client = clickhouse_connect.get_client(host="localhost", port=8123, username="default", password="devlocal")
        _client.command(TABLE_DDL)
        for stmt in MIGRATIONS:
            _client.command(stmt)
    return _client


def log_run(*, source, category, question, answer, tool_calls, prompt_tokens,
            completion_tokens, total_tokens, verdict, elapsed_ms,
            expected_facts=None, grading_reason=None):
    client = get_client()
    client.insert(
        "agent_runs",
        [[
            datetime.now(timezone.utc), source, category or "", question, answer,
            json.dumps(tool_calls, ensure_ascii=False), prompt_tokens, completion_tokens,
            total_tokens, verdict or "", elapsed_ms,
            json.dumps(expected_facts, ensure_ascii=False) if expected_facts is not None else "",
            grading_reason or "",
        ]],
        column_names=[
            "ts", "source", "category", "question", "answer", "tool_calls",
            "prompt_tokens", "completion_tokens", "total_tokens", "verdict", "elapsed_ms",
            "expected_facts", "grading_reason",
        ],
    )


def _source_filter(sources):
    """`sources`: optional list of source values to restrict to (e.g. ['questions',
    'eval_set'] for the Debug tab's history, excluding 'chat'). None = no filter."""
    if not sources:
        return ""
    quoted = ", ".join(f"'{s}'" for s in sources)
    return f"WHERE source IN ({quoted})"


def summary_stats(sources=None):
    client = get_client()
    where = _source_filter(sources)
    row = client.query(f"""
        SELECT
            count() AS total_runs,
            sumIf(1, verdict = 'correct') AS n_correct,
            sumIf(1, verdict = 'partial') AS n_partial,
            sumIf(1, verdict = 'wrong') AS n_wrong,
            sum(total_tokens) AS sum_tokens,
            avg(total_tokens) AS mean_tokens,
            avg(elapsed_ms) AS mean_elapsed_ms
        FROM agent_runs
        {where}
    """).first_row
    def safe_round(v):
        return 0 if v is None or (isinstance(v, float) and math.isnan(v)) else round(v)

    total_runs, correct, partial, wrong, total_tokens, avg_tokens, avg_elapsed_ms = row
    graded = correct + partial + wrong
    accuracy = (correct / graded) if graded else None
    return {
        "total_runs": total_runs,
        "graded_runs": graded,
        "correct": correct,
        "partial": partial,
        "wrong": wrong,
        "accuracy": accuracy,
        "total_tokens": total_tokens or 0,
        "avg_tokens": safe_round(avg_tokens),
        "avg_elapsed_ms": safe_round(avg_elapsed_ms),
    }


def by_category(sources=None):
    client = get_client()
    extra = _source_filter(sources)
    where = f"WHERE category != '' AND {extra[6:]}" if extra else "WHERE category != ''"
    rows = client.query(f"""
        SELECT
            category,
            count() AS n,
            sumIf(1, verdict = 'correct') AS n_correct,
            sumIf(1, verdict = 'partial') AS n_partial,
            sumIf(1, verdict = 'wrong') AS n_wrong,
            avg(total_tokens) AS mean_tokens
        FROM agent_runs
        {where}
        GROUP BY category
        ORDER BY n DESC
    """).result_rows
    return [
        {"category": r[0], "n": r[1], "correct": r[2], "partial": r[3], "wrong": r[4], "avg_tokens": round(r[5] or 0)}
        for r in rows
    ]


def tool_call_frequency(sources=None):
    """Tool calls are stored as JSON per row; unpack + count in Python since it's
    a small table and this keeps the SQL simple."""
    client = get_client()
    where = _source_filter(sources)
    rows = client.query(f"SELECT tool_calls FROM agent_runs {where}").result_rows
    freq = {}
    for (raw,) in rows:
        try:
            calls = json.loads(raw)
        except (TypeError, ValueError):
            continue
        for c in calls:
            name = c.get("tool") if isinstance(c, dict) else None
            if name:
                freq[name] = freq.get(name, 0) + 1
    return [{"tool": k, "count": v} for k, v in sorted(freq.items(), key=lambda kv: -kv[1])]


def recent_runs(limit=50, sources=None):
    client = get_client()
    where = _source_filter(sources)
    rows = client.query(f"""
        SELECT ts, source, category, question, answer, verdict, total_tokens,
               prompt_tokens, completion_tokens, elapsed_ms, expected_facts, grading_reason,
               tool_calls
        FROM agent_runs
        {where}
        ORDER BY ts DESC
        LIMIT {int(limit)}
    """).result_rows
    return [
        {
            "ts": r[0].isoformat(),
            "source": r[1],
            "category": r[2],
            "question": r[3],
            "answer": r[4],
            "verdict": r[5],
            "total_tokens": r[6],
            "prompt_tokens": r[7],
            "completion_tokens": r[8],
            "elapsed_ms": r[9],
            "expected_facts": r[10],
            "grading_reason": r[11],
            "tool_calls": json.loads(r[12]) if r[12] else [],
        }
        for r in rows
    ]
