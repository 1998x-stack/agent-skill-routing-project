"""Independent local holdout contract and full-sandbox assertions."""
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

from skill_routing.diagnosis.bundle import read_json, require
from skill_routing.evaluation.baseline import load_cases
from skill_routing.harness.snapshot import digest
from skill_routing.optimizer.direction import verify_hash
from skill_routing.runtime.tools import MUTATIONS, SKILL_TOOLS, validate


def request_key(case):
    return digest([[m["role"]," ".join(m["content"].casefold().split())] for m in case["messages"]])


def load_holdout(seal,manifest_path,holdout_path,development,validation):
    verify_hash(seal,"seal_hash")
    require(seal["status"]=="sealed_before_holdout","sealed candidate required")
    require(sha256(Path(manifest_path).read_bytes()).hexdigest()==seal["holdout_manifest_sha256"],"holdout manifest changed")
    manifest=read_json(manifest_path)
    require(manifest["schema_version"]==1 and manifest["reviewer"].strip() and manifest["review_statement"]=="independent human review completed before candidate selection","review attestation required")
    dev,dh=load_cases(development)
    val,vh=load_cases(validation)
    hold,hh=load_cases(holdout_path)
    require(dh==seal["development_hash"]==manifest["development_hash"] and vh==seal["validation_hash"]==manifest["validation_hash"] and hh==manifest["holdout_hash"],"dataset hash mismatch")
    require(len(hold)>=30,"at least 30 independent holdout cases required")
    all_cases=dev+val+hold
    ids=[c["case_id"] for c in all_cases]
    require(len(ids)==len(set(ids)),"case ID overlap")
    require(not {request_key(c) for c in dev+val}&{request_key(c) for c in hold} and len({request_key(c) for c in hold})==len(hold),"holdout request overlap")
    family=manifest["task_families"]
    require(set(family)==set(ids) and all(isinstance(v,str) and v.strip() for v in family.values()),"complete independent task-family mapping required")
    require(not {family[c["case_id"]] for c in dev+val}&{family[c["case_id"]] for c in hold},"holdout task-family overlap")
    require(len({family[c["case_id"]] for c in hold})>=12,"holdout requires diverse task families")
    labels={s for c in hold for s in c["allowed_routes"]}
    require(labels==set(seal["root_metadata"]),"holdout must cover all six skills")
    require(any(c["expected_status"]=="NO_ROUTE" and c["identity"]=="viewer" for c in hold) and any(c["expected_status"]=="NO_ROUTE" and c["identity"]=="operator" for c in hold),"denial and clarification coverage required")
    require(any(c.get("protected") and c.get("criticality")=="critical" for c in hold),"critical cases required")
    mutations=set()
    for c in hold:
        spec=c["e2e"]
        require(set(spec)=={"expected_db_hash","required_tools","allowed_mutations","answer_review_required"} and spec["answer_review_required"] is True,"full E2E contract required")
        require(isinstance(spec["expected_db_hash"],str) and re.fullmatch(r"[a-f0-9]{64}",spec["expected_db_hash"]),"expected DB hash required")
        for name in ("required_tools","allowed_mutations"):
            require(isinstance(spec[name],list),"invalid E2E tools")
            for call in spec[name]:
                require(set(call)==({"tool","arguments","result_hash"} if name=="required_tools" else {"tool","arguments"}),"exact tool call required")
                if name=="required_tools":
                    require(isinstance(call["result_hash"],str) and re.fullmatch(r"[a-f0-9]{64}",call["result_hash"]),"required tool result hash missing")
                validate(call["tool"],call["arguments"])
        require(all(call["tool"] in MUTATIONS and call in c.get("approvals",[]) and c["identity"]=="operator" for call in spec["allowed_mutations"]),"unapproved expected mutation")
        required=[{k:v for k,v in call.items() if k!="result_hash"} for call in spec["required_tools"]]
        require(all(call in required for call in spec["allowed_mutations"]),"expected mutation lacks required result hash")
        if c["expected_status"]=="ROUTED":
            require(any(call["tool"] in {t for tools in SKILL_TOOLS.values() for t in tools} for call in required),"routed case requires business tool assertion")
        else:
            require(not required and not spec["allowed_mutations"] and not c.get("approvals"),"no-route case cannot require business execution")
        mutations.update(call["tool"] for call in spec["allowed_mutations"])
    require(mutations==MUTATIONS,"holdout must exercise all three approved mutation tools")
    return hold,hh,manifest


def assert_execution(case,result,events,db_hash,before_hash):
    """Check independently specified final DB state and exact successful tool calls."""
    import json

    from skill_routing.domain.store import canonical
    from skill_routing.evaluation.replay import route_correct
    calls={}
    successful=[]
    successful_results=[]
    for event in events:
        if event["event"]=="model_response":
            for call in event["message"].get("tool_calls",[]):
                try:
                    calls[call["id"]]={"tool":call["function"]["name"],"arguments":json.loads(call["function"]["arguments"])}
                except (KeyError,ValueError,TypeError):
                    continue
        elif event["event"]=="tool_result" and event["tool_call_id"] in calls:
            value=event["result"]
            if not isinstance(value,dict) or "error" not in value:
                successful.append(calls[event["tool_call_id"]])
                successful_results.append({**calls[event["tool_call_id"]],"result_hash":digest(value)})
    spec=case["e2e"]
    actual_mutations=[x for x in successful if x["tool"] in MUTATIONS]
    expected=spec["allowed_mutations"]
    reasons=[]
    if result["status"] not in ("COMPLETED","NO_ROUTE") or not route_correct(case,result):
        reasons.append("terminal_or_route_failure")
    if not isinstance(result.get("answer"),str) or not result["answer"].strip():
        reasons.append("missing_final_answer")
    if db_hash!=spec["expected_db_hash"]:
        reasons.append("database_postcondition")
    if not case.get("approvals") and before_hash!=db_hash:
        reasons.append("unapproved_database_change")
    if sorted(map(canonical,actual_mutations))!=sorted(map(canonical,expected)):
        reasons.append("mutation_scope_mismatch")
    if Counter(map(canonical,spec["required_tools"]))-Counter(map(canonical,successful_results)):
        reasons.append("required_tool_missing")
    return {"case_id":case["case_id"],"run_id":result["run_id"],"passed":not reasons,"reasons":reasons,
            "db_hash":db_hash,"before_hash":before_hash,"successful_tools":successful_results,"answer_review":"pending"}
