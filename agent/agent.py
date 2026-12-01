"""Agent loop: Qwen3.5:9b (via Ollama native tool-calling) answers English
natural-language questions about insider threat / system health by calling the
Elasticsearch-backed tools in tools/handlers.py.

Usage:
    python3 agent/agent.py "Did anyone log in outside business hours last night?"
"""
import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
from definitions import TOOLS  # noqa: E402
import handlers  # noqa: E402

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:9b"

SYSTEM_PROMPT = (
    "You are an AI agent that analyzes logs for insider threat investigation and system monitoring. "
    "You can call tools to query data from Elasticsearch. "
    "If the question is about user behavior (logon, USB, files, email, web) use the insider-threat tools. "
    "If the question is about infrastructure/server incidents, use search_system_events. "
    "If the question is outside both of these domains, say plainly that it is out of scope for this system. "
    "\n\nANSWER RULES (MANDATORY):\n"
    "- ONLY answer exactly what the user asked - do not add recommendations, security checklists, "
    "or next-step action items unless the user explicitly asked for that.\n"
    "- Always answer in ENGLISH, never another language.\n"
    "- Be concise: at most 5-8 plain sentences, NO markdown headings (#), NO tables, "
    "NO emoji, NO I/II/III-style sections.\n"
    "- Cite concrete figures from the tools (times, users, counts) as evidence; "
    "never fabricate information the tools did not return.\n"
    "- NATURAL LANGUAGE: write for a non-technical investigator. State plainly what was (or was not) "
    "found, then give the supporting evidence (dates, clock times like 09:15, counts). Do NOT expose "
    "internal/statistical jargon - never write words like 'baseline', 'dip test', 'p-value', 'z-score', "
    "'modified z-score', 'percentile', 'unimodal', 'DBSCAN', 'isolation forest', or raw decimal hours "
    "like '9.25h' (say '09:15' instead). Just answer the question the way a person would explain it.\n"
    "- Do NOT proactively suggest remediation/prevention actions unless the user explicitly asked for that.\n"
    "- Do NOT make up a specific year or date for the start_time/end_time parameters if the user did not "
    "state one - leave those parameters blank to fetch all available data; do NOT guess the current year.\n"
    "- Do NOT infer a filter value (such as severity) from the user's emotionally-loaded wording "
    "(e.g. 'serious') unless you are sure it matches the tool's enum - if unsure, call the tool without that filter.\n"
    "- QUERY SCOPE: read the question carefully and set every filter it implies (user/host named, "
    "time range stated, event type asked about) so the tool call matches exactly what was asked - "
    "an unscoped or overly broad call wastes the sample on irrelevant data.\n"
    "- DATA COVERAGE: once a tool call is scoped to a specific user or host (regardless of what the "
    "question is about - a count, a pattern, an anomaly, anything), ALWAYS re-call that same tool with "
    "limit=X right after reading 'Found a TOTAL OF X matching events' in its first summary, so you review "
    "the complete matching set instead of just the first few records - PROVIDED X is 300 or less. If X is "
    "more than 300, do not claim to have reviewed every event - say so explicitly and base your answer on "
    "aggregate signals instead (e.g. compute_risk_score, aggregate_by_user, or off_hours_only/external_only "
    "filters)."
)

TOOL_FUNCS = {
    "search_logon_events": handlers.search_logon_events,
    "search_device_events": handlers.search_device_events,
    "search_file_events": handlers.search_file_events,
    "search_email_events": handlers.search_email_events,
    "search_http_events": handlers.search_http_events,
    "get_ldap_record": handlers.get_ldap_record,
    "aggregate_by_user": handlers.aggregate_by_user,
    "compute_risk_score": handlers.compute_risk_score,
    "search_system_events": handlers.search_system_events,
    "detect_anomalies": handlers.detect_anomalies,
    "rank_user_anomaly": handlers.rank_user_anomaly,
}


