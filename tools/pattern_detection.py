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
from scipy.stats import binom, poisson
from sklearn.ensemble import IsolationForest

MAX_EVENTS_FOR_PATTERN_ANALYSIS = 300  # safety ceiling; see agent.py's DATA COVERAGE rule
MODIFIED_ZSCORE_THRESHOLD = 3.5  # Iglewicz & Hoaglin (1993)'s recommended cutoff
# Volume (daily COUNT) analysis: Poisson upper-tail p-value (Turcotte et al. 2016, anomaly
# score = Pr(Y >= y)), Bonferroni-corrected over the days tested (Dunn 1961).
VOLUME_ALPHA = 0.001   # family-wise significance level; per-day level = VOLUME_ALPHA / n_days
LAMBDA_FLOOR = 1.0     # a weekday with a ~0 baseline is not evidence the rate is truly 0
DIP_TEST_ALPHA = 0.05  # standard significance level for the dip test's p-value


# CERT r4.2 stores timestamps as "M/D/YYYY HH:MM:SS" (e.g. "10/21/2010 00:22:06"),
# while the synthetic eval data uses ISO. Try ISO first, then the CERT format, so the
# time-of-day analysis works on the real corpus and not only on seeded data.
_CERT_DT_FORMATS = ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M:%S")


def _parse_dt(value: str) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", ""))
    except (ValueError, AttributeError):
        pass
    for fmt in _CERT_DT_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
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
        scores = np.zeros_like(deviations)
        is_outlier = _density_outliers(deviations)

    outliers = []
    for i in range(len(parsed)):
        if not is_outlier[i]:
            continue
        o = {"date": parsed[i][1].isoformat(), "hour": round(float(hours[i]), 2),
             "hours_from_usual": round(abs(float(deviations[i])), 2), "raw_event": parsed[i][0]}
        if method == "modified_zscore":
            o["zscore"] = round(float(scores[i]), 1)
        outliers.append(o)
    normal_hours = hours[~is_outlier]
    baseline = (f"{int(np.median(normal_hours)):02d}:{int((np.median(normal_hours) % 1) * 60):02d}"
                if len(normal_hours) else "n/a")
    med_d = float(np.median(deviations))
    mad_d = float(np.median(np.abs(deviations - med_d)))
    scale = mad_d if mad_d > 0 else (float(np.mean(np.abs(deviations - med_d))) or 1e-9)
    return {"method": method, "unimodal": unimodal, "p_value": p_value,
            "n": len(parsed), "typical_time": baseline, "outliers": outliers,
            "mad_hours": round(scale, 2)}


