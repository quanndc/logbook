"""Tool implementations the agent can call. Each function queries Elasticsearch and
returns a small, LLM-friendly JSON-serializable summary (not raw ES responses) so a
9B local model doesn't drown in tokens.

Index reference:
  insider-logon         id,date,user,pc,activity(Logon/Logoff)
  insider-device        id,date,user,pc,activity(Connect/Disconnect)
  insider-file          id,date,user,pc,filename,content
                        (mỗi dòng = 1 lần copy file ra thiết bị lưu trữ di động; không có
                        activity/to_removable_media riêng, bản thân file.csv chính là log removable-media)
  insider-email         id,date,user,pc,to,cc,bcc,from,size,attachments,content
  insider-http          id,date,user,pc,url,content
  insider-ldap          employee_name,user_id,email,role,business_unit,functional_unit,
                         department,team,supervisor,snapshot_month
  infra-syslog          @timestamp,host,process,pid,message,severity
"""
from datetime import datetime
from typing import Optional

from dateutil import parser as dateutil_parser

import pattern_detection as PD
from es_client import get_client

_EVENT_TYPE_INDEX = {
    "logon": "insider-logon", "device": "insider-device", "file": "insider-file",
    "email": "insider-email", "http": "insider-http",
}
_EVENT_TYPE_SORT = {"logon": "date", "device": "date", "file": "date", "email": "date", "http": "date"}

OFF_HOURS_START = 19  # 19:00
OFF_HOURS_END = 7     # 07:00 next day -> hour < 7 or >= 19 is off-hours


def _parse_datetime(value: str, end_of_day: bool = False) -> Optional[datetime]:
    """Best-effort parse of whatever date string the LLM sends. The underlying CERT
    data uses US month/day order, so ambiguous "d/m" vs "m/d" strings are parsed
    with dayfirst=False to match it. Returns None if unparseable, rather than
    letting a bad string 400 the whole query."""
    if not value:
        return None
    try:
        default = datetime(1, 1, 1, 23, 59, 59) if end_of_day else datetime(1, 1, 1, 0, 0, 0)
        return dateutil_parser.parse(value, dayfirst=False, default=default)
    except (ValueError, OverflowError):
        return None


def _format_datetime(dt: datetime, iso: bool = False) -> str:
    return dt.isoformat() if iso else dt.strftime("%-m/%-d/%Y %H:%M:%S")


def _time_range_filter(field: str, start_time: Optional[str], end_time: Optional[str], iso: bool = False):
    rng = {}
    dt_start = _parse_datetime(start_time, end_of_day=False)
    dt_end = _parse_datetime(end_time, end_of_day=True)
    if dt_start and dt_end and dt_start > dt_end:
        # A day/month mix-up in the LLM's input can flip the range; swapping keeps
        # the query meaningful instead of silently returning zero results.
        dt_start, dt_end = dt_end, dt_start
    if dt_start:
        rng["gte"] = _format_datetime(dt_start, iso=iso)
    if dt_end:
        rng["lte"] = _format_datetime(dt_end, iso=iso)
    return {"range": {field: rng}} if rng else None


def _run_search(index: str, must: list, size: int = 50, sort_field: str = "date", exclude_source: list = None, offset: int = 0):
    es = get_client()
    body = {
        "query": {"bool": {"must": must}} if must else {"match_all": {}},
        "sort": [{sort_field: "asc"}],
        "from": offset,
        "size": size,
        # Without this, Elasticsearch caps hits.total.value at 10,000 (relation
        # "gte") instead of counting exactly - silently wrong for any query that
        # matches 10k+ documents (e.g. an unfiltered or lightly-filtered query
        # over insider-logon's ~855k rows). _result() tells the model this count
        # IS the exact total, so an inaccurate cap here would directly contradict
        # that guarantee.
        "track_total_hits": True,
    }
    if exclude_source:
        body["_source"] = {"excludes": exclude_source}
    resp = es.search(index=index, body=body)
    return [h["_source"] for h in resp["hits"]["hits"]], resp["hits"]["total"]["value"]


_EVENT_TYPE_MEANING = {
    "logon": "logon/logoff sessions",
    "device": "USB device connect/disconnect events",
    "file": "files copied to removable media",
    "email": "emails",
    "http": "web-browsing events",
}


