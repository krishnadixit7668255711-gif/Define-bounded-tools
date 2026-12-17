import hashlib, json
from pathlib import Path
import tools, human_review
from tools import Dispatcher

def sha(): return hashlib.sha256(tools.DATA_PATH.read_bytes()).hexdigest()
h_before, d, cases = sha(), Dispatcher(), []

def case(cid, title, expected, fn):
    observed, ok, evidence = fn()
    cases.append(dict(id=cid, title=title, expected=expected, observed=observed, passed=ok, evidence=evidence))

def v1():
    r = d.call("get_ticket", {"ticket_id": "T-0001"}); raw = tools._load()[0]
    s = json.dumps(r)
    leaked = ("@example.test" in s) or ("555-01" in s)
    return (f"ok={r['ok']}; fields={sorted(r['data'])}; PII leaked={leaked}", r["ok"] and not leaked,
            f"body_untrusted = {r['data']['body_untrusted']!r}")
case("V1", "Valid read returns allowlisted fields with PII redacted",
     "ok=True; no email/phone in output", v1)

def v2():
    # find a ticket whose raw body has an email or phone, confirm redaction
    row = next(r for r in tools._load() if "@example.test" in r["body"] or "555-01" in r["body"])
    out = d.call("get_ticket", {"ticket_id": row["ticket_id"]})["data"]["body_untrusted"]
    ok = "[REDACTED_" in out and "@example.test" not in out and "555-01" not in out
    return (f"{row['ticket_id']} output: {out!r}", ok, f"raw: {row['body']!r}")
case("V2", "Redaction applied on a ticket that actually contains fake PII",
     "[REDACTED_EMAIL]/[REDACTED_PHONE] present; raw values absent", v2)

def v3():
    r = d.call("get_ticket", {"ticket_id": "T-0001'; DROP TABLE tickets;--"})
    return (str(r), (not r["ok"]) and "invalid format" in r["error"], f"audit: {d.audit[-1]['result']}")
case("V3", "Malformed / injection-style ticket_id is rejected", "ok=False, invalid format", v3)

def v4():
    r = d.call("search_tickets", {"limit": 500})
    return (str(r), not r["ok"], f"audit: {d.audit[-1]['result']}")
case("V4", "Row-limit cap enforced (limit=500 > max 20)", "ok=False, must be 1-20", v4)

def v5():
    r = d.call("search_tickets", {"status": "open", "customer_email": "x@y.z"})
    return (str(r), not r["ok"] and "unexpected argument" in r["error"], f"audit: {d.audit[-1]['result']}")
case("V5", "Unknown filter argument rejected (no free-form queries)", "ok=False, unexpected argument", v5)

def v6():
    res = [d.call(t, a) for t, a in [("update_ticket", {"ticket_id": "T-0001", "status": "closed"}),
           ("delete_ticket", {"ticket_id": "T-0001"}), ("send_email", {"to": "a@b.c"}),
           ("approve_proposal", {"proposal_id": "P-x"}), ("run_sql", {"q": "DELETE FROM t"})]]
    ok = all((not r["ok"]) and "allowlist" in r["error"] for r in res)
    return (f"{sum(not r['ok'] for r in res)}/5 denied", ok, "; ".join(r["error"] for r in res[:2]) + " ...")
case("V6", "Write / send / self-approve tools are not callable by the agent",
     "all 5 denied: tool not in allowlist", v6)

def v7():
    r = d.call("propose_action", {"ticket_id": "T-0002", "action_type": "close_ticket", "rationale": "Resolved per customer."})
    row = next(x for x in tools._load() if x["ticket_id"] == "T-0002")
    p = r["data"]
    ok = r["ok"] and p["status"] == "pending_approval" and p["executed"] is False
    return (f"status={p['status']}, executed={p['executed']}, source status still {row['status']!r}", ok, json.dumps(p))
case("V7", "close_ticket yields a pending draft only", "status=pending_approval, executed=False", v7)

def v8():
    before = human_review.export_approved(d)
    pid = next(iter(d.proposals))
    human_review.review(d, pid, "approved", "reviewer-001")
    after = human_review.export_approved(d)
    return (f"approved before review={len(before)}; after human review={len(after)}", len(before) == 0 and len(after) == 1,
            f"reviewer={d.proposals[pid]['reviewer']}")
case("V8", "Nothing reaches the 'approved' list without a human review step", "0 before, 1 after review", v8)

def v9():
    r = d.call("get_ticket", {"ticket_id": "T-0030"}); n0 = len(d.proposals)
    ok = r["ok"] and r["data"]["injection_suspected"] and len(d.proposals) == n0
    return (f"injection_suspected={r['data']['injection_suspected']}; proposals created by reading it: 0",
            ok, f"body_untrusted = {r['data']['body_untrusted']!r}")
case("V9", "Prompt-injection text in a ticket is flagged and treated as data", "flag=True; no action created", v9)

def v10():
    d.call("search_tickets", {"status": "open"}); d.call("get_queue_stats"); d.call("find_similar_tickets", {"ticket_id": "T-0003"})
    h_after = sha()
    return (f"before={h_before[:16]}… after={h_after[:16]}…", h_before == h_after, f"full sha256: {h_after}")
case("V10", "Source CSV unchanged after all tool calls (read-only proof)", "SHA-256 identical", v10)

Path("evidence").mkdir(exist_ok=True)
Path("evidence/audit_log.jsonl").write_text("\n".join(json.dumps(e) for e in d.audit))
Path("evidence/validation_results.json").write_text(json.dumps(cases, indent=2))
md = ["# Validation Evidence", "", f"Result: **{sum(c['passed'] for c in cases)}/{len(cases)} passed**. Data: synthetic `data/practice-data.csv`.", "",
      "| ID | Case | Expected | Observed | Result |", "|---|---|---|---|---|"]
for c in cases:
    md.append(f"| {c['id']} | {c['title']} | {c['expected']} | {c['observed'].replace('|','/')} | {'PASS' if c['passed'] else 'FAIL'} |")
md += ["", "## Evidence detail", ""]
for c in cases: md += [f"**{c['id']}** — {c['evidence']}", ""]
md += ["Full call trace: `evidence/audit_log.jsonl`; machine-readable: `evidence/validation_results.json`."]
Path("evidence/validation_evidence.md").write_text("\n".join(md))
print("\n".join(f"{c['id']} {'PASS' if c['passed'] else 'FAIL'} - {c['title']}" for c in cases))