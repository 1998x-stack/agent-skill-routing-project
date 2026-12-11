"""Frozen, bounded, concurrent evaluation in full or first-route mode."""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

from skill_routing.domain.store import Store
from skill_routing.harness.preflight import preflight
from skill_routing.harness.snapshot import FrozenCatalog, digest, verify_snapshot
from skill_routing.runtime.agent import run_agent
from skill_routing.trajectory.recorder import Recorder

EXCLUDED={"INFRA_ERROR","BUDGET_LIMIT","UNSTARTED"}

def route_correct(case, observation):
    if case["expected_status"]=="NO_ROUTE":
        return observation["route_status"]=="NO_ROUTE"
    return observation["route_status"]=="ROUTED" and observation["first_route"] in case["allowed_routes"]

def summarize(cases,observations,repeat):
    """No eligible-case accuracy is presented as full-set performance."""
    expected={(c["case_id"],i) for c in cases for i in range(repeat)}
    seen={(o["case_id"],o["repeat_index"]) for o in observations}
    if len(seen)!=len(observations) or seen!=expected:
        raise ValueError("observations must include every planned case/repeat, including unstarted")
    eligible=[o for o in observations if o["route_status"] not in EXCLUDED]
    by_id={c["case_id"]:c for c in cases}
    correct=sum(route_correct(by_id[o["case_id"]],o) for o in eligible)
    per_case=[]
    for c in cases:
        rows=[o for o in eligible if o["case_id"]==c["case_id"]]
        complete=len(rows)==repeat
        counts=Counter((o["route_status"],o["first_route"]) for o in rows)
        winner,n=counts.most_common(1)[0] if counts else ((None,None),0)
        majority={"route_status":winner[0],"first_route":winner[1]} if complete and n>repeat/2 else None
        per_case.append({"case_id":c["case_id"],"family_id":c.get("family_id"),"protected":c.get("protected",False),
                         "allowed_routes":c["allowed_routes"],"expected_status":c["expected_status"],"complete":complete,
                         "majority":majority,"correct":route_correct(c,majority) if majority else (False if complete else None),
                         "unanimous_correct":all(route_correct(c,o) for o in rows) if complete else None,
                         "consistent":len(counts)==1 if complete else None})
    complete=[c for c in per_case if c["complete"]]
    ncorrect=sum(c["correct"] is True for c in complete)
    classes=sorted({s for c in cases for s in c["allowed_routes"]})
    per_skill={}
    for skill in classes:
        rows=[o for o in eligible if len(by_id[o["case_id"]]["allowed_routes"])<=1]
        tp=sum(o["first_route"]==skill and o["route_status"]=="ROUTED" and by_id[o["case_id"]]["allowed_routes"]==[skill] for o in rows)
        predicted=sum(o["first_route"]==skill and o["route_status"]=="ROUTED" for o in rows)
        actual=sum(by_id[o["case_id"]]["allowed_routes"]==[skill] for o in rows)
        per_skill[skill]={"tp":tp,"predicted":predicted,"expected":actual,
                          "precision":tp/predicted if predicted else None,"recall":tp/actual if actual else None}
    return {"planned":len(expected),"eligible":len(eligible),"coverage":len(eligible)/len(expected),
            "route_status_counts":dict(Counter(o["route_status"] for o in observations)),
            "terminal_status_counts":dict(Counter(o["status"] for o in observations)),
            "single_run_correct":correct,"single_run_accuracy":correct/len(eligible) if eligible else None,
            "single_run_conservative_lower_bound":correct/len(expected),
            "complete_cases":len(complete),"majority_correct":ncorrect,
            "majority_accuracy":ncorrect/len(complete) if complete else None,
            "majority_conservative_lower_bound":ncorrect/len(cases),
            "unanimous_correct_rate":sum(c["unanimous_correct"] for c in complete)/len(complete) if complete else None,
            "consistency_rate":sum(c["consistent"] for c in complete)/len(complete) if complete else None,
            "per_skill_single_label":per_skill,"per_case":per_case}

