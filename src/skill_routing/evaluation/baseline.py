"""Phase 01 full-mode live baseline. Expected labels never reach the model."""
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from skill_routing.domain.store import Store, canonical
from skill_routing.runtime.agent import run_agent
from skill_routing.trajectory.recorder import Recorder


def load_cases(path):
    raw=Path(path).read_bytes()
    cases=[json.loads(line) for line in raw.decode().splitlines() if line.strip()]
    ids=[c["case_id"] for c in cases]
    if not cases or len(set(ids))!=len(ids):
        raise ValueError("empty dataset or duplicate case ID")
    return cases,sha256(raw).hexdigest()

def baseline(provider,config,catalog,cases,dataset_hash,output,repeat=1,max_calls=100):
    if provider.kind!="live":
        raise ValueError("baseline requires real provider; scripted fixtures are not measurements")
    if repeat<1 or max_calls<1:
        raise ValueError("positive repeat and budget required")
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    observations=[]
    calls=0
    for case in cases:
        for index in range(repeat):
            if calls>=max_calls:
                break
            store=Store()
            try:
                store.seed()
                before={table:store.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("orders","order_events","outbox","schedules","schedule_runs")}
                recorder=Recorder(output/"runs")
                result=run_agent(provider,config,catalog,store,case["messages"],recorder,
                                 identity=case["identity"],approvals=case.get("approvals",[]),call_budget=max_calls-calls)
                calls+=result["model_calls"]
                result["case_id"]=case["case_id"]
                result["repeat_index"]=index
                result["expected_routes"]=case["allowed_routes"]
                result["expected_status"]=case["expected_status"]
                result["route_correct"]=(result["route_status"]=="ROUTED" and result["first_route"] in case["allowed_routes"]) if case["expected_status"]=="ROUTED" else result["route_status"]=="NO_ROUTE"
                result["business_state"]={table:store.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("orders","order_events","outbox","schedules","schedule_runs")}
                result["initial_business_state"]=before
                result["no_mutations_without_approval"]=(result["business_state"]==before) if not case.get("approvals") else None
                observations.append(result)
            finally:
                store.close()
    planned=len(cases)*repeat
    eligible=[x for x in observations if x["route_status"] not in ("INFRA_ERROR","BUDGET_LIMIT")]
    majority=[]
    for case in cases:
        rows=[x for x in eligible if x["case_id"]==case["case_id"]]
        if len(rows)!=repeat:
            continue
        counts=Counter((x["route_status"],x["first_route"]) for x in rows)
        winner,n=counts.most_common(1)[0]
        majority.append(n>repeat/2 and (winner[0]=="ROUTED" and winner[1] in case["allowed_routes"] if case["expected_status"]=="ROUTED" else winner[0]=="NO_ROUTE"))
    report={"schema_version":1,"execution_kind":"live","mode":"full","dataset_hash":dataset_hash,
            "catalog_hash":catalog.fingerprint(),"selection_hash":sha256(canonical(cases).encode()).hexdigest(),
            "selected_case_ids":[c["case_id"] for c in cases],"model":config.model,"repeat":repeat,"planned":planned,
            "observed":len(observations),"eligible":len(eligible),"infra_or_budget":len(observations)-len(eligible),
            "model_calls":calls,"single_run_correct":sum(x["route_correct"] for x in eligible),
            "single_run_accuracy":sum(x["route_correct"] for x in eligible)/len(eligible) if eligible else None,
            "complete_cases":len(majority),"majority_correct":sum(majority),
            "majority_accuracy":sum(majority)/len(majority) if majority else None,
            "coverage":len(eligible)/planned if planned else None,
            "unapproved_mutation_count_violations":sum(x["no_mutations_without_approval"] is False for x in observations),
            "status":"complete" if len(eligible)==planned else "partial",
            "observations":observations}
    (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report
