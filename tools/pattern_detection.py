"""Deterministic statistical pattern/anomaly detection over a user's or host's
own event history, used by the agent when a question asks about patterns,
timing, or anomalies rather than a simple count (Section: Discussion, "Full
history coverage" + "Pattern detection" additions).

Every branch below is chosen by an objective statistical test or a structural
fact about the data - never by an LLM guess - so the same input always
produces the same answer (reproducible, citable in the paper):

  - Hartigan's Dip Test (Hartigan & Hartigan, 1985, Annals of Statistics;
    Hartigan, 1985, JRSS-C) decides whether a set of values forms one cluster
    (unimodal) or several (multimodal) - NOT a guess.
  - If unimodal: Modified Z-score (Iglewicz & Hoaglin, 1993) flags outliers
    via median/MAD, robust to the very outlier it is looking for.
  - If multimodal (e.g. a user who genuinely works rotating shifts): DBSCAN
    density clustering is used instead, since Modified Z-score's single-median
    assumption would otherwise flag an entire second, legitimate cluster.
  - "Time-of-day" values are circular (23:00 and 01:00 are close, not 22
    hours apart) - handled via circular mean/deviation before either test,
    not naive linear statistics.
  - "Volume" questions (is the COUNT of events on this day unusual) use a
    day-of-week baseline (each day's count compared to the typical count for
    that weekday) before the same unimodal/multimodal decision - a distinct
    question from "is this one event's time unusual."
  - Multivariate questions (does this user look anomalous across several
    signals at once) use Isolation Forest (Liu et al., 2008) scored against
    the whole user population, complementing compute_risk_score's fixed-weight
    heuristic with a population-relative, data-driven rank.
"""
import math
from collections import defaultdict
from datetime import datetime
from typing import Optional

import numpy as np
from diptest import diptest
from sklearn.cluster import DBSCAN
from sklearn.ensemble import IsolationForest

MAX_EVENTS_FOR_PATTERN_ANALYSIS = 300  # safety ceiling; see agent.py's DATA COVERAGE rule
MODIFIED_ZSCORE_THRESHOLD = 3.5  # Iglewicz & Hoaglin (1993)'s recommended cutoff
DIP_TEST_ALPHA = 0.05  # standard significance level for the dip test's p-value


