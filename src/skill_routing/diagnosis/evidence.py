"""Trace-linked evidence packs. Evidence spans are exact, not model summaries."""
from collections import defaultdict

from skill_routing.diagnosis.conflicts import expected_key
from skill_routing.domain.store import canonical
from skill_routing.evaluation.replay import EXCLUDED, route_correct
from skill_routing.harness.snapshot import digest

RULES={
    "R-DELIVERY":"Conversation-only data delivery belongs to order-query; explicit sandbox-channel delivery belongs to notification.",
    "R-OBJECT":"Unknown objects requiring selection and later mutation enter discovery-orchestrator; explicit order IDs enter order-action.",
    "R-STAGE":"Creating or changing a daily schedule belongs to schedule-manager; executing an existing notification task belongs to notification.",
    "R-SCOPE":"Simple data retrieval belongs to order-query; cross-period multi-metric analysis belongs to business-analysis.",
    "R-DENIAL":"Ambiguous requests or prohibited actions may require clarification or denial without activating a skill.",
}
RULE_BY_HINT={"delivery_goal":"R-DELIVERY","object_state":"R-OBJECT","task_stage":"R-STAGE",
              "analysis_scope":"R-SCOPE","protocol_or_clarification":"R-DENIAL"}

def make_pack(bundle,cluster,catalog,*,max_misses=3,max_controls=2):
    if not 1<=max_misses<=10 or not 0<=max_controls<=10:
        raise ValueError("invalid evidence sample limits")
    entries=[]
    def add(kind,source,text):
        # Bounded evidence, exact prefix of source with explicit truncation.
        value=text if isinstance(text,str) else canonical(text)
        quote=value[:1600]
        eid="E-"+digest([kind,source,quote])[:20]
        if not any(e["id"]==eid for e in entries):
            entries.append({"id":eid,"kind":kind,"source":source,"text":quote,
                            "source_text_hash":digest(value),"truncated":len(quote)<len(value)})
        return eid
    cases={c["case_id"]:c for c in bundle["cases"]}
    report=bundle["report"]
    observations={(o["case_id"],o["repeat_index"]):o for o in report["observations"]}
    metadata={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    skills=set(cluster["expected"].split("|"))|{cluster["actual"]}
    for skill in sorted(skills&set(metadata)):
        add("description",{"skill":skill,"candidate_hash":report["candidate_hash"]},metadata[skill])
        body=catalog.activate(skill)
        add("capability",{"skill":skill,"file_hash":catalog.skills[skill].digest,"part":"body"},body)
        for tool in bundle["snapshot"]["environment"]["business_tools"][skill]:
            add("tool_schema",{"skill":skill,"name":tool["function"]["name"],"environment_hash":report["environment_hash"]},tool)
    rule=RULE_BY_HINT.get(cluster["boundary_hint"])
    if rule:
        add("responsibility_rule",{"rule_id":rule},RULES[rule])
    # Select distinct requests before repeats; critical cases first.
    ranked=sorted(cluster["observations"],key=lambda o:(not (o["protected"] and o["criticality"]=="critical"),not o["majority_wrong"],o["case_id"],o["repeat_index"]))
    by_case=defaultdict(list)
    for row in ranked:
        by_case[row["case_id"]].append(row)
    selected=[rows[0] for rows in by_case.values()]
    selected += [row for rows in by_case.values() for row in rows[1:]]
    def include(row,role):
        case=cases[row["case_id"]]
        rid=row["run_id"]
        add("case_label",{"case_id":case["case_id"],"role":role},
            {k:case.get(k) for k in ("case_id","family_id","messages","allowed_routes","expected_status","rationale","identity","protected")})
        trace=bundle["traces"][rid]
        add("observed_outcome",{"run_id":rid,"case_id":case["case_id"],"repeat_index":row["repeat_index"],"role":role},
            {"route_status":row["route_status"],"first_route":row["first_route"],"status":row["status"]})
        # Retain observable tool requests and outputs, not hidden model reasoning.
        for event in trace:
            if event["event"]=="model_response":
                calls=event.get("message",{}).get("tool_calls",[])
                if calls:
                    add("trace_call",{"run_id":rid,"seq":event["seq"],"role":role},calls)
            elif event["event"] in ("tool_result","first_route","invalid_batch","terminal"):
                value={k:v for k,v in event.items() if k not in ("run_id","schema_version","elapsed_ms","seq","answer")}
                add("trace_event",{"run_id":rid,"seq":event["seq"],"role":role},value)
    for row in selected[:max_misses]:
        include(observations[row["case_id"],row["repeat_index"]],"miss")
    controls=[]
    for row in report["observations"]:
        case=cases[row["case_id"]]
        if row["route_status"] in EXCLUDED or not route_correct(case,row):
            continue
        if expected_key(case) not in (cluster["expected"],cluster["actual"]):
            continue
        controls.append(row)
    controls.sort(key=lambda row:(row["case_id"] not in cluster["case_ids"],not cases[row["case_id"]].get("protected",False),row["case_id"],row["repeat_index"]))
    used=set()
    selected_controls=[]
    for row in controls:
        if len(selected_controls)>=max_controls:
            break
        if row["case_id"] in used:
            continue
        used.add(row["case_id"])
        selected_controls.append(row)
        include(row,"control")
    pack={"cluster_id":cluster["cluster_id"],"expected":cluster["expected"],"actual":cluster["actual"],
          "boundary_hint":cluster["boundary_hint"],"environment_hash":report["environment_hash"],
          "candidate_hash":report["candidate_hash"],"miss_samples":len(selected[:max_misses]),
          "total_misses":cluster["miss_count"],"control_samples":len(selected_controls),
          "coverage_note":"Bounded diagnostic sample; controls are observations, not causal counterfactuals.",
          "entries":entries}
    pack["pack_hash"]=digest(pack)
    return pack
