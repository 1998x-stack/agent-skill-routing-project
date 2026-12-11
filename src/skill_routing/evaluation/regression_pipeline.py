"""Budgeted staged replay; fresh controls, no historical score reuse."""
from pathlib import Path

from skill_routing.diagnosis.bundle import load_bundle, require
from skill_routing.evaluation.ablation import ARMS, factorial_metadata, factorial_report
from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.regression import gate, pair_reports
from skill_routing.evaluation.replay import run_frozen
from skill_routing.evaluation.reviewed import load_reviewed
from skill_routing.harness.snapshot import FrozenCatalog, create_snapshot, digest
from skill_routing.optimizer.patch import apply_patch
from skill_routing.optimizer.pipeline import write_json
from skill_routing.validation.semantic import review_candidate


def _setup(root,diagnosis_dir,rewrite_dir,dataset,catalog,config):
    bundle,rewrite_report,control,accepted,packs,plan=load_reviewed(root,diagnosis_dir,rewrite_dir,dataset,catalog)
    cases,dh=load_cases(dataset)
    require(dh==rewrite_report["dataset_hash"],"dataset drift")
    require(bool(accepted),"no reviewed candidates")
    snapshot=create_snapshot(catalog,config,cases,dh,3)
    # New optimizer code changes runtime hash. Use a fresh control, never
    # transfer the historical score. Other semantic environment must match.
    old=bundle["snapshot"]["environment"]
    new=snapshot["environment"]
    for key in ("clock","system_template","model_config","provider_protocol","baseline_catalog_hash",
                "skill_metadata","identity_visibility","discovery_tools","business_tools","fixture_policy","seed_hash"):
        require(old[key]==new[key],"semantic environment drift: "+key)
    return bundle,rewrite_report,control,accepted,packs,plan,cases,dh,snapshot

def _check_budget(config,concurrency,max_calls):
    require(type(max_calls) is int and max_calls>0,"positive total call budget required")
    require(type(concurrency) is int and 1<=concurrency<=32,"concurrency must be in 1..32")
    return min(config.max_calls,config.max_steps)

def _probe(factory):
    p=factory()
    try:
        require(p.kind=="live","live provider required")
    finally:
        close=getattr(p,"close",None)
        if close:
            close()

def _replay(factory,config,catalog,snapshot,cases,dh,dataset,path,overlay,concurrency,cap):
    result=run_frozen(factory,config,catalog,snapshot,cases,dh,path,repeat=3,
                      concurrency=concurrency,max_calls=len(cases)*3*cap,overlay=overlay)
    require(result==load_bundle(path,dataset,catalog)["report"],"replay artifact mismatch")
    require(result["candidate_hash"]==FrozenCatalog(snapshot,catalog,overlay).candidate_hash and result["environment_hash"]==snapshot["environment_hash"],"unexpected replay candidate or environment")
    return result

def regress(root,diagnosis_dir,rewrite_dir,dataset,catalog,config,output,*,provider_factory=None,
            concurrency=8,max_calls=20000,max_candidates=8):
    require(type(max_candidates) is int and 1<=max_candidates<=32,"max_candidates must be in 1..32")
    cap=_check_budget(config,concurrency,max_calls)
    _,source,control,accepted,_,_,cases,dh,snapshot=_setup(root,diagnosis_dir,rewrite_dir,dataset,catalog,config)
    protected={c["case_id"] for c in cases if c.get("protected")}
    plans=[]
    for a in accepted[:max_candidates]:
        target=set(a["direction"]["target_case_ids"])
        require(target and target<=set(c["case_id"] for c in cases),"invalid target cases")
        small=[c for c in cases if c["case_id"] in target|protected]
        plans.append({"arm":a["arm"],"candidate_hash":a["candidate"]["candidate_hash"],
                      "target_case_ids":sorted(target),"small_case_ids":[c["case_id"] for c in small],
                      "small_reserved_calls":2*len(small)*3*cap,"full_reserved_calls":2*len(cases)*3*cap})
    if provider_factory:
        _probe(provider_factory)
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/"plan.json",plans)
    write_json(output/"full-snapshot.json",snapshot)
    records=[]
    reserved=0
    actual=0
    full_control=None
    for a,plan in zip(accepted,plans):
        record={**plan,"status":"planned"}
        folder=output/a["arm"]
        folder.mkdir()
        if provider_factory:
            small=[c for c in cases if c["case_id"] in plan["small_case_ids"]]
            overlay=a["candidate"]["overlay"]
            if reserved+plan["small_reserved_calls"]>max_calls:
                record["status"]="budget_blocked_small"
            else:
                reserved+=plan["small_reserved_calls"]
                small_snap=create_snapshot(catalog,config,small,dh,3)
                before=_replay(provider_factory,config,catalog,small_snap,small,dh,dataset,folder/"small-control",control,concurrency,cap)
                after=_replay(provider_factory,config,catalog,small_snap,small,dh,dataset,folder/"small-candidate",overlay,concurrency,cap)
                actual+=before["model_calls"]+after["model_calls"]
                pair=pair_reports(before,after,small,plan["target_case_ids"])
                decision=gate(pair,"small")
                write_json(folder/"small-pair.json",pair)
                record["small_gate"]=decision
                record["status"]=decision["status"]
                if decision["status"]=="small_pass":
                    if reserved+plan["full_reserved_calls"]>max_calls:
                        record["status"]="budget_blocked_full"
                    else:
                        reserved+=plan["full_reserved_calls"]
                        if full_control is None:
                            full_control=_replay(provider_factory,config,catalog,snapshot,cases,dh,dataset,output/"full-control",control,concurrency,cap)
                            actual+=full_control["model_calls"]
                        before=full_control
                        record["full_control_path"]="full-control"
                        after=_replay(provider_factory,config,catalog,snapshot,cases,dh,dataset,folder/"full-candidate",overlay,concurrency,cap)
                        actual+=after["model_calls"]
                        pair=pair_reports(before,after,cases,plan["target_case_ids"])
                        decision=gate(pair,"full")
                        write_json(folder/"full-pair.json",pair)
                        record.update(full_gate=decision,status=decision["status"],full_pair_hash=digest(pair),
                                      majority_delta=pair["majority_delta"])
        write_json(folder/"record.json",record)
        records.append(record)
    eligible=[x for x in records if x["status"]=="champion_eligible"]
    eligible.sort(key=lambda x:(-x["majority_delta"],x["candidate_hash"],x["arm"]))
    incomplete=len(accepted)>max_candidates or any(x["status"].startswith("budget_blocked") or x["status"]=="blocked_incomplete" for x in records)
    report={"schema_version":1,"execution_kind":"live_source","mode":"live" if provider_factory else "plan_only",
            "source_rewrite_hash":source["rewrite_hash"],"environment_hash":snapshot["environment_hash"],
            "control_hash":source["parent_candidate_hash"],"dataset_hash":dh,"records":records,
            "unprocessed_arms":[a["arm"] for a in accepted[max_candidates:]],
            "budget":{"limit":max_calls,"reserved":reserved,"actual_replay_calls":actual,"concurrency":concurrency},
            "recommended_champion":eligible[0]["candidate_hash"] if eligible and not incomplete else None,
            "deployment_status":"not_promoted","policy":"critical all three correct; no protected majority regression; complete pairs; positive target and full net gain",
            "status":"partial" if incomplete else "complete"}
    report["regression_hash"]=digest(report)
    write_json(output/"regression.json",report)
    return report