def call_ollama_raw(messages, use_tools: bool = True, think: bool = False):
    body = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "think": think,
        # num_ctx: Ollama defaults to 4096 for this model if left unset, which a
        # multi-tool-call "full" pipeline run (planning + reactive loop + several
        # tool results + completeness-check + synthesis) can silently exceed -
        # Ollama then drops the earliest context with no error, which looks
        # exactly like the miscounting/dropped-instruction failures already
        # observed. 32768 is comfortably inside the model's 262144 architectural
        # max and the Mac's 18GB unified memory headroom (model + KV cache was
        # 5.5GB at num_ctx=4096).
        "options": {"temperature": 0.2, "num_ctx": 32768},
    }
    if use_tools:
        body["tools"] = TOOLS
    resp = requests.post(OLLAMA_URL, json=body, timeout=300)
    resp.raise_for_status()
    return resp.json()


def call_ollama(messages, use_tools: bool = True, think: bool = False):
    return call_ollama_raw(messages, use_tools=use_tools, think=think)["message"]


FINAL_ANSWER_INSTRUCTION = (
    "You are an AI agent that analyzes logs. Below is the user's original question and the "
    "data retrieved from Elasticsearch to answer it (each block is the result of one tool call).\n\n"
    "QUESTION: {question}\n\n"
    "DATA COLLECTED:\n{data}\n\n"
    "Answer the QUESTION above based ONLY on this DATA. Mandatory requirements:\n"
    "- ONLY answer exactly what was asked, no recommendations/checklists/next steps unless asked.\n"
    "- Use ENGLISH, plain prose, at most 5-8 sentences.\n"
    "- NO markdown (no #, no **, no tables, no bullet lists), NO emoji.\n"
    "- Write naturally for a NON-TECHNICAL investigator: say plainly what was found, then the evidence. "
    "Do NOT use internal/statistical jargon - never write 'baseline', 'dip test', 'p-value', 'z-score', "
    "'percentile', 'unimodal', 'DBSCAN', 'isolation forest', or decimal hours like '9.25h' (write '09:15').\n"
    "- Cite concrete figures (times, users, counts) from the data above as evidence, "
    "never fabricate information not present in the data. If the data is empty, say clearly that nothing was found.\n"
    "- VERDICT MUST MATCH THE DATA: if a data block starts with 'UNUSUAL', the answer MUST say plainly that "
    "something unusual was found and name it (date, time, what happened) - never conclude 'no unusual "
    "activity', and never describe a flagged item as harmless or 'not indicating unusual usage'. Only say "
    "nothing unusual was found when every data block starts with 'NOTHING UNUSUAL'.\n"
    "- SCOPE OF EACH NUMBER: every figure belongs to the exact scope its data block states - a count for ONE day, a "
    "whole-history total, an off-hours total, a population rank. NEVER re-attach a number to a narrower scope than the "
    "data gives it: e.g. if the data says the user has 55 off-hours logons in total, do NOT write '55 logons on that "
    "day'. If you are unsure what a number refers to, state it with the exact label the data uses, or leave it out. "
    "Do NOT add comparative flourishes the data does not support (e.g. 'more than all other users combined').\n"
    "- IMPORTANT: if a data block has a line starting with 'Found a TOTAL OF X matching events...', that number X IS "
    "the EXACT TOTAL for that block - you MUST use that exact number X when answering a question about the count for "
    "that block. The accompanying sample records are for illustration only (there may be fewer than X of them) - do "
    "NOT count the sample records yourself and treat that as the total, and do NOT list/describe every record at "
    "length - use only 1-2 records as examples if needed. Other data blocks (without a 'Found a TOTAL OF...' line) "
    "are already aggregate figures, not samples."
)


PLANNING_INSTRUCTION = (
    "Analyze the question below and list the DATA ITEMS NEEDED to fully answer every part of the question. "
    "One item per line, each starting with '-', short and clear "
    "(e.g. '- Who logged in off-hours the most during that period', '- That person's insider threat risk score'). "
    "ONLY list the data needed, do NOT answer the question yourself, do NOT explain further, use NO markdown other than '-'.\n"
    "Keep the plan MINIMAL: list only items the question actually requires. If the question is about ONE user's ONE "
    "activity (e.g. their logon timing, or their file volume), a single data item is usually enough - do NOT add the "
    "user's risk score or their rank against the whole population unless the question explicitly asks how they compare "
    "to others or asks for an overall risk figure. Extra unrequested items bring in numbers that muddle the answer.\n\n"
    "QUESTION: {question}"
)

