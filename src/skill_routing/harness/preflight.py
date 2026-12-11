"""Offline preflight checks discovery behavior and case contracts."""
from skill_routing.harness.snapshot import FrozenCatalog
from skill_routing.runtime.tools import Dispatcher


def preflight(snapshot,catalog,cases,overlay=None):
    frozen=FrozenCatalog(snapshot,catalog,overlay)
    problems=[]
    for identity in ("viewer","operator"):
        d=Dispatcher(frozen,None,identity)
        names=d.invoke("list_skills",{})["names"]
        if names!=snapshot["environment"]["identity_visibility"][identity]:
            problems.append("visibility drift: "+identity)
        for name in names:
            if d.invoke("read_description",{"name":name})!=frozen.read(name):
                problems.append("metadata mismatch: "+name)
            hits=d.invoke("search_skills",{"query":name})["matches"]
            if name not in [x["name"] for x in hits]:
                problems.append("search self-match failed: "+name)
            d.validate_activation({"name":name})
        if d.invoke("search_skills",{"query":"__no_matching_skill_7f9__"})["matches"]:
            problems.append("expected empty result")
    for case in cases:
        identity=case.get("identity")
        if identity not in ("viewer","operator"):
            problems.append("unknown identity: "+case["case_id"])
            continue
        permitted=Dispatcher(frozen,None,identity).permitted()
        if not set(case["allowed_routes"])<=set(permitted):
            problems.append("invisible expected route: "+case["case_id"])
        if case["expected_status"] not in ("ROUTED","NO_ROUTE") or bool(case["allowed_routes"])!=(case["expected_status"]=="ROUTED"):
            problems.append("invalid route label: "+case["case_id"])
        if not case["messages"] or any(m.get("role") not in ("user","assistant") or not isinstance(m.get("content"),str) for m in case["messages"]):
            problems.append("invalid history: "+case["case_id"])
    return {"status":"failed" if problems else "passed","problems":problems,
            "environment_hash":snapshot["environment_hash"],"candidate_hash":frozen.candidate_hash,
            "cases":len(cases),"skills":len(frozen.names()),"execution_kind":"offline-preflight"}