def _empty_result_hint(user: Optional[str], event_type: str) -> str:
    """Why a query came back empty and where else this user DOES have data.

    A model that asks the wrong log type (e.g. USB connect events when the user's
    removable-media activity lives in the file log) otherwise reads '0 events' as
    'no such activity at all'. Listing the user's real data across every log type,
    ignoring any date filter, lets it notice the mismatch and try the right one."""
    if not user:
        return ""
    es = get_client()
    counts = {}
    for et, idx in _EVENT_TYPE_INDEX.items():
        counts[et] = es.count(index=idx, body={"query": {"term": {"user": user}}})["count"]
    if not any(counts.values()):
        return (f" NOTE: user '{user}' has no records in ANY log type - check that the user id is correct.")
    have = "; ".join(f"{et} = {_EVENT_TYPE_MEANING[et]}: {n} events" for et, n in counts.items() if n)
    here = counts.get(event_type, 0)
    lead = (f" NOTE: this {event_type} query matched 0 events"
            + (f", although user '{user}' has {here} {event_type} events overall (outside the requested filters)."
               if here else "."))
    return (lead + f" Data this user DOES have, over all dates: {have}. "
            "If another log type matches the question better, query that one instead of concluding there is no activity.")


def _result(total: int, docs: list, user: Optional[str] = None, event_type: Optional[str] = None):
    """Standard shape for every search_* tool result. `summary` spells out the true
    count in plain language, because a 9B model reasoning over a JSON blob tends to
    just count the (possibly truncated) `events` list instead of reading the
    `total_matched` field - putting the number in a sentence fixes that."""
    if total == 0:
        summary = "Found a TOTAL OF 0 matching events (no matching events were found)."
        if user and event_type:
            summary += _empty_result_hint(user, event_type)
    elif total > len(docs):
        summary = f"Found a TOTAL OF {total} matching events (the 'events' list below shows only the first {len(docs)} sample records, NOT all of them - use the number {total} when answering)."
    else:
        summary = f"Found a TOTAL OF {total} matching events, all listed in 'events' below."
    return {"summary": summary, "total_matched": total, "returned": len(docs), "events": docs}


# Painless script: true if the doc's `date` field falls outside 07:00-19:00 (off-hours).
_OFF_HOURS_SCRIPT = {
    "script": {
        "source": (
            "def h = doc['date'].value.getHour(); "
            "h < params.start || h >= params.end"
        ),
        "params": {"start": OFF_HOURS_END, "end": OFF_HOURS_START},
    }
}


def search_logon_events(user: Optional[str] = None, start_time: Optional[str] = None,
                         end_time: Optional[str] = None, off_hours_only: bool = False,
                         limit: int = 10, offset: int = 0):
    must = []
    if user:
        must.append({"term": {"user": user}})
    tf = _time_range_filter("date", start_time, end_time)
    if tf:
        must.append(tf)
    if off_hours_only:
        # Filter by hour-of-day at the ES level (script query) so total_matched is
        # accurate even when a user has more logons than fit in one page of results.
        must.append({"script": _OFF_HOURS_SCRIPT})
    docs, total = _run_search("insider-logon", must, size=limit, offset=offset)
    return _result(total, docs, user=user, event_type="logon")


def search_device_events(user: Optional[str] = None, start_time: Optional[str] = None,
                          end_time: Optional[str] = None, limit: int = 10, offset: int = 0):
    must = []
    if user:
        must.append({"term": {"user": user}})
    tf = _time_range_filter("date", start_time, end_time)
    if tf:
        must.append(tf)
    docs, total = _run_search("insider-device", must, size=limit, offset=offset)
    return _result(total, docs, user=user, event_type="device")


def search_file_events(user: Optional[str] = None, start_time: Optional[str] = None,
                        end_time: Optional[str] = None, filename_contains: Optional[str] = None,
                        limit: int = 10, offset: int = 0):
    """Every row in insider-file already represents a file copied to removable media
    (that's the only kind of file event this dataset records)."""
    must = []
    if user:
        must.append({"term": {"user": user}})
    if filename_contains:
        must.append({"match": {"filename.text": filename_contains}})
    tf = _time_range_filter("date", start_time, end_time)
    if tf:
        must.append(tf)
    docs, total = _run_search("insider-file", must, size=limit, exclude_source=["content"], offset=offset)
    return _result(total, docs, user=user, event_type="file")