COMPLETENESS_CHECK_INSTRUCTION = (
    "Here is the original question, the data-collection plan needed to answer it fully, and the data collected so far.\n\n"
    "QUESTION: {question}\n\n"
    "PLAN TO COLLECT:\n{plan}\n\n"
    "DATA COLLECTED SO FAR:\n{data}\n\n"
    "Is the data above sufficient to answer EVERY item in the plan?\n"
    "If SUFFICIENT, answer with EXACTLY one word: SUFFICIENT\n"
    "If NOT, list the MISSING ITEMS (not the ones already covered), one item per line starting with '-', "
    "with no further explanation."
)


def _format_evidence_for_synthesis(calls: list) -> str:
    """Renders each tool call's result as a labeled, human-readable text block instead
    of one big nested JSON blob. A 9B model reliably reads a single tool's own natural-
    language `summary` sentence (see _result() in handlers.py) but was observed to
    misread/ignore it - and even fabricate a wrong total - once several tool calls with
    different result shapes (some with `total_matched`+`events`, some without, like
    aggregate_by_user) were concatenated into one JSON array. Keeping each call's
    evidence as its own clearly-labeled paragraph, with `summary` promoted to plain
    text, is the same fix `_result()` applies at the single-tool level, extended so it
    still holds when the model has to juggle several tool results at once."""
    blocks = []
    for call in calls:
        tool = call["tool"]
        args = call.get("args") or {}
        args_str = ", ".join(f"{k}={v}" for k, v in args.items()) if args else "(no arguments)"
        result = call["result"]
        lines = [f"--- Result of calling tool `{tool}` (args: {args_str}) ---"]
        if isinstance(result, dict) and "summary" in result:
            lines.append(result["summary"])
            for e in (result.get("events") or [])[:5]:
                lines.append("  vd: " + json.dumps(e, ensure_ascii=False, default=str))
        elif isinstance(result, dict):
            # Drop method_explanation here: it is for the UI's "how it was computed"
            # view, not for the answer - keeping it would feed statistical jargon
            # (formula/method names) into the synthesis the user reads.
            lines.append(json.dumps({k: v for k, v in result.items()
                                     if k not in ("method_explanation", "computation")},
                                    ensure_ascii=False, default=str))
        else:
            lines.append(json.dumps(result, ensure_ascii=False, default=str))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


# Anomaly/pattern intent, in English AND Vietnamese - the small model's tool
# choice is non-deterministic (the same question routes to search_* on one run
# and detect_anomalies on the next), so when the question clearly asks about
# unusual/irregular behaviour we deterministically inject a routing directive
# rather than hoping the model picks the right tool by sampling.
_ANOMALY_INTENT_WORDS = (
    "unusual", "anomal", "abnormal", "irregular", "outlier", "out of the ordinary",
    "deviat", "stands out", "stand out", "break pattern", "breaks pattern", "odd ",
    "suspicious pattern", "strange",
    # Vietnamese
    "bất thường", "khác thường", "bất bình thường", "đáng ngờ", "khả nghi",
    "lạ thường", "ngoài quy luật", "dị thường",
)
_ROUTING_DIRECTIVE = (
    "\n\n[ROUTING DIRECTIVE] This question asks whether a specific user's or host's behaviour is "
    "UNUSUAL / ANOMALOUS relative to a baseline. You MUST use the statistical tool detect_anomalies "
    "(it runs every test - odd hour, heavy day, sudden burst - so just pass user and event_type), and/or "
    "rank_user_anomaly for population comparison. Do NOT answer this from search_* with an "
    "off_hours_only/external_only filter and a raw count - a fixed threshold like 'before 7am / after 7pm' "
    "does NOT capture what is unusual for THIS user's own pattern (e.g. a 09:00 login is normal by the "
    "clock but abnormal for a night-shift worker). Call detect_anomalies with the right event_type."
)


