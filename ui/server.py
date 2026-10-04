"""Minimal local HTTP bridge so a native Swift/SwiftUI app can call the Python
agent (which itself talks to local Ollama + Elasticsearch). Runs on localhost
only - the iOS Simulator can reach the Mac's localhost directly.

Usage:
    python3 ui/server.py
"""
import json
import sys
import time
from pathlib import Path

from flask import Flask, jsonify, request

sys.path.insert(0, str(Path(__file__).parent.parent / "agent"))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).parent.parent / "eval"))
import agent as A  # noqa: E402
import run_eval  # noqa: E402
import handlers as H  # noqa: E402
from es_client import get_client  # noqa: E402
import ch_store  # noqa: E402

app = Flask(__name__)
EVAL_SET_PATH = Path(__file__).parent.parent / "eval" / "test_set.json"

# search_* tools whose evidence table can page past the small sample the agent
# itself fetched - each accepts an `offset` kwarg on top of its normal args, so
# /api/tool-evidence-page can re-run the exact same query at a later page.
EVIDENCE_HANDLERS = {
    "search_logon_events": H.search_logon_events,
    "search_device_events": H.search_device_events,
    "search_file_events": H.search_file_events,
    "search_email_events": H.search_email_events,
    "search_http_events": H.search_http_events,
    "search_system_events": H.search_system_events,
}

# Indices we actually show on the dashboard, with a friendly label for each,
# grouped by the two data domains the agent covers.
INSIDER_INDICES = [
    ("insider-logon", "Đăng nhập"),
    ("insider-device", "USB"),
    ("insider-file", "Copy file ra USB"),
    ("insider-email", "Email"),
    ("insider-http", "Duyệt web"),
    ("insider-ldap", "Hồ sơ nhân sự"),
    ("insider-answers", "Ground-truth"),
]
INFRA_INDICES = [
    ("infra-syslog", "Syslog hệ thống"),
]
DASHBOARD_INDICES = INSIDER_INDICES + INFRA_INDICES

# Per-index knowledge needed to browse records generically: which field to use
# for the "user/host" quick filter, and which field to sort by (most recent first).
BROWSE_FILTER_FIELD = {
    "insider-logon": "user", "insider-device": "user", "insider-file": "user",
    "insider-email": "user", "insider-http": "user", "insider-answers": "user",
    "insider-ldap": "user_id", "infra-syslog": "host",
}
BROWSE_SORT_FIELD = {
    "insider-logon": "date", "insider-device": "date", "insider-file": "date",
    "insider-email": "date", "insider-http": "date", "insider-answers": "start",
    "insider-ldap": "snapshot_month", "infra-syslog": "@timestamp",
}
# Default field to break down as a pie chart next to the record browser - picked
# per index as whichever low-cardinality field is most informative to glance at.
DEFAULT_FACET_FIELD = {
    "insider-logon": "activity", "insider-device": "activity", "insider-file": "pc",
    "insider-email": "pc", "insider-http": "pc", "insider-answers": "scenario",
    "insider-ldap": "role", "infra-syslog": "severity",
}


@app.route("/api/ask", methods=["POST"])
def ask():
    body = request.get_json(force=True) or {}
    question = (body.get("question") or "").strip()
    if not question:
        return jsonify({"error": "missing 'question'"}), 400

    category = body.get("category")  # eval category, if this question came from the graded set
    expected_facts = body.get("expected_facts")
    source = body.get("source", "chat")  # 'chat' | 'debug'

    t0 = time.time()
    result = A.run_agent_instrumented(question, verbose=False)
    elapsed_ms = int((time.time() - t0) * 1000)

    verdict = None
    grading_reason = None
    if expected_facts is not None and category:
        verdict, grading_reason = run_eval.grade(
            {"category": category, "expected_facts": expected_facts}, result["answer"]
        )

    # Keep `result` (the raw ES data each tool returned) so the UI can show it as
    # evidence/citations backing the agent's answer, not just the prose summary.
    tool_calls = [{"tool": tc["tool"], "args": tc["args"], "result": tc["result"]} for tc in result["tool_calls"]]

    try:
        ch_store.log_run(
            source=source, category=category or "", question=question, answer=result["answer"],
            tool_calls=tool_calls, prompt_tokens=result["total_prompt_tokens"],
            completion_tokens=result["total_completion_tokens"], total_tokens=result["total_tokens"],
            verdict=verdict, elapsed_ms=elapsed_ms,
            expected_facts=expected_facts, grading_reason=grading_reason,
        )
    except Exception as e:  # noqa: BLE001
        print(f"[ch_store] failed to log run: {e}")

    return jsonify({
        "question": question,
        "answer": result["answer"],
        "tool_calls": tool_calls,
        "steps": result.get("steps", []),
        "total_prompt_tokens": result["total_prompt_tokens"],
        "total_completion_tokens": result["total_completion_tokens"],
        "total_tokens": result["total_tokens"],
        "verdict": verdict,
        "grading_reason": grading_reason,
        "elapsed_ms": elapsed_ms,
    })