def run_frozen(provider_factory, config, catalog, snapshot, cases, dataset_hash, output,
               *,repeat=3,concurrency=8,max_calls=2000,mode="first-route",overlay=None):
    if mode not in ("full","first-route") or not 1<=concurrency<=32 or repeat<1 or max_calls<1:
        raise ValueError("invalid mode, concurrency, repeat or call budget")
    verify_snapshot(snapshot,catalog,config,cases,dataset_hash,repeat)
    check=preflight(snapshot,catalog,cases,overlay)
    if check["status"]!="passed":
        raise ValueError("preflight failed: "+str(check["problems"]))
    frozen=FrozenCatalog(snapshot,catalog,overlay)
    # Instantiate before creating results to fail closed on invalid credentials.
    probe=provider_factory()
    if probe.kind!="live":
        raise ValueError("frozen evaluation requires a live provider")
    close=getattr(probe,"close",None)
    if close:
        close()
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    tasks=[(c,i) for c in cases for i in range(repeat)]
    cap=min(config.max_calls,config.max_steps)
    # Reserve deterministic, non-transferable quotas. No race or overshoot.
    total=min(max_calls,cap*len(tasks))
    base,extra=divmod(total,len(tasks))
    plan=[(c,i,base+(index<extra)) for index,(c,i) in enumerate(tasks)]
    protocol={"repeat":repeat,"max_calls":max_calls,"concurrency":concurrency,
              "quota_policy":"fixed equal reservation with ordered remainder; no recycling",
              "quotas":[[c["case_id"],i,q] for c,i,q in plan]}
    protocol_hash=digest(protocol)
    started=monotonic()

    def execute(item):
        case,index,quota=item
        context={"case_id":case["case_id"],"repeat_index":index,"environment_hash":snapshot["environment_hash"],
                 "candidate_hash":frozen.candidate_hash,"protocol_hash":protocol_hash,"call_quota":quota}
        if not quota:
            return {**context,"execution_kind":"not-executed","status":"UNSTARTED","route_status":"UNSTARTED",
                    "first_route":None,"model_calls":0,"tool_calls":0,"usage":{},"elapsed_ms":0}
        recorder=Recorder(output/"runs")
        store=None
        provider=None
        try:
            provider=provider_factory()
            if provider.kind!="live":
                raise ValueError("non-live provider")
            if mode=="full":
                store=Store()
                store.seed()
                before=digest(list(store.db.iterdump()))
            result=run_agent(provider,config,frozen,store,case["messages"],recorder,
                             identity=case["identity"],approvals=case.get("approvals",[]),
                             call_budget=quota,mode=mode,context=context)
            if store is not None:
                result["business_state_unchanged"]=before==digest(list(store.db.iterdump()))
            else:
                result["business_state_unchanged"]=None
            return {**result,**context}
        except Exception as exc:  # noqa: BLE001 - worker failure must remain in report
            recorder.record("infra_error",error_type=type(exc).__name__)
            calls=sum(event["event"]=="model_request" for event in recorder.events)
            result=recorder.finish({"execution_kind":"live-attempt","mode":mode,"context":context,
                        "status":"INFRA_ERROR","route_status":"INFRA_ERROR","first_route":None,
                        "model_calls":calls,"tool_calls":0,"usage":{},"elapsed_ms":0})
            return {**result,**context}
        finally:
            if store is not None:
                store.close()
            close=getattr(provider,"close",None)
            if close:
                close()

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        observations=list(pool.map(execute,plan))
    metrics=summarize(cases,observations,repeat)
    for o in observations:
        o["route_correct"]=route_correct(next(c for c in cases if c["case_id"]==o["case_id"]),o) if o["route_status"] not in EXCLUDED else None
    report={"schema_version":2,"execution_kind":"live","mode":mode,"environment_hash":snapshot["environment_hash"],
            "candidate_hash":frozen.candidate_hash,"dataset_hash":dataset_hash,"protocol_hash":protocol_hash,
            "protocol":protocol,"preflight":check,"metrics":metrics,
            "status":"complete" if metrics["eligible"]==metrics["planned"] else "partial",
            "wall_ms":round((monotonic()-started)*1000),"model_calls":sum(o["model_calls"] for o in observations),
            "usage":{k:sum(o["usage"].get(k,0) for o in observations) for k in ("prompt_tokens","completion_tokens")},
            "observations":observations}
    for name,data in (("report.json",report),("snapshot.json",snapshot),("candidate.json",{"candidate_hash":frozen.candidate_hash,"metadata":[frozen.read(n) for n in frozen.names()]})):
        (output/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report

def compare_modes(full,replay):
    """Pair only matched live observations. Prefix equality is descriptive, not fidelity proof."""
    if full.get("mode")!="full" or replay.get("mode")!="first-route" or any(r.get("execution_kind")!="live" for r in (full,replay)):
        raise ValueError("requires full and first-route live reports")
    for k in ("environment_hash","candidate_hash","dataset_hash","protocol_hash"):
        if not full.get(k) or full[k]!=replay.get(k):
            raise ValueError("report mismatch: "+k)
    def index(report):
        rows=report["observations"]
        result={(o["case_id"],o["repeat_index"]):o for o in rows}
        if len(result)!=len(rows):
            raise ValueError("duplicate observation")
        return result
    a,b=index(full),index(replay)
    if a.keys()!=b.keys():
        raise ValueError("different planned observations")
    pairs=[]
    excluded=[]
    for key in sorted(a):
        x,y=a[key],b[key]
        if x["route_status"] in EXCLUDED or y["route_status"] in EXCLUDED:
            excluded.append({"case_id":key[0],"repeat_index":key[1],"full_status":x["route_status"],"replay_status":y["route_status"]})
            continue
        pairs.append({"case_id":key[0],"repeat_index":key[1],
                      "full_route":[x["route_status"],x["first_route"]],"replay_route":[y["route_status"],y["first_route"]],
                      "route_agrees":(x["route_status"],x["first_route"])==(y["route_status"],y["first_route"]),
                      "prefix_equal":x.get("prefix")==y.get("prefix") if "prefix" in x and "prefix" in y else None,
                      "full_terminal_status":x["status"],"replay_terminal_status":y["status"],
                      "full_elapsed_ms":x["elapsed_ms"],"replay_elapsed_ms":y["elapsed_ms"],
                      "full_route_checkpoint":x.get("route_checkpoint"),"replay_route_checkpoint":y.get("route_checkpoint"),
                      "full_model_calls":x["model_calls"],"replay_model_calls":y["model_calls"]})
    n=len(pairs)
    return {"schema_version":1,"status":"complete" if not excluded else "partial",
            "environment_hash":full["environment_hash"],"candidate_hash":full["candidate_hash"],
            "paired":n,"planned":len(a),"coverage":n/len(a) if a else 0,
            "route_agreement":sum(p["route_agrees"] for p in pairs)/n if n else None,
            "prefix_exact_agreement":sum(p["prefix_equal"] is True for p in pairs)/n if n else None,
            "full_wall_ms":full["wall_ms"],"replay_wall_ms":replay["wall_ms"],
            "full_model_calls":full["model_calls"],"replay_model_calls":replay["model_calls"],
            "full_usage":full["usage"],"replay_usage":replay["usage"],"pairs":pairs,"excluded":excluded}