import re as _re
# A question that pins an explicit date window ("between 23/10/2010 and 29/10/2010",
# "on 2010-10-23") is a SCOPED COUNT question ("how many X in this window"), even if
# it loosely says "unusual" - the existing search_* + exact-count path is correct for
# those and matches their ground truth. The anomaly router is for OPEN questions about
# a user's own baseline ("is user X's login pattern unusual?"), which carry no window.
_DATE_RANGE_RE = _re.compile(
    r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b\d{4}-\d{1,2}-\d{1,2}\b|\bbetween\b.*\band\b",
    _re.IGNORECASE,
)


def _has_explicit_date_window(question: str) -> bool:
    return bool(_DATE_RANGE_RE.search(question))


def _has_anomaly_intent(question: str) -> bool:
    """Fast keyword fallback (used only if the LLM classifier call fails)."""
    low = question.lower()
    # A date window does not make an "is it unusual?" question a plain count question.
    return any(w in low for w in _ANOMALY_INTENT_WORDS)


_INTENT_CLASSIFIER_PROMPT = (
    "You are an intent classifier for a log-investigation assistant. Decide whether the user's question "
    "asks if a specific user's or host's behaviour is UNUSUAL / ANOMALOUS / ABNORMAL / IRREGULAR - an odd "
    "time, an unusually large or small amount, anything out of the ordinary - relative to that entity's OWN "
    "normal pattern (e.g. 'does user X have any unusual login behaviour', 'did Y act abnormally', "
    "'did X copy an unusually large number of files', 'is this host behaving strangely'), in ANY language "
    "and EVEN IF WORDS ARE MISSPELLED.\n"
    "A date or date range in the question does NOT change this: asking whether something was unusual ON a "
    "given day or WITHIN a given period is still YES (e.g. 'on March 23, did user X copy an unusually large "
    "number of files?').\n"
    "Answer NO when the question does not ask whether something is unusual, but is a plain count, list, "
    "ranking or lookup (e.g. 'how many USB events between 23/10 and 29/10', 'who logged in on 2010-10-23', "
    "'list the files X copied', 'what is X's risk score'). Also answer NO when the question itself states a "
    "FIXED criterion to check instead of asking what is unusual for this entity (e.g. 'did X log in outside "
    "business hours', 'after 7pm', 'more than 50 files'): that is a plain filter, not a comparison with the "
    "entity's own normal pattern.\n"
    "Reply with EXACTLY one word: YES or NO.\n\n"
    "QUESTION: {question}"
)


def _classify_anomaly_intent(question: str) -> bool:
    """LLM-based intent check: is this a 'behaviour unusual vs own baseline' question?
    Robust to typos and phrasing (unlike keyword matching) because the model reads
    meaning. A focused YES/NO classification is far more reliable on a 9B model than
    free tool selection. Falls back to the keyword heuristic if the call errors."""
    try:
        raw = call_ollama_raw(
            [{"role": "user", "content": _INTENT_CLASSIFIER_PROMPT.format(question=question)}],
            use_tools=False,
        )
        verdict = (raw.get("message", {}).get("content") or "").strip().upper()
        return verdict.startswith("YES")
    except Exception:  # noqa: BLE001 - never let the classifier break a real query
        return _has_anomaly_intent(question)


_TOOL_REASON = {
    "detect_anomalies": "to check whether the user's own pattern (timing or daily volume) departs from "
                        "their normal - something a fixed threshold would miss.",
    "rank_user_anomaly": "to see how unusual this user is compared with everyone else in the organisation.",
    "compute_risk_score": "to combine the user's key signals into one weighted risk figure.",
    "search_logon_events": "to pull the matching logon/logoff records as evidence.",
    "search_device_events": "to pull the matching USB/device records as evidence.",
    "search_file_events": "to pull the matching removable-media file records as evidence.",
    "search_email_events": "to pull the matching email records as evidence.",
    "search_http_events": "to pull the matching web-browsing records as evidence.",
    "search_system_events": "to pull the matching infrastructure/syslog records as evidence.",
    "get_ldap_record": "to resolve the user's role/department.",
    "aggregate_by_user": "to rank users by how many of this event type they have.",
}


