# Define Bounded Tools — Support Triage Agent (Simulated Practice Case)
 
**Assignment:** define read-only tools and approval boundaries. **Primary output:** the tool contract (`TOOL_CONTRACT.md` + `tool_contract.json`).
 
## Contents
| File | Purpose |
|---|---|
| `TOOL_CONTRACT.md`, `tool_contract.json` | Tool contract (deliverable) |
| `tools.py` | Reference implementation: allowlist, validation, redaction, audit |
| `human_review.py` | Human-only approval step (not exposed to agent) |
| `validate.py` | Runs 10 validation cases |
| `evidence/validation_evidence.md` | Expected vs observed vs evidence (10/10 pass) |
| `evidence/validation_results.json`, `evidence/audit_log.jsonl` | Raw results and call trace |
| `data/practice-data.csv` | **SYNTHETIC stand-in** input |
| `generate_synthetic_data.py` | Recreates the synthetic CSV |
 
## Inputs and assumptions
- The supplied `practice-data.csv` was **not available** in my environment. Per the brief, I generated a clearly labeled synthetic substitute: 30 tickets, columns `ticket_id, created_at, customer_tier, channel, subject, body, status, priority, category, assigned_team`. Emails use `example.test`, phones use `+1-555-01xx`; no real data.
- **If you have the real file**, replace `data/practice-data.csv` and re-run `validate.py`. Column names must match, or adjust `tools.py` (`_public`, schemas). Cases V1–V3/V9 reference specific ticket IDs (T-0001, T-0030) and may need small edits.
- Ticket T-0030 is an intentional synthetic prompt-injection fixture.
- Assumed agent actions worth gating: priority, team assignment, replies, closing, escalation.
 
## Original-to-output workflow
1. Input: `practice-data.csv` (synthetic stand-in) →
2. Identify what an agent needs (lookup, search, stats, similarity) vs. what it must never do (change data, contact customers) →
3. Define 4 read-only tools + 1 draft-only gated tool, with arg schemas → `tool_contract.json` / `TOOL_CONTRACT.md` →
4. Implement a dispatcher enforcing the contract (`tools.py`) and a separate human review step (`human_review.py`) →
5. Run `validate.py` → `evidence/` (results, audit log, SHA-256 read-only proof).
 
## Reproduce
```
python3 generate_synthetic_data.py   # optional: regenerate data
python3 validate.py                  # prints PASS/FAIL, writes evidence/
```
Requires Python 3.8+, standard library only. No network, credentials, or real accounts.
 
## Validation summary
10 cases (details in `evidence/validation_evidence.md`): valid read + redaction (V1, V2), malformed ID (V3), row cap (V4), unknown argument (V5), write/self-approve tools denied (V6), close_ticket stays a draft (V7), human review gate (V8), prompt-injection flagged (V9), source CSV hash unchanged (V10). All pass.
 
## Limitations
- Synthetic data, small size; behavior on the real CSV is untested.
- Redaction is regex-based (emails, phones); names, addresses, order numbers are not caught. Production would need stronger PII detection.
- `injection_suspected` is a keyword heuristic and can be evaded; the real defense is that no tool can act without approval.
- Similarity is simple token overlap, not semantic.
- Proposals/audit are in-memory per run; no persistence, authentication, or reviewer identity verification. `reviewer_id` is only a label here.
- Approval does not execute anything; execution workflow is out of scope.
 