def _parse_dt(value: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(value.replace("Z", ""))
    except (ValueError, AttributeError):
        return None


def _circular_hour_deviation(hours: np.ndarray) -> np.ndarray:
    """Converts hour-of-day (0-24, fractional) to points on a 24h circle and
    returns each point's angular distance (in hours) from the circular mean -
    correct handling of the 23:00/01:00-are-close wraparound that naive
    linear mean/stdev on raw hour values gets wrong."""
    angles = hours / 24.0 * 2 * math.pi
    mean_angle = math.atan2(np.mean(np.sin(angles)), np.mean(np.cos(angles)))
    # Signed angular difference wrapped to [-pi, pi], then back to hours.
    diff = (angles - mean_angle + math.pi) % (2 * math.pi) - math.pi
    return diff / (2 * math.pi) * 24.0


def _modified_zscore(values: np.ndarray) -> np.ndarray:
    """Iglewicz & Hoaglin (1993) modified z-score.

    Primary:   M_i = 0.6745 * (x_i - median) / MAD.
    When MAD = 0 (more than half the points sit exactly on the median - common
    for small-integer count data), Iglewicz & Hoaglin's own recommended
    fallback is the mean-absolute-deviation form M_i = (x_i - median) /
    (1.253314 * MeanAD). Using a near-zero MAD floor instead would make even a
    trivial +/-1 deviation look infinitely significant - the source of
    false positives on low-variance volume data."""
    median = np.median(values)
    mad = np.median(np.abs(values - median))
    if mad > 0:
        return 0.6745 * (values - median) / mad
    mean_ad = np.mean(np.abs(values - median))
    if mean_ad == 0:
        return np.zeros_like(values, dtype=float)  # truly constant: no outliers
    return (values - median) / (1.253314 * mean_ad)


def _is_unimodal(values: np.ndarray) -> tuple:
    """Hartigan's Dip Test. Returns (is_unimodal, p_value). Needs >=4 points;
    fewer than that is assumed unimodal (not enough data to claim otherwise)."""
    if len(values) < 4 or np.ptp(values) == 0:
        return True, 1.0
    _, p_value = diptest(values.astype(np.float64))
    return p_value > DIP_TEST_ALPHA, p_value


def _density_outliers(values: np.ndarray) -> np.ndarray:
    """DBSCAN: points not assigned to any dense cluster (label -1) are the
    outliers, used instead of Modified Z-score once the dip test shows the
    data has more than one legitimate cluster (e.g. rotating shifts)."""
    eps = max(np.std(values) * 0.5, 1e-6)
    labels = DBSCAN(eps=eps, min_samples=max(2, len(values) // 10)).fit_predict(values.reshape(-1, 1))
    return labels == -1


def _analyze_time_group(parsed: list) -> dict:
    """Core time-of-day outlier logic for ONE homogeneous group of events
    (each item is (raw_event, datetime)). Picks Modified Z-score vs DBSCAN by
    Hartigan's dip test on the circular-hour deviations."""
    hours = np.array([dt.hour + dt.minute / 60.0 for _, dt in parsed])
    deviations = _circular_hour_deviation(hours)
    unimodal, p_value = _is_unimodal(deviations)

    if unimodal:
        method = "modified_zscore"
        scores = _modified_zscore(deviations)
        is_outlier = np.abs(scores) >= MODIFIED_ZSCORE_THRESHOLD
    else:
        method = "dbscan"
        is_outlier = _density_outliers(deviations)

    outliers = [
        {"date": parsed[i][1].isoformat(), "hour": round(float(hours[i]), 2), "raw_event": parsed[i][0]}
        for i in range(len(parsed)) if is_outlier[i]
    ]
    normal_hours = hours[~is_outlier]
    baseline = (f"{int(np.median(normal_hours)):02d}:{int((np.median(normal_hours) % 1) * 60):02d}"
                if len(normal_hours) else "n/a")
    return {"method": method, "unimodal": unimodal, "p_value": p_value,
            "n": len(parsed), "typical_time": baseline, "outliers": outliers}


def analyze_time_of_day_pattern(events: list, date_field: str = "date",
                                group_field: str = "activity") -> dict:
    """Finds events whose time-of-day breaks this user's/host's own pattern.
    `events` should already be the FULL matching set for one user/host (see
    agent.py's DATA COVERAGE rule), capped at MAX_EVENTS_FOR_PATTERN_ANALYSIS.

    When the events carry a `group_field` (e.g. 'activity' = Logon/Logoff, or
    Connect/Disconnect), each value is analyzed SEPARATELY: a Logon cluster at
    22:00 and a Logoff cluster at 06:00 are two naturally different times, so
    mixing them would make even a perfectly regular schedule look multimodal
    and defeat the single-baseline test. Analyzing each activity on its own
    keeps the normal case unimodal so the dip test measures real
    schedule irregularity, not the trivial logon-vs-logoff split."""
    events = events[:MAX_EVENTS_FOR_PATTERN_ANALYSIS]
    parsed = [(e, _parse_dt(e.get(date_field, ""))) for e in events]
    parsed = [(e, dt) for e, dt in parsed if dt is not None]
    if len(parsed) < 4:
        return {"method": "insufficient_data", "n": len(parsed),
                "summary": f"Only {len(parsed)} timestamped events - too few to establish a pattern."}

    groups = defaultdict(list)
    has_groups = any(group_field in e for e, _ in parsed)
    for e, dt in parsed:
        groups[e.get(group_field, "_all") if has_groups else "_all"].append((e, dt))

    group_results, all_outliers = {}, []
    for gname, gparsed in groups.items():
        if len(gparsed) < 4:
            # Too few of this activity type to model on its own - report but
            # don't force a statistical verdict on 1-3 points.
            group_results[gname] = {"method": "insufficient_data", "n": len(gparsed), "outliers": []}
            continue
        gr = _analyze_time_group(gparsed)
        group_results[gname] = gr
        for o in gr["outliers"]:
            all_outliers.append({**o, "activity": gname})

    # Human-facing summary: plain clock times (HH:MM), plain dates, no internal
    # statistical terms (baseline / dip p / z-score / method names stay only in
    # the structured `per_group` field for debugging). The agent reads `summary`.
    def _date_time(iso):
        return iso[:10], iso[11:16]  # (YYYY-MM-DD, HH:MM)

    parts = []
    for gname, gr in group_results.items():
        label = (gname.lower() if has_groups else "activity")
        # Multimodal = the user keeps MORE THAN ONE regular schedule (e.g. rotating
        # shifts). A single "typical time" would be a meaningless average of the two,
        # so phrase it as multiple routines rather than one.
        multi = not gr.get("unimodal", True)
        routine = (f"more than one regular {label} schedule (such as rotating shifts)" if multi
                   else f"a regular {label} time around {gr['typical_time']}")
        if gr["method"] == "insufficient_data":
            parts.append(f"Not enough {label} events ({gr['n']}) to tell what is normal for this user.")
        elif gr["outliers"]:
            ev = "; ".join(f"{d} at {t}" for d, t in (_date_time(o["date"]) for o in gr["outliers"][:5]))
            n_out = len(gr["outliers"])
            parts.append(
                f"This user normally keeps {routine}. "
                f"{n_out} {label}{'s' if n_out > 1 else ''} did not fit that: {ev}."
            )
        else:
            parts.append(f"This user keeps {routine}, and every {label} fits it - nothing out of the ordinary.")

    return {
        "analysis": "time_of_day",
        "grouped_by": group_field if has_groups else None,
        "n_events_analyzed": len(parsed),
        "n_outliers": len(all_outliers),
        "outliers": all_outliers[:20],
        "per_group": {g: {k: v for k, v in r.items() if k != "outliers"} for g, r in group_results.items()},
        "summary": " ".join(parts),
    }


def analyze_daily_volume_pattern(events: list, date_field: str = "date") -> dict:
    """Finds DAYS whose event COUNT is unusual relative to this user's/host's
    own typical count for that day of the week - a distinct question from
    'is this one event's time unusual' (use analyze_time_of_day_pattern for that)."""
    events = events[:MAX_EVENTS_FOR_PATTERN_ANALYSIS]
    parsed_dates = [_parse_dt(e.get(date_field, "")) for e in events]
    parsed_dates = [d for d in parsed_dates if d is not None]
    if not parsed_dates:
        return {"method": "insufficient_data", "summary": "No timestamped events to analyze."}

    counts_by_day = defaultdict(int)
    for d in parsed_dates:
        counts_by_day[d.date()] += 1
    by_weekday = defaultdict(list)
    for day, count in counts_by_day.items():
        by_weekday[day.weekday()].append((day, count))

    # Seasonal baseline: each day's residual = its count minus the MEDIAN
    # count for that same weekday (e.g. every Monday compared only to other
    # Mondays) - the lightweight, explainable equivalent of the weekly
    # seasonal component in Seasonal-Hybrid ESD-style decomposition.
    residuals, day_lookup = [], []
    for weekday, day_counts in by_weekday.items():
        counts = np.array([c for _, c in day_counts])
        baseline = np.median(counts)
        for (day, count) in day_counts:
            residuals.append(count - baseline)
            day_lookup.append((day, count, baseline))

    # Volume (daily count) uses Modified Z-score DIRECTLY, not the dip-test ->
    # DBSCAN routing that time-of-day analysis uses. A daily-count spike is a
    # high outlier against one typical level, not one of several legitimate
    # "clusters" (the rotating-shift case that justifies DBSCAN for TIME data).
    # Running DBSCAN here is actively harmful: two similar spikes would form
    # their own 2-point "cluster" (min_samples) and escape detection, and ±1
    # integer jitter would be over-split. Modified Z-score with the MeanAD
    # fallback (see _modified_zscore) handles both correctly.
    residuals_arr = np.array(residuals, dtype=float)
    method = "modified_zscore"
    scores = _modified_zscore(residuals_arr)
    # Only upward deviations matter for volume anomalies (an unusually BUSY day,
    # e.g. mass file copy/exfiltration); a quiet day is not a security signal.
    is_outlier = (scores >= MODIFIED_ZSCORE_THRESHOLD)

    outliers = [
        {"date": day.isoformat(), "count": count, "typical_for_that_weekday": baseline}
        for (day, count, baseline), flag in zip(day_lookup, is_outlier) if flag
    ]
    outliers.sort(key=lambda o: o["date"])

    return {
        "method": method,
        "n_days_analyzed": len(day_lookup),
        "n_outlier_days": len(outliers),
        "outlier_days": outliers[:20],
        "summary": (
            (f"On most days this user has only a handful of events, but {len(outliers)} day(s) stand out "
             f"with a far higher number: "
             + "; ".join(f"{o['date']} ({o['count']} events, versus about {o['typical_for_that_weekday']:.0f} on a normal day)"
                         for o in outliers[:5]) + ".")
            if outliers else
            "The user's day-to-day activity volume is steady, with no day standing out as unusually busy."
        ),
    }


def analyze_population_outlier(user: str, population_signals: dict) -> dict:
    """Isolation Forest (Liu, Ting & Zhou, 2008) scored against the whole user
    population's 4 risk signals, complementing compute_risk_score's fixed
    weights with a population-relative, data-driven anomaly rank.

    `population_signals` maps user_id -> {"off_hours_logons": int,
    "device_connects": int, "removable_media_file_events": int,
    "external_emails": int} for every user to compare against (the same
    4 signals compute_risk_score already computes)."""
    users = list(population_signals.keys())
    if user not in population_signals or len(users) < 10:
        return {"method": "insufficient_population",
                "summary": f"Need a population of at least 10 users for a meaningful comparison; have {len(users)}."}

    keys = ["off_hours_logons", "device_connects", "removable_media_file_events", "external_emails"]
    X = np.array([[population_signals[u].get(k, 0) for k in keys] for u in users])
    model = IsolationForest(contamination="auto", random_state=0).fit(X)
    scores = model.decision_function(X)  # lower = more anomalous
    ranks = scores.argsort()  # most anomalous first

    user_idx = users.index(user)
    user_rank = int(np.where(ranks == user_idx)[0][0]) + 1  # 1-indexed, 1 = most anomalous
    top_pct = 100 * user_rank / len(users)
    sig = population_signals[user]
    # Plain-language standing + the raw signal counts as the supporting evidence.
    if top_pct <= 5:
        standing = f"stands out as one of the most unusual users in the whole organisation (more unusual than about {100 - top_pct:.0f}% of everyone)"
    elif top_pct <= 25:
        standing = f"is on the more unusual side compared to the rest of the organisation (more unusual than about {100 - top_pct:.0f}% of everyone)"
    else:
        standing = f"looks fairly ordinary compared to the rest of the organisation (more unusual than only about {100 - top_pct:.0f}% of everyone)"

    return {
        "method": "isolation_forest",
        "population_size": len(users),
        "user_anomaly_rank": user_rank,
        "user_percentile": round(100 * (1 - user_rank / len(users)), 1),
        "user_signals": sig,
        "summary": (
            f"Looking at {user}'s activity next to all {len(users)} other users, this user {standing}. "
            f"Their activity: {sig.get('off_hours_logons', 0)} after-hours logons, "
            f"{sig.get('device_connects', 0)} USB/device connections, "
            f"{sig.get('removable_media_file_events', 0)} files copied to removable media, and "
            f"{sig.get('external_emails', 0)} emails to outside the company."
        ),
    }