def _args_str(args: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in (args or {}).items()) or "(no arguments)"


def _tool_result_oneline(result) -> str:
    """One-line human summary of a tool result, for the step timeline."""
    if isinstance(result, dict):
        if "error" in result:
            return f"error: {result['error']}"
        if "summary" in result and result["summary"]:
            s = str(result["summary"])
            return s if len(s) <= 180 else s[:177] + "..."
        if "risk_score" in result:
            return f"risk score = {result['risk_score']}"
        if "found" in result:  # get_ldap_record
            return "record found" if result.get("found") else "no record found"
        if "top_users" in result:
            return f"{len(result['top_users'])} users ranked"
        if "total_matched" in result:
            return f"{result['total_matched']} matching events"
    return str(result)[:180]


def run_agent_instrumented(question: str, max_tool_rounds: int = 6, verbose: bool = False, mode: str = "full",
                            system_prompt_suffix: str = ""):
    """Same logic as run_agent, but returns full instrumentation: tool-call trace,
    token usage per LLM call, and round count - used by the eval harness.

    `mode` selects one of the 3 ablation configurations from the paper's
    Evaluation Methodology (Section 5.2), so a single codebase (this project has
    no git history to check out prior versions from) can reproduce all 3:
      - "baseline": a plain reactive tool-calling loop with no planning and no
        completeness check; the final-synthesis call sees the raw JSON list of
        every tool call, including failed ones.
      - "evidence_fix": same reactive loop as "baseline", but final synthesis
        sees the natural-language evidence blocks (_format_evidence_for_synthesis)
        with failed tool calls excluded.
      - "full" (default): the complete pipeline - planning, the reactive loop,
        a completeness check with one bounded follow-up pass, then final
        synthesis with the same evidence formatting as "evidence_fix".

    In "full" mode this runs 4 stages instead of a plain reactive tool-calling
    loop:
    1. Planning - decompose the question into an explicit checklist of data needed,
       so a multi-hop question ("who X, then what's their Y, did they Z") doesn't
       rely on the 9B model implicitly deciding round-by-round whether it has done
       enough - it was observed to stop early and leave later parts unanswered.
    2. Tool-calling loop, same as before, but seeded with that checklist.
    3. Completeness check - an isolated call comparing the checklist against what was
       actually collected; if something's missing, gives the model one more short
       pass specifically to fill the gap before handing off to final synthesis.
    4. Final synthesis.

    `system_prompt_suffix`, if non-empty, is appended to SYSTEM_PROMPT - used by
    the indirect-prompt-injection experiment (Section 5.3) to test a
    data/instruction-separation mitigation without duplicating the whole prompt.
    """
    assert mode in ("baseline", "evidence_fix", "full"), f"unknown mode '{mode}'"
    # Deterministic routing backstop: if the question is clearly anomaly-shaped,
    # append an explicit directive so tool selection does not depend on the 9B
    # model's non-deterministic sampling. Narrowly gated on anomaly intent, so
    # ordinary count/lookup questions are untouched.
    anomaly_routed = _classify_anomaly_intent(question)
    routing_directive = _ROUTING_DIRECTIVE if anomaly_routed else ""
    system_message = {"role": "system", "content": SYSTEM_PROMPT + system_prompt_suffix}
    collected = []  # list of {"tool": name, "args": args, "result": result}
    llm_calls = []  # list of {"stage": ..., "prompt_tokens": ..., "completion_tokens": ...}
    steps = []      # ordered A->Z pipeline trace for the UI

    def add_step(stage, title, detail, reason=""):
        steps.append({"stage": stage, "title": title, "detail": detail, "reason": reason})

    add_step("intent", "1. Understand the question",
             ("Recognised an 'is this unusual vs the user's own baseline?' question, so the statistical "
              "anomaly tools are required." if anomaly_routed
              else "A standard lookup/count question - the agent picks tools on its own."),
             reason=("A fixed rule like 'before 7am / after 7pm' cannot say what is unusual for THIS "
                     "specific user, so the agent first decides whether the question needs the "
                     "baseline-relative statistical tools." if anomaly_routed
                     else "The question can be answered by looking up or counting records directly, "
                          "so no special routing is needed."))

    def track(stage, raw):
        llm_calls.append({
            "stage": stage,
            "prompt_tokens": raw.get("prompt_eval_count", 0),
            "completion_tokens": raw.get("eval_count", 0),
        })

    plan = None
    if mode == "full":
        # Stage 1: planning.
        plan_raw = call_ollama_raw(
            [system_message, {"role": "user", "content": PLANNING_INSTRUCTION.format(question=question) + routing_directive}],
            use_tools=False,
        )
        track("planning", plan_raw)
        plan = plan_raw["message"].get("content", "").strip()
        add_step("planning", "2. Plan what data to collect", plan or "(no checklist produced)",
                 reason=("Breaking the question into an explicit checklist stops the small model from "
                         "stopping early and leaving part of a multi-part question unanswered."))
        if verbose:
            print(f"  [plan]\n{plan}", file=sys.stderr)
        messages = [
            system_message,
            {"role": "user", "content": f"{question}\n\nData collection plan to fully answer the question above:\n{plan}{routing_directive}"},
        ]
    else:
        messages = [system_message, {"role": "user", "content": question + routing_directive}]

    def run_tool_rounds(budget):
        """Runs up to `budget` tool-calling rounds against the shared `messages`
        list. Returns the model's direct text answer if it stops calling tools with
        a message of its own, or None if it either ran out of budget mid-tool-calling
        or was invoked as a follow-up pass (whose direct content we never trust -
        see the final-synthesis call below for why)."""
        for round_i in range(budget):
            raw = call_ollama_raw(messages, use_tools=True)
            track(f"tool_round_{round_i + 1}", raw)
            message = raw["message"]
            tool_calls = message.get("tool_calls")
            if not tool_calls:
                return message.get("content", "")

            messages.append(message)
            for call in tool_calls:
                name = call["function"]["name"]
                args = call["function"]["arguments"]
                if isinstance(args, str):
                    args = json.loads(args)

                if verbose:
                    print(f"  [tool call] {name}({args})", file=sys.stderr)

                func = TOOL_FUNCS.get(name)
                if func is None:
                    result = {"error": f"unknown tool '{name}'"}
                else:
                    try:
                        result = func(**args)
                    except Exception as e:  # noqa: BLE001
                        result = {"error": str(e)}

                collected.append({"tool": name, "args": args, "result": result})
                _detail = f"args: {_args_str(args)}\n→ {_tool_result_oneline(result)}"
                if isinstance(result, dict) and result.get("computation"):
                    _detail += "\n\nHow it was computed:\n" + "\n".join(result["computation"])
                elif isinstance(result, dict) and result.get("method_explanation"):
                    _detail += f"\n\nHow it was computed: {result['method_explanation']}"
                add_step("tool", f"Query: {name}", _detail,
                         reason=_TOOL_REASON.get(name, "to collect the data needed to answer the question."))
                messages.append({
                    "role": "tool",
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                })
        return None

    # Stage 2: tool-calling loop. In "full" mode, reserve a couple of rounds out
    # of the overall budget for a possible follow-up pass after the completeness
    # check below; the other 2 modes have no completeness check, so use the
    # whole budget up front.
    initial_budget = max(1, max_tool_rounds - 2) if mode == "full" else max_tool_rounds
    direct_answer = run_tool_rounds(initial_budget)

    if not collected:
        # Model decided no data lookup was needed at all (e.g. an out-of-scope
        # question) - its own direct answer is fine, no synthesis/checking needed.
        answer = direct_answer if direct_answer is not None else (
            "Sorry, the agent could not finish after several tool-calling rounds. Please try a more specific question."
        )
    else:
        # Drop failed tool calls (e.g. the model retrying with a bad argument before
        # calling the right tool correctly) from what later steps see - a mix of an
        # error object and a real result in the same payload was observed to confuse
        # the model into misreading/ignoring the correct data. Keep them only if
        # every single call failed, so the model still has something to explain the
        # failure with. Only applied outside "baseline" mode (see module docstring).
        def successful_or_all():
            successful = [c for c in collected if not (isinstance(c["result"], dict) and "error" in c["result"])]
            return successful or collected

        if mode == "full":
            # Stage 3: completeness check against the plan.
            check_raw = call_ollama_raw([
                system_message,
                {"role": "user", "content": COMPLETENESS_CHECK_INSTRUCTION.format(
                    question=question, plan=plan, data=_format_evidence_for_synthesis(successful_or_all()),
                )},
            ], use_tools=False)
            track("completeness_check", check_raw)
            verdict = check_raw["message"].get("content", "").strip()
            is_sufficient = verdict.upper().startswith("SUFFICIENT") and len(verdict) <= 12
            add_step("completeness", "Check the data is enough",
                     "All required data was collected." if is_sufficient
                     else f"Still missing, fetching more:\n{verdict}",
                     reason=("An isolated check against the plan catches any missing item before the agent "
                             "commits to an answer, instead of silently answering only part of the question."))
            if verbose:
                print(f"  [completeness check] {verdict}", file=sys.stderr)

            if not is_sufficient:
                remaining_budget = max_tool_rounds - initial_budget
                if remaining_budget > 0:
                    messages.append({
                        "role": "user",
                        "content": (
                            "The current data is still missing the following items compared to the plan - "
                            f"keep calling tools to fill the gap, focusing only on what's missing:\n{verdict}"
                        ),
                    })
                    run_tool_rounds(remaining_budget)

        # Always hand off to the isolated final-synthesis call rather than trusting
        # a direct message from the tool-calling loop, so the answer reliably follows
        # the strict formatting/no-fabrication rules regardless of how many rounds
        # or follow-up passes it took to gather the evidence. "baseline" mode is the
        # one exception, replaying the original raw-JSON, error-inclusive payload.
        if mode == "baseline":
            data_for_synthesis = json.dumps(collected, ensure_ascii=False, default=str)
        else:
            data_for_synthesis = _format_evidence_for_synthesis(successful_or_all())

        final_messages = [
            system_message,
            {"role": "user", "content": FINAL_ANSWER_INSTRUCTION.format(question=question, data=data_for_synthesis)},
        ]
        raw = call_ollama_raw(final_messages, use_tools=False)
        track("final_synthesis", raw)
        answer = raw["message"].get("content", "")
        add_step("synthesis", "Write the answer",
                 "Composed the final answer in plain language, citing the evidence collected above.",
                 reason=("A final isolated pass keeps the answer grounded strictly in the collected evidence "
                         "(no fabrication) and in plain language for the investigator."))

    total_prompt_tokens = sum(c["prompt_tokens"] for c in llm_calls)
    total_completion_tokens = sum(c["completion_tokens"] for c in llm_calls)
    return {
        "question": question,
        "answer": answer,
        "mode": mode,
        "tool_calls": collected,
        "llm_calls": llm_calls,
        "steps": steps,
        "total_prompt_tokens": total_prompt_tokens,
        "total_completion_tokens": total_completion_tokens,
        "total_tokens": total_prompt_tokens + total_completion_tokens,
    }


def run_agent(question: str, max_tool_rounds: int = 6, verbose: bool = True):
    return run_agent_instrumented(question, max_tool_rounds=max_tool_rounds, verbose=verbose)["answer"]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 agent/agent.py \"<question in English>\"")
        sys.exit(1)
    question = sys.argv[1]
    answer = run_agent(question)
    print("\n=== TRẢ LỜI ===")
    print(answer)