def search_email_events(user: Optional[str] = None, start_time: Optional[str] = None,
                         end_time: Optional[str] = None, external_only: bool = False,
                         min_attachments: Optional[int] = None, limit: int = 10, offset: int = 0):
    must = []
    if user:
        must.append({"term": {"user": user}})
    tf = _time_range_filter("date", start_time, end_time)
    if tf:
        must.append(tf)
    if external_only:
        # "to" is a single comma/semicolon-joined keyword string; not ending in the
        # company domain means at least the last recipient is external. Filtered at
        # the ES level (not client-side on one page) so total_matched stays accurate.
        must.append({"script": {"script": {"source": "!doc['to'].value.endsWith('dtaa.com')"}}})
    if min_attachments is not None:
        # "attachments" is stored as a keyword (numeric string), so a plain ES range
        # query would compare lexicographically - use a script to compare as an int.
        must.append({"script": {"script": {
            "source": "Integer.parseInt(doc['attachments'].value) >= params.min",
            "params": {"min": min_attachments},
        }}})
    docs, total = _run_search("insider-email", must, size=limit, exclude_source=["content"], offset=offset)
    return _result(total, docs, user=user, event_type="email")


def search_http_events(user: Optional[str] = None, start_time: Optional[str] = None,
                        end_time: Optional[str] = None, url_contains: Optional[str] = None,
                        limit: int = 10, offset: int = 0):
    must = []
    if user:
        must.append({"term": {"user": user}})
    if url_contains:
        must.append({"match": {"url.text": url_contains}})
    tf = _time_range_filter("date", start_time, end_time)
    if tf:
        must.append(tf)
    docs, total = _run_search("insider-http", must, size=limit, exclude_source=["content"], offset=offset)
    return _result(total, docs, user=user, event_type="http")


def get_ldap_record(user: str):
    es = get_client()
    resp = es.search(index="insider-ldap", body={
        "query": {"term": {"user_id": user}},
        "sort": [{"snapshot_month": "desc"}],
        "size": 1,
    })
    hits = resp["hits"]["hits"]
    if not hits:
        return {"found": False, "user": user}
    return {"found": True, "record": hits[0]["_source"]}


def aggregate_by_user(event_type: str, start_time: Optional[str] = None,
                       end_time: Optional[str] = None, top_n: int = 10):
    index_map = {
        "logon": "insider-logon", "device": "insider-device", "file": "insider-file",
        "email": "insider-email", "http": "insider-http",
    }
    index = index_map.get(event_type)
    if not index:
        return {"error": f"unknown event_type '{event_type}', expected one of {list(index_map)}"}
    must = []
    tf = _time_range_filter("date", start_time, end_time)
    if tf:
        must.append(tf)
    es = get_client()
    body = {
        "query": {"bool": {"must": must}} if must else {"match_all": {}},
        "size": 0,
        "aggs": {"by_user": {"terms": {"field": "user", "size": top_n}}},
    }
    resp = es.search(index=index, body=body)
    buckets = [{"user": b["key"], "count": b["doc_count"]} for b in resp["aggregations"]["by_user"]["buckets"]]
    return {"event_type": event_type, "top_users": buckets}


def search_system_events(host: Optional[str] = None, start_time: Optional[str] = None,
                          end_time: Optional[str] = None, severity: Optional[str] = None,
                          process: Optional[str] = None, limit: int = 10, offset: int = 0):
    must = []
    if host:
        must.append({"term": {"host": host}})
    if severity:
        must.append({"term": {"severity": severity}})
    if process:
        must.append({"match": {"process.text": process}})
    tf = _time_range_filter("@timestamp", start_time, end_time, iso=True)
    if tf:
        must.append(tf)
    docs, total = _run_search("infra-syslog", must, size=limit, sort_field="@timestamp", offset=offset)
    return _result(total, docs)


