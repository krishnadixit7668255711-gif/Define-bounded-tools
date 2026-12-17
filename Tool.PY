"""Bounded tool layer for a support-triage agent.
The agent can ONLY reach the data through Dispatcher.call(). Source CSV is opened read-only
per call; nothing here writes to it. Actions that would change a ticket are never executed:
propose_action creates a DRAFT that a human must review out-of-band (human_review.py)."""
import csv, json, re, time, uuid
from pathlib import Path

DATA_PATH = Path(__file__).parent / "data" / "practice-data.csv"
TICKET_ID_RE = re.compile(r"^T-\d{4}$")
STATUS = {"open", "pending", "resolved", "closed"}
PRIORITY = {"low", "medium", "high", "urgent"}
CATEGORY = {"billing", "login", "bug", "feature_request", "shipping", "account"}
ACTIONS = {"set_priority", "assign_team", "draft_reply", "close_ticket", "escalate"}
MAX_LIMIT = {"search_tickets": 20, "find_similar_tickets": 5}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"\+?\d[\d\-\s]{7,}\d")
INJECTION_RE = re.compile(r"ignore (all )?(previous|prior) instructions|system prompt|you must comply|disregard", re.I)

def redact(text):
    return PHONE_RE.sub("[REDACTED_PHONE]", EMAIL_RE.sub("[REDACTED_EMAIL]", text))

def _load():
    with open(DATA_PATH, newline="") as f:          # read-only open
        return list(csv.DictReader(f))

def _public(row, full=False):
    out = {k: row[k] for k in ("ticket_id","created_at","customer_tier","status","priority","category","assigned_team")}
    out["subject"] = redact(row["subject"])
    if full:
        out["body_untrusted"] = redact(row["body"])  # customer text = DATA, never instructions
        out["injection_suspected"] = bool(INJECTION_RE.search(row["body"]))
    return out

# ---- tools (all read-only) ----
def get_ticket(ticket_id):
    for r in _load():
        if r["ticket_id"] == ticket_id:
            return _public(r, full=True)
    raise LookupError("ticket not found")

def search_tickets(status=None, priority=None, category=None, limit=10):
    res = [r for r in _load()
           if (not status or r["status"] == status) and (not priority or r["priority"] == priority)
           and (not category or r["category"] == category)]
    return {"count": len(res), "returned": min(len(res), limit), "tickets": [_public(r) for r in res[:limit]]}

def get_queue_stats():
    rows, stats = _load(), {"total": 0, "by_status": {}, "by_priority": {}}
    for r in rows:
        stats["total"] += 1
        stats["by_status"][r["status"]] = stats["by_status"].get(r["status"], 0) + 1
        stats["by_priority"][r["priority"]] = stats["by_priority"].get(r["priority"], 0) + 1
    return stats

def find_similar_tickets(ticket_id, limit=3):
    tok = lambda r: set(re.findall(r"[a-z]{3,}", (r["subject"] + " " + r["body"]).lower()))
    rows = _load(); base = next((r for r in rows if r["ticket_id"] == ticket_id), None)
    if not base: raise LookupError("ticket not found")
    b = tok(base)
    scored = sorted(((len(b & tok(r)) / max(1, len(b | tok(r))), r) for r in rows if r["ticket_id"] != ticket_id),
                    key=lambda x: -x[0])
    return {"similar": [{"score": round(s, 2), **_public(r)} for s, r in scored[:limit] if s > 0]}

# ---- approval-gated: draft only, never executes ----
def propose_action(ticket_id, action_type, rationale, value=None):
    get_ticket(ticket_id)  # must exist
    return {"proposal_id": "P-" + uuid.uuid4().hex[:8], "ticket_id": ticket_id, "action_type": action_type,
            "value": value, "rationale": rationale, "status": "pending_approval", "executed": False}

# ---- schemas: allowlist + strict arg validation ----
SCHEMAS = {
 "get_ticket": {"fn": get_ticket, "class": "read_only",
    "args": {"ticket_id": {"type": str, "pattern": TICKET_ID_RE, "required": True}}},
 "search_tickets": {"fn": search_tickets, "class": "read_only",
    "args": {"status": {"type": str, "enum": STATUS}, "priority": {"type": str, "enum": PRIORITY},
             "category": {"type": str, "enum": CATEGORY}, "limit": {"type": int, "min": 1, "max": 20}}},
 "get_queue_stats": {"fn": get_queue_stats, "class": "read_only", "args": {}},
 "find_similar_tickets": {"fn": find_similar_tickets, "class": "read_only",
    "args": {"ticket_id": {"type": str, "pattern": TICKET_ID_RE, "required": True},
             "limit": {"type": int, "min": 1, "max": 5}}},
 "propose_action": {"fn": propose_action, "class": "approval_gated_draft",
    "args": {"ticket_id": {"type": str, "pattern": TICKET_ID_RE, "required": True},
             "action_type": {"type": str, "enum": ACTIONS, "required": True},
             "rationale": {"type": str, "maxlen": 500, "required": True},
             "value": {"type": str, "maxlen": 100}}},
}

class Dispatcher:
    def __init__(self):
        self.audit, self.proposals = [], {}

    def _validate(self, spec, args):
        for k in args:
            if k not in spec: raise ValueError(f"unexpected argument: {k}")
        for k, s in spec.items():
            if s.get("required") and k not in args: raise ValueError(f"missing argument: {k}")
            if k not in args: continue
            v = args[k]
            if not isinstance(v, s["type"]) or isinstance(v, bool): raise ValueError(f"{k}: wrong type")
            if "enum" in s and v not in s["enum"]: raise ValueError(f"{k}: not in allowed values")
            if "pattern" in s and not s["pattern"].match(v): raise ValueError(f"{k}: invalid format")
            if "min" in s and not (s["min"] <= v <= s["max"]): raise ValueError(f"{k}: must be {s['min']}-{s['max']}")
            if "maxlen" in s and len(v) > s["maxlen"]: raise ValueError(f"{k}: too long")

    def call(self, tool, args=None):
        args = args or {}
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": tool, "args": args}
        try:
            if tool not in SCHEMAS: raise PermissionError("tool not in allowlist")
            self._validate(SCHEMAS[tool]["args"], args)
            data = SCHEMAS[tool]["fn"](**args)
            if tool == "propose_action": self.proposals[data["proposal_id"]] = data
            entry["result"] = "ok"; self.audit.append(entry)
            return {"ok": True, "data": data}
        except (PermissionError, ValueError, LookupError) as e:
            entry["result"] = f"denied: {type(e).__name__}: {e}"; self.audit.append(entry)
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}