def analyze_time_of_day_pattern(events: list, date_field: str = "date",
                                group_field: str = "activity", score_days: set = None) -> dict:
    """Finds events whose time-of-day breaks this user's/host's own pattern.
    `events` should already be the FULL matching set for one user/host (see
    agent.py's DATA COVERAGE rule), capped at MAX_EVENTS_FOR_PATTERN_ANALYSIS.

    When the events carry a `group_field` (e.g. 'activity' = Logon/Logoff, or
    Connect/Disconnect), each value is analyzed SEPARATELY: a Logon cluster at
    22:00 and a Logoff cluster at 06:00 are two naturally different times, so
    mixing them would make even a perfectly regular schedule look multimodal
    and defeat the single-baseline test. Analyzing each activity on its own
    keeps the normal case unimodal so the dip test measures real
    schedule irregularity, not the trivial logon-vs-logoff split.

    `score_days`: if given (a set of datetime.date), the baseline (typical time +
    MAD) is still built from ALL events, but only outliers whose date is in this
    set are reported - so a narrow question ('was X's 15/03 login odd?') is judged
    against the user's full history, not against that one day alone."""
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

    # Baseline is built from the full history above; now keep only the outliers that
    # fall inside the asked window (if any). The typical_time / MAD stay as computed.
    if score_days is not None:
        for gr in group_results.values():
            if "outliers" in gr:
                gr["outliers"] = [o for o in gr["outliers"] if o["date"][:10] in score_days]
        all_outliers = [o for o in all_outliers if o["date"][:10] in score_days]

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
        if gr["method"] == "insufficient_data":
            parts.append(f"Not enough {label} events ({gr['n']}) to tell what is normal for this user.")
            continue
        multi = not gr.get("unimodal", True)
        routine = (f"more than one regular {label} schedule (such as rotating shifts)" if multi
                   else f"a regular {label} time around {gr['typical_time']}")
        if gr["outliers"]:
            ev = "; ".join(f"{d} at {t}" for d, t in (_date_time(o["date"]) for o in gr["outliers"][:5]))
            n_out = len(gr["outliers"])
            parts.append(
                f"This user normally keeps {routine}. "
                f"{n_out} {label}{'s' if n_out > 1 else ''} did not fit that: {ev}."
            )
        else:
            parts.append(f"This user keeps {routine}, and every {label} fits it - nothing out of the ordinary.")

    methods = sorted({r.get("method") for r in group_results.values()
                      if r.get("method") in ("modified_zscore", "dbscan")})
    name_map = {"modified_zscore": "Modified Z-score", "dbscan": "DBSCAN"}
    used = ", ".join(name_map[m] for m in methods) or "n/a"
    method_explanation = (
        f"Factor analysed: time-of-day of each {group_field if has_groups else 'event'} vs this user's own history "
        f"(hours handled on a 24h circle so 23:00 and 01:00 count as close). "
        f"Hartigan's Dip Test decides, per activity, whether the schedule is one cluster or several, then applies: {used}. "
        f"Modified Z-score: M = 0.6745·(value − median)/MAD, flagged when |M| ≥ {MODIFIED_ZSCORE_THRESHOLD} "
        f"(MeanAD fallback when MAD = 0); robust because it uses median/MAD, not mean/std."
    )
    # Worked chain with the ACTUAL numbers, for the UI.
    computation = [
        f"Step 1 — Data: {len(parsed)} events from the user's full history form the baseline"
        + (f"; only events on {', '.join(sorted(score_days))} are scored" if score_days else "")
        + (", split by activity type (each analysed separately)." if has_groups else "."),
    ]
    for g, gr in group_results.items():
        if gr.get("method") == "insufficient_data":
            continue
        gname = g if has_groups else "event"
        mad_h = gr.get("mad_hours", 0)
        computation.append(
            f"Step 2 — {gname}: this user's usual time = {gr['typical_time']} "
            f"(median clock-time of their {gr['n']} {gname}s)."
        )
        computation.append(
            f"Step 3 — {gname}: on normal days the time barely moves; the typical wiggle around "
            f"{gr['typical_time']} is only ±{mad_h}h (that is the MAD, in hours)."
        )
        for o in gr.get("outliers", []):
            t = o["date"][11:16]
            if "zscore" in o:
                computation.append(
                    f"Step 4 — {o['date'][:10]} at {t}: that is {o['hours_from_usual']}h away from the usual "
                    f"{gr['typical_time']} → M = 0.6745 × {o['hours_from_usual']} / {mad_h:.2f} ≈ {o['zscore']} "
                    f"→ |{o['zscore']}| ≥ {MODIFIED_ZSCORE_THRESHOLD} ⇒ UNUSUAL."
                )
            else:
                computation.append(
                    f"Step 4 — {o['date'][:10]} at {t}: {o['hours_from_usual']}h from the nearest of this "
                    f"user's regular schedules → in no dense cluster ⇒ UNUSUAL (density clustering)."
                )
    if not all_outliers:
        computation.append("Step 4 — Every event fell within the user's usual time(s); none crossed the threshold.")
    return {
        "analysis": "time_of_day",
        "grouped_by": group_field if has_groups else None,
        "n_events_analyzed": len(parsed),
        "n_outliers": len(all_outliers),
        "outliers": all_outliers[:20],
        "per_group": {g: {k: v for k, v in r.items() if k != "outliers"} for g, r in group_results.items()},
        "method_explanation": method_explanation,
        "computation": computation,
        # Lead with an unambiguous verdict so the final answer cannot read "every event fits"
        # in one sentence and drop the flagged event as harmless in the next.
        "summary": (("UNUSUAL - " if all_outliers else "NOTHING UNUSUAL - ") + " ".join(parts)),
    }