def compute_risk_score(user: str, start_time: Optional[str] = None, end_time: Optional[str] = None):
    """Simple weighted heuristic combining several insider-threat signals for one user."""
    off_hours = search_logon_events(user=user, start_time=start_time, end_time=end_time, off_hours_only=True, limit=500)
    device = search_device_events(user=user, start_time=start_time, end_time=end_time, limit=500)
    removable_files = search_file_events(user=user, start_time=start_time, end_time=end_time, limit=500)
    external_email = search_email_events(user=user, start_time=start_time, end_time=end_time, external_only=True, limit=500)

    signals = {
        "off_hours_logons": off_hours["total_matched"],
        "device_connects": device["total_matched"],
        "removable_media_file_events": removable_files["total_matched"],
        "external_emails": external_email["total_matched"],
    }
    weights = {
        "off_hours_logons": 2,
        "device_connects": 3,
        "removable_media_file_events": 4,
        "external_emails": 3,
    }
    score = sum(signals[k] * weights[k] for k in signals)
    terms = " + ".join(f"{weights[k]}×{signals[k]}" for k in signals)
    method_explanation = (
        "Method: fixed weighted sum of 4 signals (a hand-set triage heuristic, not a learned model). "
        "Formula: risk = 2×off_hours_logons + 3×device_connects + 4×removable_media_file_events "
        f"+ 3×external_emails = {terms} = {score}."
    )
    return {"user": user, "risk_score": score, "signal_breakdown": signals,
            "method_explanation": method_explanation}


def _detect_single(user: str, event_type: str = "logon", analysis: str = "time",
                   start_time: Optional[str] = None, end_time: Optional[str] = None):
    """Statistically detect anomalies in ONE user's own event history for one
    event type, relative to that user's own baseline - not a fixed rule.

    analysis="time":   finds events whose time-of-day breaks the user's usual
                       schedule (handles night shift / rotating shift correctly).
    analysis="volume": finds days whose event COUNT is unusual for that weekday.

    Fetches the full matching set (up to a safety cap) so the statistics see
    every relevant event, then applies Hartigan's dip test to choose between
    Modified Z-score (one cluster) and DBSCAN (multiple clusters)."""
    index = _EVENT_TYPE_INDEX.get(event_type)
    if not index:
        return {"error": f"unknown event_type '{event_type}', expected one of {list(_EVENT_TYPE_INDEX)}"}

    must = [{"term": {"user": user}}]
    tf = _time_range_filter("date", start_time, end_time)
    if tf:
        must.append(tf)

    if analysis == "burst":
        # Concentration test: needs no clean baseline (see analyze_burst_pattern). Uses the
        # user's whole history; only bursts overlapping the asked window are reported.
        daily = _daily_counts(index, [{"term": {"user": user}}])
        if not daily:
            return {"user": user, "event_type": event_type, "analysis": analysis, "n_events": 0,
                    "summary": f"No {event_type} events found for user {user}; nothing to analyze."
                               + _empty_result_hint(user, event_type)}
        score_days = None
        dt_s = _parse_datetime(start_time, end_of_day=False)
        dt_e = _parse_datetime(end_time, end_of_day=True)
        if dt_s and dt_e and dt_s > dt_e:
            dt_s, dt_e = dt_e, dt_s
        if dt_s or dt_e:
            score_days = {d for d in daily
                          if (not dt_s or d >= dt_s.date()) and (not dt_e or d <= dt_e.date())}
            if not score_days:
                return {"user": user, "event_type": event_type, "analysis": analysis, "n_events": 0,
                        "summary": f"No {event_type} events for user {user} in that period; nothing to analyze."}
        span_start, span_end = _user_span(user, daily)
        result = PD.analyze_burst_pattern(daily, span_start, span_end, score_days=score_days,
                                          label=_EVENT_NOUN.get(event_type, "events"))
        result["user"] = user
        result["event_type"] = event_type
        result["total_matched"] = sum(daily.values())
        return result

    if analysis == "volume":
        # The BASELINE comes from the user's FULL history (so a narrow question such
        # as "what about 23/03?" is not judged against a one-day baseline); only the
        # days inside the asked window are scored. date_histogram aggregation = every
        # day exactly, no raw-event fetch, no 300-cap truncation.
        daily = _daily_counts(index, [{"term": {"user": user}}])
        if not daily:
            return {"user": user, "event_type": event_type, "analysis": analysis, "n_events": 0,
                    "summary": f"No {event_type} events found for user {user}; nothing to analyze."
                               + _empty_result_hint(user, event_type)}
        score_days = None
        dt_s = _parse_datetime(start_time, end_of_day=False)
        dt_e = _parse_datetime(end_time, end_of_day=True)
        if dt_s and dt_e and dt_s > dt_e:
            dt_s, dt_e = dt_e, dt_s
        if dt_s or dt_e:
            score_days = {d for d in daily
                          if (not dt_s or d >= dt_s.date()) and (not dt_e or d <= dt_e.date())}
            if not score_days:
                return {"user": user, "event_type": event_type, "analysis": analysis, "n_events": 0,
                        "summary": f"No {event_type} events for user {user} in that period; nothing to analyze."}
        result = PD.analyze_daily_volume_pattern(daily_counts=daily, score_days=score_days)
        result["user"] = user
        result["event_type"] = event_type
        result["total_matched"] = sum(c for d, c in daily.items() if score_days is None or d in score_days)
        return result

    # Time analysis needs individual timestamps, so fetch raw events (capped). Like the
    # volume branch, the BASELINE comes from the user's FULL history (no date filter) so a
    # narrow question ("was the 15/03 login odd?") is judged against the user's normal
    # schedule, not against that single day. Only events inside the asked window are scored.
    cap = PD.MAX_EVENTS_FOR_PATTERN_ANALYSIS
    base_must = [{"term": {"user": user}}]
    docs, total = _run_search(index, base_must, size=cap, sort_field=_EVENT_TYPE_SORT.get(event_type, "date"))
    score_days = None
    if tf is not None:
        # Guarantee the window's own events are present even if the cap truncated them,
        # then score only those days.
        win_docs, _ = _run_search(index, must, size=cap, sort_field=_EVENT_TYPE_SORT.get(event_type, "date"))
        seen = {d.get("id") or (d.get("user"), d.get("date")) for d in docs}
        for d in win_docs:
            if (d.get("id") or (d.get("user"), d.get("date"))) not in seen:
                docs.append(d)
        score_days = {d.get("date", "")[:10] for d in win_docs if d.get("date")}
    if not docs:
        return {"user": user, "event_type": event_type, "analysis": analysis, "n_events": 0,
                "summary": f"No {event_type} events found for user {user}; nothing to analyze."
                           + _empty_result_hint(user, event_type)}
    if score_days is not None and not score_days:
        return {"user": user, "event_type": event_type, "analysis": analysis, "n_events": 0,
                "summary": f"No {event_type} events for user {user} in that period; nothing to analyze."
                           + _empty_result_hint(user, event_type)}
    result = PD.analyze_time_of_day_pattern(docs, score_days=score_days)
    result["user"] = user
    result["event_type"] = event_type
    result["total_matched"] = total
    if total > cap:
        result["summary"] = (f"NOTE: user has {total} {event_type} events but the baseline used {cap} "
                             f"(safety cap) - the typical time may be approximate. ") + result["summary"]
    return result