@app.route("/api/tool-evidence-page", methods=["POST"])
def tool_evidence_page():
    """Re-runs a search_* tool call's exact original query at a different offset,
    so the evidence table in the UI can page past the small sample the agent
    itself fetched (agent picks its own `limit`, which is often far smaller than
    the true number of matching records)."""
    body = request.get_json(force=True) or {}
    tool = body.get("tool", "")
    args = dict(body.get("args") or {})
    page = max(1, int(body.get("page", 1)))
    page_size = min(50, max(1, int(body.get("page_size", 10))))

    handler = EVIDENCE_HANDLERS.get(tool)
    if not handler:
        return jsonify({"error": f"no evidence paging available for tool '{tool}'"}), 400

    args.pop("limit", None)  # we control the page size ourselves, not the agent's original choice
    try:
        result = handler(**args, limit=page_size, offset=(page - 1) * page_size)
    except TypeError as e:
        return jsonify({"error": str(e)}), 400

    return jsonify({
        "total": result["total_matched"],
        "page": page,
        "page_size": page_size,
        "events": result["events"],
    })


@app.route("/api/eval-questions", methods=["GET"])
def eval_questions():
    limit = request.args.get("limit", type=int)
    data = json.loads(EVAL_SET_PATH.read_text(encoding="utf-8"))
    if limit:
        data = data[:limit]
    return jsonify(data)


@app.route("/api/results-summary", methods=["GET"])
def results_summary():
    # `sources` = comma-separated list to restrict to (e.g. "debug"
    # for the Debug tab's history, which should exclude free-form chat runs).
    raw_sources = request.args.get("sources", "").strip()
    sources = [s for s in raw_sources.split(",") if s] or None
    try:
        return jsonify({
            "summary": ch_store.summary_stats(sources=sources),
            "by_category": ch_store.by_category(sources=sources),
            "tool_frequency": ch_store.tool_call_frequency(sources=sources),
            "recent": ch_store.recent_runs(limit=30, sources=sources),
        })
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": str(e)}), 500


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


def _index_counts(es, index_list):
    indices = []
    total = 0
    for index, label in index_list:
        try:
            count = es.count(index=index)["count"]
        except Exception:  # noqa: BLE001
            count = 0
        indices.append({"index": index, "label": label, "count": count})
        total += count
    return indices, total


def _distinct_count(es, index, field):
    try:
        resp = es.search(index=index, body={
            "size": 0,
            "aggs": {"n": {"cardinality": {"field": field}}},
        })
        return resp["aggregations"]["n"]["value"]
    except Exception:  # noqa: BLE001
        return 0


def _date_range(es, index, field):
    try:
        resp = es.search(index=index, body={
            "size": 0,
            "aggs": {"min_d": {"min": {"field": field}}, "max_d": {"max": {"field": field}}},
        })
        aggs = resp["aggregations"]
        return {
            "min": aggs["min_d"].get("value_as_string"),
            "max": aggs["max_d"].get("value_as_string"),
        }
    except Exception:  # noqa: BLE001
        return {"min": None, "max": None}


def _top_users(es, index_list, top_n=5):
    """Combine per-index user activity counts into one leaderboard."""
    totals = {}
    for index, _label in index_list:
        try:
            resp = es.search(index=index, body={
                "size": 0,
                "aggs": {"by_user": {"terms": {"field": "user", "size": 50}}},
            })
            for b in resp["aggregations"]["by_user"]["buckets"]:
                totals[b["key"]] = totals.get(b["key"], 0) + b["doc_count"]
        except Exception:  # noqa: BLE001
            continue
    ranked = sorted(totals.items(), key=lambda kv: -kv[1])[:top_n]
    return [{"user": u, "total_events": c} for u, c in ranked]


def _severity_breakdown(es, index):
    try:
        resp = es.search(index=index, body={
            "size": 0,
            "aggs": {"by_sev": {"terms": {"field": "severity", "size": 10}}},
        })
        return {b["key"]: b["doc_count"] for b in resp["aggregations"]["by_sev"]["buckets"]}
    except Exception:  # noqa: BLE001
        return {}


