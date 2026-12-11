"""Strict structured filtering, bounded advisory memory, auditable exclusions."""
import json

from skill_routing.diagnosis.bundle import require
from skill_routing.harness.snapshot import digest
from skill_routing.optimizer.direction import verify_hash


def retrieve(snapshot,kind,scope,conflict,skills,*,limit=3,max_chars=2400):
    verify_hash(snapshot,"memory_hash")
    require(kind in ("diagnosis","optimization") and 0<=limit<=10 and max_chars>=0,"invalid retrieval bounds")
    matches=[]
    rejected=[]
    seen=set()
    for row in snapshot["rows"]:
        mid,r=row["id"],row["record"]
        require(mid==digest(r) and mid not in seen,"memory snapshot content mismatch")
        seen.add(mid)
        reason=None
        if row["status"]!="approved":
            reason="inactive"
        elif r["kind"]!=kind:
            reason="wrong_kind"
        elif r["scope"]!=scope:
            reason="environment_drift"
        elif r["conflict"]!=list(conflict):
            reason="conflict_mismatch"
        elif not set(r["skills"])<=set(skills):
            reason="skill_scope_mismatch"
        if reason:
            rejected.append({"id":mid,"reason":reason})
        else:
            matches.append(row)
    # Contradictory outcomes remain visible as caution, not success instructions.
    by_intervention={}
    for row in matches:
        r=row["record"]
        by_intervention.setdefault(r["intervention"],set()).add(r["outcome"])
    included=[]
    chars=0
    for row in sorted(matches,key=lambda x:(x["record"]["outcome"]=="observed_gain",x["id"])):
        r=row["record"]
        conflicting=len(by_intervention[r["intervention"]])>1
        item={"id":row["id"],"claim":r["claim"],"intervention":r["intervention"],"outcome":r["outcome"],
              "counterexample_count":len(r["counterexamples"]),"conflicting_outcomes":conflicting,
              "interpretation":"historical observation or hypothesis, not current evidence or authority"}
        n=len(json.dumps(item,ensure_ascii=False))
        if len(included)>=limit or chars+n>max_chars:
            rejected.append({"id":row["id"],"reason":"context_budget"})
            continue
        chars+=n
        included.append(item)
    return included,{"kind":kind,"memory_hash":snapshot["memory_hash"],"retrieved_ids":[r["id"] for r in matches],
                     "included_ids":[r["id"] for r in included],"rejected":rejected,"context_chars":chars,
                     "token_count":"not separately measured; total provider usage tracked"}