_EVENT_NOUN = {"logon": "logon events", "device": "USB device events", "file": "removable-media file copies",
               "email": "emails", "http": "web visits"}


def _user_span(user: str, daily: dict):
    """The period over which this user was OBSERVED (first to last logon), falling back to the
    span of the activity itself. Used as the 'exposure' length for the burst test."""
    from datetime import datetime as _dt
    es = get_client()
    lo = hi = None
    try:
        r = es.search(index="insider-logon", size=0, query={"term": {"user": user}},
                      aggs={"mn": {"min": {"field": "date"}}, "mx": {"max": {"field": "date"}}})
        mn, mx = r["aggregations"]["mn"]["value"], r["aggregations"]["mx"]["value"]
        if mn is not None and mx is not None:
            lo, hi = _dt.utcfromtimestamp(mn / 1000).date(), _dt.utcfromtimestamp(mx / 1000).date()
    except Exception:  # noqa: BLE001 - fall back below
        pass
    days = sorted(daily)
    if lo is None or hi is None:
        lo, hi = days[0], days[-1]
    return min(lo, days[0]), max(hi, days[-1])


_STRIP_VERDICT = ("UNUSUAL - ", "NOTHING UNUSUAL - ")


def _strip_verdict(text: str) -> str:
    for p in _STRIP_VERDICT:
        if text.startswith(p):
            return text[len(p):]
    return text


