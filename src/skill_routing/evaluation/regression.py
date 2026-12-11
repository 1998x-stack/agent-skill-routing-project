"""Paired request/repeat comparisons and conservative promotion gates."""
from collections import Counter

from skill_routing.diagnosis.bundle import require
from skill_routing.diagnosis.conflicts import actual_key, expected_key
from skill_routing.evaluation.replay import EXCLUDED, route_correct, summarize
from skill_routing.harness.snapshot import digest


def index(report,cases):
    require(report["mode"]=="first-route" and report["execution_kind"]=="live","live first-route report required")
    require(report["schema_version"]==2 and report["protocol"]["repeat"]==3,"three-repeat protocol required")
    require(digest(report["protocol"])==report["protocol_hash"],"protocol hash mismatch")
    rows=report["observations"]
    require(summarize(cases,rows,3)==report["metrics"],"metrics mismatch")
    require(all(all(o[k]==report[k] for k in ("environment_hash","candidate_hash","protocol_hash")) for o in rows),"observation provenance mismatch")
    return {(o["case_id"],o["repeat_index"]):o for o in rows}

def transition(before,after):
    if before is None or after is None:
        return "incomplete"
    return {(False,True):"repair",(True,False):"regression",(True,True):"unchanged_correct",
            (False,False):"unchanged_wrong"}[before,after]

def pair_reports(control,candidate,cases,targets):
    for k in ("environment_hash","dataset_hash","protocol_hash"):
        require(control[k]==candidate[k],"pair mismatch: "+k)
    require(control["candidate_hash"]!=candidate["candidate_hash"],"candidate equals control")
    a,b=index(control,cases),index(candidate,cases)
    require(a.keys()==b.keys(),"case/repeat mismatch")
    target_set=set(targets)
    require(target_set and target_set<=set(c["case_id"] for c in cases),"invalid targets")
    cases_by_id={c["case_id"]:c for c in cases}
    per_repeat=[]
    for key in sorted(a):
        c=cases_by_id[key[0]]
        x,y=a[key],b[key]
        bx=route_correct(c,x) if x["route_status"] not in EXCLUDED else None
        cy=route_correct(c,y) if y["route_status"] not in EXCLUDED else None
        per_repeat.append({"case_id":key[0],"repeat_index":key[1],"control_correct":bx,"candidate_correct":cy,
                           "control_route":actual_key(x),"candidate_route":actual_key(y),
                           "control_run_id":x.get("run_id"),"candidate_run_id":y.get("run_id"),
                           "transition":transition(bx,cy)})
    ca={c["case_id"]:c for c in control["metrics"]["per_case"]}
    cb={c["case_id"]:c for c in candidate["metrics"]["per_case"]}
    per_case=[]
    for c in cases:
        cid=c["case_id"]
        before,after=ca[cid],cb[cid]
        per_case.append({"case_id":cid,"family_id":c.get("family_id"),"target":cid in target_set,
                         "protected":c.get("protected",False),"critical":c.get("protected",False) and c.get("criticality")=="critical",
                         "control_correct":before["correct"],"candidate_correct":after["correct"],
                         "control_majority":before["majority"],"candidate_majority":after["majority"],
                         "candidate_unanimous":after["unanimous_correct"],"transition":transition(before["correct"],after["correct"])})
    counts=Counter(x["transition"] for x in per_case)
    target_counts=Counter(x["transition"] for x in per_case if x["target"])
    critical_fail=[x["case_id"] for x in per_case if x["critical"] and x["candidate_unanimous"] is not True]
    protected_regress=[x["case_id"] for x in per_case if x["protected"] and x["transition"]=="regression"]
    missing=[x for x in per_repeat if x["transition"]=="incomplete"]
    complete=not missing
    def confusion(rows):
        counts=Counter((expected_key(cases_by_id[key[0]]),actual_key(o)) for key,o in rows.items() if o["route_status"] not in EXCLUDED)
        return [{"expected":a,"actual":b,"count":n} for (a,b),n in sorted(counts.items())]
    return {"environment_hash":control["environment_hash"],"protocol_hash":control["protocol_hash"],
            "control_hash":control["candidate_hash"],"candidate_hash":candidate["candidate_hash"],
            "planned_pairs":len(a),"paired_coverage":(len(a)-len(missing))/len(a),"complete":complete,
            "case_transitions":dict(counts),"repeat_transitions":dict(Counter(x["transition"] for x in per_repeat)),
            "target_transitions":dict(target_counts),"critical_failures":critical_fail,"protected_regressions":protected_regress,
            "majority_delta":(counts["repair"]-counts["regression"])/len(cases) if complete else None,
            "control_metrics":{k:v for k,v in control["metrics"].items() if k!="per_case"},
            "candidate_metrics":{k:v for k,v in candidate["metrics"].items() if k!="per_case"},
            "control_confusion":confusion(a),"candidate_confusion":confusion(b),
            "resources":{k:{field:r.get(field) for field in ("model_calls","usage","wall_ms")} for k,r in (("control",control),("candidate",candidate))},
            "per_case":per_case,"per_repeat":per_repeat}

def gate(pair,stage):
    require(stage in ("small","full"),"unknown gate stage")
    if not pair["complete"]:
        return {"status":"blocked_incomplete","reasons":["missing or excluded repeat pairs"]}
    if pair["critical_failures"] or pair["protected_regressions"]:
        return {"status":"rejected_protection","reasons":["critical unanimity or protected majority regression"]}
    target=pair["target_transitions"]
    target_net=target.get("repair",0)-target.get("regression",0)
    if stage=="small":
        return {"status":"small_pass" if target_net>0 else "no_target_gain","reasons":[] if target_net>0 else ["no positive target net repair"]}
    # A safe candidate with unique repairs but no net gain can be considered
    # by the later complementary pool; it is not a champion.
    if pair["majority_delta"]>0 and target_net>0:
        return {"status":"champion_eligible","reasons":[]}
    return {"status":"safe_nonchampion" if pair["case_transitions"].get("repair",0)>0 else "no_gain",
            "reasons":["no positive full and target net gain"]}
