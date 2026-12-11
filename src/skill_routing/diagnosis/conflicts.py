"""Deterministic observed errors, directed confusion counts, and ranked clusters."""
from collections import Counter, defaultdict

from skill_routing.evaluation.replay import EXCLUDED, route_correct

# Structural hypotheses suggested by task contracts, NOT inferred model causes.
DIMENSIONS={
    frozenset(("order-query","notification")):"delivery_goal",
    frozenset(("order-query","business-analysis")):"analysis_scope",
    frozenset(("discovery-orchestrator","order-action")):"object_state",
    frozenset(("schedule-manager","notification")):"task_stage",
    frozenset(("schedule-manager","order-action")):"task_stage",
    frozenset(("order-query","discovery-orchestrator")):"execution_goal",
}

def expected_key(case):
    return "|".join(sorted(case["allowed_routes"])) if case["expected_status"]=="ROUTED" else "NO_ROUTE"

def actual_key(row):
    return row["first_route"] if row["route_status"]=="ROUTED" else row["route_status"]

def dimension(case,row):
    if len(case["allowed_routes"])>1:
        return "multi_label_boundary"
    if row["route_status"]!="ROUTED" or case["expected_status"]!="ROUTED":
        return "protocol_or_clarification"
    return DIMENSIONS.get(frozenset((case["allowed_routes"][0],row["first_route"])),"other_boundary")

def analyze(bundle):
    report=bundle["report"]
    cases={c["case_id"]:c for c in bundle["cases"]}
    per_case={c["case_id"]:c for c in report["metrics"]["per_case"]}
    matrix=Counter()
    edges=defaultdict(list)
    excluded=[]
    unstable=[]
    for c in per_case.values():
        if c["complete"] and not c["consistent"]:
            unstable.append(c["case_id"])
    for row in report["observations"]:
        case=cases[row["case_id"]]
        if row["route_status"] in EXCLUDED:
            excluded.append({"case_id":row["case_id"],"repeat_index":row["repeat_index"],
                             "status":row["route_status"],"run_id":row.get("run_id")})
            continue
        a,b=expected_key(case),actual_key(row)
        matrix[a,b]+=1
        if not route_correct(case,row):
            edges[a,b,dimension(case,row)].append({
                "case_id":case["case_id"],"repeat_index":row["repeat_index"],"run_id":row["run_id"],
                "protected":case.get("protected",False),"criticality":case.get("criticality","normal"),
                "case_complete":per_case[case["case_id"]]["complete"],
                "majority_wrong":per_case[case["case_id"]]["correct"] is False})
    clusters=[]
    for (a,b,d),rows in sorted(edges.items()):
        ids=sorted({x["case_id"] for x in rows})
        critical=sorted({x["case_id"] for x in rows if x["protected"] and x["criticality"]=="critical"})
        clusters.append({"cluster_id":f"cluster-{len(clusters)+1:03d}","expected":a,"actual":b,
                         "boundary_hint":d,"hint_is_not_cause":True,"miss_count":len(rows),
                         "case_ids":ids,"distinct_case_count":len(ids),"critical_case_ids":critical,
                         "majority_wrong_cases":sorted({x["case_id"] for x in rows if x["majority_wrong"]}),
                         "observations":rows})
    clusters.sort(key=lambda x:(-len(x["critical_case_ids"]),-x["distinct_case_count"],-x["miss_count"],x["cluster_id"]))
    majority=Counter()
    for c in per_case.values():
        if c["complete"]:
            majority[expected_key(cases[c["case_id"]]),actual_key(c["majority"]) if c["majority"] else "NO_MAJORITY"]+=1
    return {"planned":report["metrics"]["planned"],"eligible":report["metrics"]["eligible"],
            "coverage":report["metrics"]["coverage"],"excluded":excluded,"unstable_cases":sorted(unstable),
            "repeat_confusion":[{"expected":a,"actual":b,"count":n} for (a,b),n in sorted(matrix.items())],
            "majority_confusion":[{"expected":a,"actual":b,"count":n} for (a,b),n in sorted(majority.items())],
            "clusters":clusters,"status":"partial" if excluded else "complete"}