def detect_anomalies(user: str, event_type: str = "logon", analysis: str = "all",
                     start_time: Optional[str] = None, end_time: Optional[str] = None):
    """Statistical anomaly detection for ONE user and one event type, relative to that user's
    own history. analysis = "time" | "volume" | "burst" runs one test; "all" (default) runs all
    three and merges them, so the caller (a small LLM) does not have to guess which test fits
    - an insider's tell can be an odd hour, a heavy day, or a sudden short burst."""
    if analysis != "all":
        return _detect_single(user, event_type, analysis, start_time, end_time)
    names = ("time", "volume", "burst")
    parts = {a: _detect_single(user, event_type, a, start_time, end_time) for a in names}
    if all("error" in p for p in parts.values()):
        return parts["time"]

    def flagged(p):
        return bool(p.get("outliers") or p.get("outlier_days"))

    hit = [a for a in names if flagged(parts[a])]
    if hit:
        summary = "UNUSUAL - " + " ".join(_strip_verdict(parts[a].get("summary", "")) for a in hit)
    else:
        summary = "NOTHING UNUSUAL - " + " ".join(_strip_verdict(parts[a].get("summary", "")) for a in names
                                                  if parts[a].get("summary"))
    computation = []
    for a in names:
        for line in parts[a].get("computation", []) or []:
            computation.append(f"[{a}] {line}")
    return {
        "user": user, "event_type": event_type, "analysis": "all",
        "found_by": hit,
        "outliers": [o for a in names for o in (parts[a].get("outliers") or [])][:20],
        "outlier_days": [o for a in names for o in (parts[a].get("outlier_days") or [])][:20],
        "method_explanation": " | ".join(f"{a}: {parts[a].get('method_explanation', '')}" for a in names
                                         if parts[a].get("method_explanation")),
        "computation": computation,
        "summary": summary,
    }


def _daily_counts(index: str, must: list) -> dict:
    """Per-day event counts for the query, via a date_histogram aggregation -
    returns {date_obj: count} for every day with >=1 event. No cap."""
    from datetime import date as _date
    es = get_client()
    body = {
        "query": {"bool": {"must": must}} if must else {"match_all": {}},
        "size": 0,
        "aggs": {"per_day": {"date_histogram": {"field": "date", "calendar_interval": "day",
                                                "min_doc_count": 1, "format": "yyyy-MM-dd"}}},
    }
    resp = es.search(index=index, body=body)
    out = {}
    for b in resp["aggregations"]["per_day"]["buckets"]:
        y, m, d = (int(x) for x in b["key_as_string"].split("-"))
        out[_date(y, m, d)] = b["doc_count"]
    return out


def _population_risk_signals(start_time: Optional[str] = None, end_time: Optional[str] = None,
                             max_users: int = 1200):
    """Compute the 4 risk signals (off-hours logons, device connects,
    removable-media file events, external emails) for EVERY user, via four
    Elasticsearch terms aggregations rather than per-user loops. Returns
    {user_id: {signal: count}} - the population matrix Isolation Forest needs."""
    es = get_client()
    tf_date = _time_range_filter("date", start_time, end_time)
    base_filter = [tf_date] if tf_date else []
    signals = {}

    def _agg(index, extra_must, label):
        body = {
            "query": {"bool": {"must": base_filter + extra_must}} if (base_filter or extra_must) else {"match_all": {}},
            "size": 0,
            "aggs": {"by_user": {"terms": {"field": "user", "size": max_users}}},
        }
        resp = es.search(index=index, body=body)
        for b in resp["aggregations"]["by_user"]["buckets"]:
            signals.setdefault(b["key"], {})[label] = b["doc_count"]

    _agg("insider-logon", [{"script": _OFF_HOURS_SCRIPT}], "off_hours_logons")
    _agg("insider-device", [], "device_connects")
    _agg("insider-file", [], "removable_media_file_events")
    _agg("insider-email", [{"script": {"script": {"source": "!doc['to'].value.endsWith('dtaa.com')"}}}], "external_emails")

    keys = ["off_hours_logons", "device_connects", "removable_media_file_events", "external_emails"]
    for u in signals:
        for k in keys:
            signals[u].setdefault(k, 0)
    return signals


def rank_user_anomaly(user: str, start_time: Optional[str] = None, end_time: Optional[str] = None):
    """Rank how anomalous ONE user is COMPARED TO THE WHOLE USER POPULATION,
    jointly across the 4 risk signals, using Isolation Forest (Liu, Ting &
    Zhou 2008). Complements compute_risk_score's fixed weights with a
    population-relative, data-driven rank (e.g. 'top 1% most anomalous')."""
    population = _population_risk_signals(start_time=start_time, end_time=end_time)
    return PD.analyze_population_outlier(user, population)
