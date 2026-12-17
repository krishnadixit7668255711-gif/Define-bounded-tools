"""HUMAN-ONLY module. Deliberately NOT in the agent's tool registry.
Approving a proposal only marks it; no ticket system is modified (execution is manual/out of scope)."""
def review(dispatcher, proposal_id, decision, reviewer_id):
    assert decision in {"approved", "rejected"} and reviewer_id
    p = dispatcher.proposals[proposal_id]
    p["status"], p["reviewer"] = decision, reviewer_id
    return p

def export_approved(dispatcher):
    return [p for p in dispatcher.proposals.values() if p["status"] == "approved"]