@app.route("/api/es-stats", methods=["GET"])
def es_stats():
    es = get_client()
    indices, total_docs = _index_counts(es, DASHBOARD_INDICES)
    return jsonify({"indices": indices, "total_docs": total_docs})


@app.route("/api/es-stats-full", methods=["GET"])
def es_stats_full():
    es = get_client()

    insider_indices, insider_total = _index_counts(es, INSIDER_INDICES)
    infra_indices, infra_total = _index_counts(es, INFRA_INDICES)

    insider_group = {
        "indices": insider_indices,
        "total_docs": insider_total,
        "distinct_users": _distinct_count(es, "insider-logon", "user"),
        "date_range": _date_range(es, "insider-logon", "date"),
        "top_users": _top_users(es, INSIDER_INDICES),
    }
    infra_group = {
        "indices": infra_indices,
        "total_docs": infra_total,
        "distinct_hosts": _distinct_count(es, "infra-syslog", "host"),
        "date_range": _date_range(es, "infra-syslog", "@timestamp"),
        "severity_breakdown": _severity_breakdown(es, "infra-syslog"),
    }
    return jsonify({"insider": insider_group, "infra": infra_group})


@app.route("/api/es-fields", methods=["GET"])
def es_fields():
    index = request.args.get("index", "").strip()
    if index not in BROWSE_FILTER_FIELD:
        return jsonify({"error": f"unknown or unsupported index '{index}'"}), 400
    es = get_client()
    try:
        mapping = es.indices.get_mapping(index=index)
        props = next(iter(mapping.values()))["mappings"].get("properties", {})
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": str(e)}), 400
    fields = sorted(f for f in props if not f.startswith("_") and "." not in f)
    return jsonify(fields)


def _parse_filters_and_query():
    """Shared by /api/es-browse and /api/es-facet so the facet chart reflects
    the exact same search+filters currently applied to the record browser."""
    q = request.args.get("q", "").strip()
    raw_filters = request.args.get("filters", "").strip()
    filters = []
    if raw_filters:
        try:
            filters = json.loads(raw_filters)
        except (TypeError, ValueError):
            filters = []
    must = []
    for f in filters:
        field = (f or {}).get("field")
        value = (f or {}).get("value")
        if field and value:
            must.append({"term": {field: value}})
    if q:
        must.append({"simple_query_string": {"query": q, "fields": ["*"], "default_operator": "and"}})
    return must


@app.route("/api/es-facet", methods=["GET"])
def es_facet():
    index = request.args.get("index", "").strip()
    if index not in BROWSE_FILTER_FIELD:
        return jsonify({"error": f"unknown or unsupported index '{index}'"}), 400
    field = request.args.get("field", "").strip() or DEFAULT_FACET_FIELD.get(index)
    if not field:
        return jsonify({"error": "no facet field available for this index"}), 400

    must = _parse_filters_and_query()
    body = {
        "query": {"bool": {"must": must}} if must else {"match_all": {}},
        "size": 0,
        "aggs": {"facet": {"terms": {"field": field, "size": 8}}},
    }
    es = get_client()
    try:
        resp = es.search(index=index, body=body)
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": str(e)}), 400
    buckets = resp["aggregations"]["facet"]["buckets"]
    return jsonify({
        "field": field,
        "buckets": [{"key": str(b["key"]), "count": b["doc_count"]} for b in buckets],
    })


@app.route("/api/es-browse", methods=["GET"])
def es_browse():
    index = request.args.get("index", "").strip()
    if index not in BROWSE_FILTER_FIELD:
        return jsonify({"error": f"unknown or unsupported index '{index}'"}), 400

    page = max(1, request.args.get("page", 1, type=int))
    page_size = min(100, max(1, request.args.get("page_size", 20, type=int)))
    must = _parse_filters_and_query()

    body = {
        "query": {"bool": {"must": must}} if must else {"match_all": {}},
        "from": (page - 1) * page_size,
        "size": page_size,
        "track_total_hits": True,
    }
    sort_field = BROWSE_SORT_FIELD.get(index)
    if sort_field:
        body["sort"] = [{sort_field: {"order": "desc", "unmapped_type": "keyword"}}]

    es = get_client()
    try:
        resp = es.search(index=index, body=body)
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": str(e)}), 400

    return jsonify({
        "total": resp["hits"]["total"]["value"],
        "page": page,
        "page_size": page_size,
        "rows": [h["_source"] for h in resp["hits"]["hits"]],
    })


@app.route("/api/es-indices", methods=["GET"])
def es_indices_list():
    return jsonify([{"index": idx, "label": label} for idx, label in DASHBOARD_INDICES])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050, debug=False)