def analyze_daily_volume_pattern(events: list = None, date_field: str = "date",
                                 daily_counts: dict = None, score_days: set = None) -> dict:
    """Finds DAYS whose event COUNT is unusual relative to this user's/host's
    own typical count for that day of the week - a distinct question from
    'is this one event's time unusual' (use analyze_time_of_day_pattern for that).

    Pass EITHER `daily_counts` ({date: count}, preferred - computed by an ES
    aggregation so every day is counted with no cap) OR raw `events`.

    `score_days`: if given, the baseline (lambda per weekday) is built from ALL
    days in `daily_counts` (the user's full history) but only these days are
    scored/reported. This keeps a narrow question ("what about 23/03?") from
    being judged against a one-day baseline."""
    if daily_counts is not None:
        counts_by_day = dict(daily_counts)
    else:
        events = (events or [])[:MAX_EVENTS_FOR_PATTERN_ANALYSIS]
        parsed_dates = [_parse_dt(e.get(date_field, "")) for e in events]
        parsed_dates = [d for d in parsed_dates if d is not None]
        if not parsed_dates:
            return {"method": "insufficient_data", "summary": "No timestamped events to analyze."}
        counts_by_day = defaultdict(int)
        for d in parsed_dates:
            counts_by_day[d.date()] += 1
    if not counts_by_day:
        return {"method": "insufficient_data", "summary": "No events to analyze."}
    by_weekday = defaultdict(list)
    for day, count in counts_by_day.items():
        by_weekday[day.weekday()].append((day, count))

    # Daily counts are COUNT data, so the natural model is Poisson, not a
    # continuous-data z-score (which blows up +1 into "8x the wiggle" when a
    # user is very regular). lambda = this user's typical count for the SAME
    # weekday (median, robust to a few spikes), floored at LAMBDA_FLOOR so a
    # weekday with zero history is not treated as "rate exactly 0".
    # Anomaly score = upper-tail probability Pr(X >= count | lambda), as in
    # Turcotte et al. (2016); Bonferroni (Dunn 1961) corrects for testing every day.
    _wd_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    rows = []  # (day, count, weekday_median, lambda, p)
    for weekday, day_counts in by_weekday.items():
        counts = np.array([c for _, c in day_counts])
        med = float(np.median(counts))
        lam = max(med, LAMBDA_FLOOR)
        for (day, count) in day_counts:
            rows.append((day, count, med, lam, float(poisson.sf(count - 1, lam))))
    baseline_days = len(rows)
    if score_days is not None:
        rows = [r for r in rows if r[0] in score_days]
    n_tests = len(rows)
    if n_tests == 0:
        return {"method": "insufficient_data", "summary": "No days in the requested window to analyze."}
    alpha = VOLUME_ALPHA / n_tests
    method = "poisson_tail"
    # Only upward deviations matter for volume anomalies (an unusually BUSY day,
    # e.g. mass file copy/exfiltration); a quiet day is not a security signal.
    flagged = [r for r in rows if r[4] < alpha and r[1] > r[3]]

    outliers = [
        {"date": day.isoformat(), "count": count, "typical_for_that_weekday": lam,
         "weekday": _wd_names[day.weekday()], "p_value": p}
        for (day, count, med, lam, p) in flagged
    ]
    outliers.sort(key=lambda o: o["date"])

    n_events = int(sum(counts_by_day.values()))
    _all_counts = sorted(counts_by_day.items())
    _counts_preview = ", ".join(f"{d.strftime('%m-%d')}={c}" for d, c in _all_counts[:8])
    computation = [
        f"Step 1 — Data: {n_events} events over the user's full history ({baseline_days} active days) form the baseline; "
        f"{n_tests} day(s) in the asked period are scored.",
        f"Step 2 — Daily counts (first days): {_counts_preview}, ...",
        f"Step 3 — Significance bar: {n_tests} days are tested, so each day must have probability below "
        f"α = {VOLUME_ALPHA} / {n_tests} = {alpha:.1e} to count as unusual (Bonferroni correction).",
    ]

    def _explain(day, count, med, lam, p, verdict_flag):
        wd = _wd_names[day.weekday()]
        same_wd = sorted(c for (d, c) in counts_by_day.items() if d.weekday() == day.weekday())
        floor_note = f" (raised to the minimum {LAMBDA_FLOOR:g})" if lam > med else ""
        return [
            f"Step 4 — {day.isoformat()} ({wd}): all {wd}s had counts {same_wd} → typical λ = median = {med:g}{floor_note}.",
            f"Step 5 — Chance of seeing {count} or more events on a day when about {lam:g} is normal: "
            f"P(X ≥ {count} | λ={lam:g}) = {p:.2e}.",
            (f"Step 6 — {p:.2e} < α={alpha:.1e} ⇒ too unlikely to be chance ⇒ flagged UNUSUAL."
             if verdict_flag else
             f"Step 6 — {p:.2e} ≥ α={alpha:.1e} ⇒ this is within normal random variation ⇒ NOT flagged."),
        ]

    for (day, count, med, lam, p) in sorted(flagged, key=lambda r: r[0])[:5]:
        computation.extend(_explain(day, count, med, lam, p, True))
    if not flagged:
        top = min((r for r in rows if r[1] > r[3]), key=lambda r: r[4], default=None)
        if top is not None:
            computation.append("Closest call (busiest day relative to its weekday norm):")
            computation.extend(_explain(*top, False))
        else:
            computation.append("No day exceeded its weekday norm; nothing flagged.")

    method_explanation = (
        "Factor analysed: number of events per day (count data). λ = the user's typical count for that same "
        "weekday (median, minimum 1). Each day gets P = Pr(X ≥ count | Poisson(λ)); a day is flagged only if "
        f"P < α = {VOLUME_ALPHA}/N_days (Bonferroni). Only upward spikes count. "
        "Refs: Turcotte et al. 2016 (Poisson upper-tail anomaly score); Dunn 1961 (Bonferroni)."
    )
    return {
        "method": method,
        "method_explanation": method_explanation,
        "computation": computation,
        "n_days_analyzed": n_tests,
        "baseline_days": baseline_days,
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


BURST_WINDOW_DAYS = 14   # design choice: how short a stretch counts as a "burst"


def analyze_burst_pattern(daily_counts: dict, span_start, span_end, window_days: int = BURST_WINDOW_DAYS,
                          score_days: set = None, label: str = "events") -> dict:
    """Detects a BURST: a short stretch in which a user did far more of an activity than the
    rest of their whole observed history would predict - the typical shape of an insider
    who suddenly STARTS using USB, uploading, or mailing a competitor.

    Why a concentration test instead of a baseline comparison: for a user who had never used
    the activity before, the whole history IS the attack, so any "usual level/time" built from
    it is built from the attack itself and nothing looks unusual (the baseline is contaminated).
    A concentration test needs no clean baseline. Under the null hypothesis that the user's N
    events are spread evenly over their L observed days, the number falling in a window of w
    days is Binomial(N, w/L); a window is flagged when P(X >= k) is below alpha divided by the
    number of non-overlapping windows tested (Bonferroni, Dunn 1961). This is the classic
    scan-statistic idea (Kulldorff-style temporal scan), kept simple; window length and alpha
    are design choices, not values taken from a paper."""
    from datetime import timedelta
    N = int(sum(daily_counts.values()))
    L = (span_end - span_start).days + 1
    if N < 3:
        return {"method": "insufficient_data", "outlier_days": [],
                "summary": f"Only {N} {label} in this user's history - too few to tell a burst from normal."}
    if window_days >= L / 2:
        return {"method": "insufficient_data", "outlier_days": [],
                "summary": "This user's observed history is too short to tell a short burst from normal."}
    p0 = window_days / L
    m_tests = max(1, int(math.ceil(L / window_days)))
    alpha = VOLUME_ALPHA / m_tests

    # window counts via prefix sums over the observed span
    day0 = span_start
    counts = [0] * L
    for d, c in daily_counts.items():
        i = (d - day0).days
        if 0 <= i < L:
            counts[i] += c
    pref = [0]
    for c in counts:
        pref.append(pref[-1] + c)
    flagged = []   # (start_idx, k, p)
    for i in range(0, L - window_days + 1):
        k = pref[i + window_days] - pref[i]
        if k >= 2:
            pv = float(binom.sf(k - 1, N, p0))
            if pv < alpha:
                flagged.append((i, k, pv))

    # merge overlapping/adjacent flagged windows into bursts
    bursts = []
    for i, k, pv in flagged:
        if bursts and i <= bursts[-1]["end_idx"] + 1:
            b = bursts[-1]
            b["end_idx"] = max(b["end_idx"], i + window_days - 1)
            b["p"] = min(b["p"], pv)
            b["k"] = max(b["k"], k)
        else:
            bursts.append({"start_idx": i, "end_idx": i + window_days - 1, "p": pv, "k": k})
    out = []
    for b in bursts:
        s_d = day0 + timedelta(days=b["start_idx"])
        e_d = day0 + timedelta(days=b["end_idx"])
        in_burst = sum(c for d, c in daily_counts.items() if s_d <= d <= e_d)
        # tighten the reported range to the days that actually had events
        active = sorted(d for d in daily_counts if s_d <= d <= e_d)
        if active:
            s_d, e_d = active[0], active[-1]
        if score_days is not None and not any(s_d <= sd <= e_d for sd in score_days):
            continue
        out.append({"date": s_d.isoformat(), "end": e_d.isoformat(), "count": in_burst,
                    "total_events": N, "p_value": b["p"]})

    computation = [
        f"Step 1 — This user has {N} {label} in total, over {L} observed days ({span_start} to {span_end}).",
        f"Step 2 — If those {N} were spread evenly, a {window_days}-day window would hold each one with "
        f"probability {window_days}/{L} = {p0:.3f}.",
        f"Step 3 — Significance bar: {m_tests} separate {window_days}-day windows are tested, so a window must have "
        f"probability below α = {VOLUME_ALPHA} / {m_tests} = {alpha:.1e} (Bonferroni).",
    ]
    for o in out[:5]:
        k = o["count"]
        computation.append(
            f"Step 4 — {o['date']} to {o['end']}: {k} of the {N} {label} fall in one {window_days}-day stretch. "
            f"Chance of that many by luck: P(X ≥ {k}) = {o['p_value']:.1e} < α={alpha:.1e} ⇒ UNUSUAL burst."
        )
    if not out:
        best = max(range(0, L - window_days + 1), key=lambda i: pref[i + window_days] - pref[i])
        kb = pref[best + window_days] - pref[best]
        pb = float(binom.sf(kb - 1, N, p0))
        computation.append(
            f"Step 4 — Closest call: the busiest {window_days}-day stretch ({day0 + timedelta(days=best)}) holds {kb} of "
            f"{N}; chance by luck P(X ≥ {kb}) = {pb:.1e} ≥ α={alpha:.1e} ⇒ within normal spread, not flagged."
        )
    if out:
        ev = "; ".join(f"{o['date']} to {o['end']} ({o['count']} of {o['total_events']} {label})" for o in out[:3])
        summary = (f"UNUSUAL - this user's {label} are heavily concentrated in a short stretch: {ev}. "
                   f"That is far more than an even spread over their {L}-day history would give.")
    else:
        summary = f"NOTHING UNUSUAL - this user's {label} are spread across their history with no short stretch standing out."
    return {
        "method": "burst_scan",
        "method_explanation": (
            f"Factor analysed: how concentrated this activity is in time. N events over L observed days; a "
            f"{window_days}-day window is flagged when P(X ≥ k | Binomial(N, {window_days}/L)) < "
            f"{VOLUME_ALPHA}/(L/{window_days}) (Bonferroni). Needs no clean baseline, so it still works when the "
            "activity only exists because of the attack (the user never did it before)."),
        "computation": computation,
        "n_bursts": len(out),
        "outlier_days": out[:20],
        "summary": summary,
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

    method_explanation = (
        f"Method: Isolation Forest over all {len(users)} users. Factors (4, compared jointly): "
        "off-hours logons, device connects, removable-media file copies, external emails. "
        "The model measures how easily each user is isolated from the rest; a user that separates "
        "quickly is more anomalous. Output is this user's rank/percentile within the population."
    )
    computation = [
        f"Step 1 — Data: 4 activity signals computed for EVERY one of the {len(users)} users "
        "(via Elasticsearch aggregations).",
        f"Step 2 — This user's 4 signals = [off-hours logons={sig.get('off_hours_logons', 0)}, "
        f"device connects={sig.get('device_connects', 0)}, removable-media files={sig.get('removable_media_file_events', 0)}, "
        f"external emails={sig.get('external_emails', 0)}].",
        "Step 3 — Isolation Forest builds random trees and measures how few splits it takes to isolate each "
        "user; a user that separates almost immediately is an outlier.",
        f"Step 4 — This user was isolated faster than almost everyone → ranked #{user_rank} of {len(users)} "
        f"most anomalous → top {top_pct:.1f}% of the organisation.",
    ]
    return {
        "method": "isolation_forest",
        "method_explanation": method_explanation,
        "computation": computation,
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
