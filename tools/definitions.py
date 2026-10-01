"""JSON-schema tool definitions passed to Ollama's /api/chat `tools` param.
Keep descriptions explicit about domain (insider-threat vs infra) so a single
9B model can route correctly without a separate classifier model.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_logon_events",
            "description": (
                "Find logon/logoff events for an INTERNAL USER on a workstation. "
                "Use for questions about LOGON BEHAVIOR: what time, which machine, any off-hours anomalies. "
                "Do NOT use for server/infrastructure incidents."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "user": {"type": "string", "description": "user id, e.g. AAM0658. Leave blank to ask about the whole organization."},
                    "start_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. ALWAYS use yyyy-MM-dd format (e.g. 2010-10-23), NOT dd/mm/yyyy, to avoid day/month confusion."},
                    "end_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. Same yyyy-MM-dd format as start_time."},
                    "off_hours_only": {"type": "boolean", "description": "true = only return logons outside business hours (before 7am or after 7pm)"},
                    "limit": {"type": "integer", "description": "max number of sample results to show, default 10 (the total count stays accurate even with a small limit)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_device_events",
            "description": "Find removable storage device (USB) connect/disconnect events for a user. Use for questions about USB/removable media.",
            "parameters": {
                "type": "object",
                "properties": {
                    "user": {"type": "string"},
                    "start_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. ALWAYS use yyyy-MM-dd format (e.g. 2010-10-23), NOT dd/mm/yyyy, to avoid day/month confusion."},
                    "end_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. Same yyyy-MM-dd format as start_time."},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_file_events",
            "description": (
                "Find FILE COPIES TO REMOVABLE STORAGE (USB) events for a user - every result "
                "returned is one file copied to removable media. Use for questions about data hoarding, "
                "copying sensitive files off the network."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "user": {"type": "string"},
                    "start_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. ALWAYS use yyyy-MM-dd format (e.g. 2010-10-23), NOT dd/mm/yyyy, to avoid day/month confusion."},
                    "end_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. Same yyyy-MM-dd format as start_time."},
                    "filename_contains": {"type": "string", "description": "filter by a keyword in the file name"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_email_events",
            "description": (
                "Find email send/receive events for a user. external_only=true restricts to email sent outside the "
                "company domain (dtaa.com). Use for questions about email exfiltration, unusual communication."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "user": {"type": "string"},
                    "start_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. ALWAYS use yyyy-MM-dd format (e.g. 2010-10-23), NOT dd/mm/yyyy, to avoid day/month confusion."},
                    "end_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. Same yyyy-MM-dd format as start_time."},
                    "external_only": {"type": "boolean"},
                    "min_attachments": {"type": "integer", "description": "filter for emails with at least X attachments"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_http_events",
            "description": (
                "Find web browsing events for a user. url_contains filters by a keyword in the URL "
                "(e.g. 'wikileaks', 'dropbox', 'indeed', 'monster' for job hunting/cloud uploads). "
                "Use for questions about unusual web browsing."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "user": {"type": "string"},
                    "start_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. ALWAYS use yyyy-MM-dd format (e.g. 2010-10-23), NOT dd/mm/yyyy, to avoid day/month confusion."},
                    "end_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. Same yyyy-MM-dd format as start_time."},
                    "url_contains": {"type": "string"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_ldap_record",
            "description": "Look up HR information (department, role, direct manager) for a user from the LDAP/HR snapshot.",
            "parameters": {
                "type": "object",
                "properties": {"user": {"type": "string"}},
                "required": ["user"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "aggregate_by_user",
            "description": "Count/rank the number of events per user for one log type - use for 'which are the top N users who...'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_type": {"type": "string", "enum": ["logon", "device", "file", "email", "http"]},
                    "start_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. ALWAYS use yyyy-MM-dd format (e.g. 2010-10-23), NOT dd/mm/yyyy, to avoid day/month confusion."},
                    "end_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. Same yyyy-MM-dd format as start_time."},
                    "top_n": {"type": "integer"},
                },
                "required": ["event_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compute_risk_score",
            "description": (
                "Compute an aggregate insider-threat risk score for one specific user, based on off-hours logons, "
                "USB use, copying files to removable media, and external email. Use when asked 'does user X pose a risk', "
                "'what is user X's risk score'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "user": {"type": "string"},
                    "start_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. ALWAYS use yyyy-MM-dd format (e.g. 2010-10-23), NOT dd/mm/yyyy, to avoid day/month confusion."},
                    "end_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. Same yyyy-MM-dd format as start_time."},
                },
                "required": ["user"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_system_events",
            "description": (
                "Find INFRASTRUCTURE events from the system syslog: server/service crashes, restarts, downtime, "
                "system errors, AND ALSO SSH/auth-failure and brute-force events at the SERVER/OPERATING-SYSTEM "
                "level (not employee logons on a workstation). "
                "Use for questions about SYSTEM INCIDENTS, a server going down, a service being down, SSH "
                "password-guessing attacks. "
                "severity: info|warning|critical (critical=crash/panic/segfault, warning=auth failure/error/denied - "
                "do NOT default to severity='critical' just because the user used a word like 'serious'; if unsure, "
                "CALL THE TOOL WITHOUT a severity filter to get everything and assess it yourself). "
                "Do NOT make up start_time/end_time if the user did not give an explicit time bound - leave them "
                "blank to fetch all available data."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "host": {"type": "string"},
                    "start_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. ALWAYS use yyyy-MM-dd format (e.g. 2026-06-15), NOT dd/mm/yyyy."},
                    "end_time": {"type": "string", "description": "Only fill in if the user gave an explicit time bound. Same yyyy-MM-dd format as start_time."},
                    "severity": {"type": "string", "enum": ["info", "warning", "critical"], "description": "leave blank if unsure, will fetch all severities"},
                    "process": {"type": "string"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
]