def ablate(root,diagnosis_dir,rewrite_dir,dataset,catalog,config,output,*,joint_arm,provider_factory=None,
           concurrency=8,max_calls=10000):
    cap=_check_budget(config,concurrency,max_calls)
    bundle,source,control,accepted,packs,plan,cases,dh,snapshot=_setup(root,diagnosis_dir,rewrite_dir,dataset,catalog,config)
    joint=next((a for a in accepted if a["arm"]==joint_arm),None)
    require(joint is not None,"reviewed joint arm required")
    parent={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    metadata=factorial_metadata(parent,joint["candidate"]["effective_metadata"])
    baseline={m["name"]:m["description"] for m in snapshot["environment"]["skill_metadata"]}
    overlays={a:{s:v for s,v in metadata[a].items() if baseline[s]!=v} for a in ARMS}
    require(overlays["D00"]==control,"control mismatch")
    projected={}
    for arm,skill in (("D10","order-query"),("D01","notification")):
        d=next((d for d in plan if d["cluster_id"]==joint["direction"]["cluster_id"] and d["authorized_skills"]==[skill]),None)
        require(d is not None,"missing authorized projection direction")
        patch={**joint["patch"],"direction_id":d["direction_id"],"edits":[e for e in joint["patch"]["edits"] if e["skill"]==skill]}
        pack=packs[d["cluster_id"]]
        cand=apply_patch(patch,d,pack,parent,bundle["snapshot"],catalog)
        require(cand["effective_metadata"]==metadata[arm],"projection mismatch")
        projected[arm]=(cand,patch,d,pack)
    required=4*len(cases)*3*cap+2
    if provider_factory:
        require(max_calls>=required,"insufficient budget for all four arms and projection reviews")
        _probe(provider_factory)
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/"snapshot.json",snapshot)
    write_json(output/"factor-metadata.json",metadata)
    write_json(output/"factor-overlays.json",overlays)
    report={"schema_version":1,"mode":"live" if provider_factory else "plan_only",
            "source_rewrite_hash":source["rewrite_hash"],"joint_arm":joint_arm,"environment_hash":snapshot["environment_hash"],
            "required_reserved_calls":required,"budget_limit":max_calls,"review_calls_attempted":0,
            "actual_replay_calls":0,"deployment_status":"research_only_not_promoted","status":"planned"}
    if provider_factory:
        for arm,(cand,patch,d,pack) in projected.items():
            provider=provider_factory()
            report["review_calls_attempted"]+=1
            try:
                review,provenance=review_candidate(provider,cand,patch,d,pack)
                write_json(output/(arm+".review.json"),{"candidate":cand,"patch":patch,"direction":d,"review":review,"provenance":provenance})
                if review["verdict"]!="approve":
                    report["status"]="projection_rejected"
                    break
            except Exception as exc:  # noqa: BLE001 - fail closed before replay
                report.update(status="projection_review_failed",error_type=type(exc).__name__)
                break
            finally:
                provider.close()
        else:
            reports={}
            for arm in ARMS:
                reports[arm]=_replay(provider_factory,config,catalog,snapshot,cases,dh,dataset,output/arm,overlays[arm],concurrency,cap)
            result=factorial_report(reports,metadata,cases)
            report.update(status=result["status"],factorial=result,actual_replay_calls=sum(r["model_calls"] for r in reports.values()))
    report["ablation_hash"]=digest(report)
    write_json(output/"ablation.json",report)
    return report
