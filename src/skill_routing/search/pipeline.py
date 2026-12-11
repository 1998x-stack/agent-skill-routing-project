"""Independent equal-limit strategy runs, development search, then validation selection."""
from dataclasses import asdict
from pathlib import Path

from skill_routing.diagnosis.bundle import load_bundle, require
from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.regression_pipeline import _replay
from skill_routing.harness.snapshot import create_snapshot, digest
from skill_routing.optimizer.pipeline import write_json
from skill_routing.search.budget import Limits, Meter, Metered
from skill_routing.search.pool import Pool, assess
from skill_routing.search.proposals import merge, mutate
from skill_routing.search.seeds import load_seeds

STRATEGIES=("greedy","complementary")


def run_strategy(strategy,folder,root_metadata,seeds,cases,dh,dataset,snapshot,validation,vh,validation_dataset,
                 validation_snapshot,catalog,config,factory,limits,concurrency,*,mutator=None):
    require(strategy in STRATEGIES,"unknown strategy")
    folder.mkdir()
    meter=Meter(limits)
    def provider_factory():
        return Metered(factory(),meter)
    cap=min(config.max_steps,config.max_calls)
    dev_quota=len(cases)*3*cap
    val_quota=len(validation)*3*cap
    baseline={m["name"]:m["description"] for m in snapshot["environment"]["skill_metadata"]}
    pool=Pool(cases,snapshot["environment_hash"])
    reports={}
    paths={}
    attempts=[]
    status="complete"
    def replay(metadata,path,*,is_validation=False):
        overlay={s:v for s,v in metadata.items() if baseline[s]!=v}
        return _replay(provider_factory,config,catalog,validation_snapshot if is_validation else snapshot,
                       validation if is_validation else cases,vh if is_validation else dh,
                       validation_dataset if is_validation else dataset,path,overlay,concurrency,cap)
    def finish_attempt(folder,record):
        write_json(folder/"attempt.json",record)
        attempts.append(record)
    if not meter.can_start(dev_quota+2*val_quota):
        status="budget_blocked_baseline"
    else:
        root_report=replay(root_metadata,folder/"root")
        root_safe=root_report["metrics"]["eligible"]==root_report["metrics"]["planned"] and all(
            not (c.get("protected") and c.get("criticality")=="critical") or row["unanimous_correct"] is True
            for c,row in zip(cases,root_report["metrics"]["per_case"]))
        root=pool.add(root_metadata,(),root_report,safe=root_safe,status="root",evidence_ref="root",cost_calls=meter.calls)
        reports[root.candidate_hash]=root_report
        paths[root.candidate_hash]=folder/"root"
        if root_report["metrics"]["eligible"]!=root_report["metrics"]["planned"]:
            status="blocked_baseline_incomplete"
        else:
            attempted_mutations=set()
            attempted_merges=set()
            proposed={root.candidate_hash}
            seed_index=0
            for i in range(limits.candidates):
                # Reserve worst-case replay plus all generation calls and validation;
                # no partial candidate is launched due to call quota alone.
                is_seed=seed_index<len(seeds)
                if not meter.can_start(dev_quota+(0 if is_seed else 3)+2*val_quota):
                    status="budget_stopped"
                    break
                proposal=pool.choose_merge(attempted_merges) if strategy=="complementary" and not is_seed else None
                parent=pool.choose_mutation(strategy,attempted_mutations) if not proposal and not is_seed else None
                if not is_seed and proposal is None and parent is None:
                    break
                path=folder/f"attempt-{i+1:03d}"
                path.mkdir()
                start_calls=meter.calls
                record={"attempt":i+1,"status":"pending"}
                metadata=None
                if is_seed:
                    seed=seeds[seed_index]
                    seed_index+=1
                    parents=(root.candidate_hash,)
                    record.update(operation="verified_seed",parents=list(parents),source_arm=seed["arm"])
                    metadata=seed["candidate"]["effective_metadata"]
                else:
                    if proposal:
                        _,parents,combined=proposal
                        attempted_merges.add(parents)
                        record.update(operation="merge",parents=list(parents))
                    else:
                        parents=(parent.candidate_hash,)
                        attempted_mutations.add(parent.candidate_hash)
                        record.update(operation="mutation",parents=list(parents))
                    provider=None
                    try:
                        provider=provider_factory()
                        if proposal:
                            metadata,record["status"]=merge(provider,root,[pool.nodes[h] for h in parents],combined,snapshot,catalog,path)
                        else:
                            bundle=load_bundle(paths[parent.candidate_hash],dataset,catalog)
                            metadata,record["status"]=(mutator or mutate)(provider,bundle,parent,catalog,path)
                    except Exception as exc:  # noqa: BLE001 - keep failed attempts
                        record.update(status="proposal_failed",error_type=type(exc).__name__)
                    finally:
                        if provider is not None:
                            provider.close()
                if metadata is not None:
                    h=digest(metadata)
                    record["candidate_hash"]=h
                    if h in proposed:
                        record["status"]="duplicate"
                    elif not meter.can_start(dev_quota+2*val_quota):
                        record["status"]="budget_blocked_replay"
                        status="budget_stopped"
                    else:
                        proposed.add(h)
                        candidate_report=replay(metadata,path/"replay")
                        safe,decision,pair=assess(root_report,candidate_report,cases,[reports[h] for h in parents])
                        write_json(path/"pair.json",pair)
                        node=pool.add(metadata,parents,candidate_report,safe=safe,status=decision,
                                      evidence_ref=f"{path.name}/replay",cost_calls=meter.calls-start_calls)
                        reports[h]=candidate_report
                        paths[h]=path/"replay"
                        record.update(status=decision,node=node.record(),pair_hash=digest(pair))
                        if decision=="blocked_incomplete":
                            status="blocked_candidate_incomplete"
                record["calls_attempted"]=meter.calls-start_calls
                finish_attempt(path,record)
                if status!="complete":
                    break
    selection={"status":"not_run","candidate_hash":None,"deployment_status":"not_promoted"}
    # Freeze dev selection before any validation call. Validation never enters mutation context.
    if pool.root is not None:
        champion=pool.champion()
        frontier=pool.frontier()
        sealed={"root_hash":pool.root,"dev_champion":champion.candidate_hash,
                "frontier":[n.candidate_hash for n in frontier],"theoretical_union_cases":sorted(pool.union()),
                "nodes":[n.record() for n in pool.nodes.values()]}
        sealed["seal_hash"]=digest(sealed)
        write_json(folder/"dag.json",sealed)
        if status in ("complete","budget_stopped") and meter.can_start(val_quota*(1 if champion.candidate_hash==pool.root else 2)):
            root_val=replay(pool.nodes[pool.root].text(),folder/"validation-root",is_validation=True)
            selection["root_accuracy"]=root_val["metrics"]["majority_accuracy"]
            if root_val["metrics"]["eligible"]!=root_val["metrics"]["planned"]:
                selection["status"]="blocked_validation_incomplete"
            elif champion.candidate_hash==pool.root:
                selection.update(status="retain_root",candidate_hash=pool.root)
            else:
                cand_val=replay(champion.text(),folder/"validation-candidate",is_validation=True)
                safe,decision,pair=assess(root_val,cand_val,validation)
                write_json(folder/"validation-pair.json",pair)
                selection.update(status="validation_eligible" if safe and decision=="champion_eligible" else "retain_root",
                                 candidate_hash=champion.candidate_hash if safe and decision=="champion_eligible" else pool.root,
                                 candidate_accuracy=cand_val["metrics"]["majority_accuracy"],pair_hash=digest(pair))
                if decision=="blocked_incomplete":
                    selection.update(status="blocked_validation_incomplete",candidate_hash=None)
        else:
            selection["status"]="blocked_validation_budget_or_incomplete"
    else:
        sealed=None
    result={"strategy":strategy,"status":status,"attempts":attempts,"dag":sealed,"selection":selection,
            "resources":meter.record(),"limits":asdict(limits)}
    write_json(folder/"strategy.json",result)
    return result


def search(root,diagnosis_dir,rewrite_dir,regression_dir,dataset,validation_dataset,catalog,config,output,
           *,factory=None,limits=None,concurrency=4):
    limits=limits or Limits()
    require(type(concurrency) is int and 1<=concurrency<=32,"invalid concurrency")
    require(Path(dataset).parent.name=="development" and Path(validation_dataset).parent.name=="validation","development and validation splits required")
    bundle,source,control,seeds,cases,dh=load_seeds(root,diagnosis_dir,rewrite_dir,regression_dir,dataset,catalog)
    validation,vh=load_cases(validation_dataset)
    require(dh!=vh and not {c["case_id"] for c in cases}&{c["case_id"] for c in validation},"split overlap")
    def request_key(case):
        return digest([[m["role"]," ".join(m["content"].casefold().split())] for m in case["messages"]])
    require(not {request_key(c) for c in cases}&{request_key(c) for c in validation},"normalized request overlap")
    shared_families=sorted({c["family_id"] for c in cases}&{c["family_id"] for c in validation})
    snapshot=create_snapshot(catalog,config,cases,dh,3)
    validation_snapshot=create_snapshot(catalog,config,validation,vh,3)
    old=bundle["snapshot"]["environment"]
    new=snapshot["environment"]
    for k in ("clock","system_template","model_config","provider_protocol","baseline_catalog_hash","skill_metadata",
              "identity_visibility","discovery_tools","business_tools","fixture_policy","seed_hash"):
        require(old[k]==new[k],"semantic environment drift: "+k)
    root_metadata={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    require(digest(root_metadata)==source["control_hash"],"root identity mismatch")
    baseline={m["name"]:m["description"] for m in new["skill_metadata"]}
    require({s:v for s,v in root_metadata.items() if baseline[s]!=v}==control,"root overlay mismatch")
    if factory:
        probe=factory()
        try:
            require(probe.kind=="live","live provider required")
        finally:
            probe.close()
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/"development-snapshot.json",snapshot)
    write_json(output/"validation-snapshot.json",validation_snapshot)
    cap=min(config.max_steps,config.max_calls)
    plan={"strategies":list(STRATEGIES),"limits_per_strategy":asdict(limits),"concurrency":concurrency,
          "root_hash":digest(root_metadata),"seed_hashes":[s["candidate"]["candidate_hash"] for s in seeds],
          "development_cases":len(cases),"validation_cases":len(validation),"source_regression_hash":source["regression_hash"],
          "shared_coarse_family_ids":shared_families,"split_limitation":"No exact normalized request overlap; not independently grouped task-family holdout.",
          "development_replay_reservation":len(cases)*3*cap,"validation_replay_reservation":len(validation)*3*cap,
          "policy":"same seed order and limits; fresh independent root; validation only after sealing development champion"}
    write_json(output/"plan.json",plan)
    results=[]
    if factory:
        for strategy in STRATEGIES:
            results.append(run_strategy(strategy,output/strategy,root_metadata,seeds,cases,dh,dataset,snapshot,
                                        validation,vh,validation_dataset,validation_snapshot,catalog,config,factory,limits,concurrency))
    comparison=None
    if len(results)==2:
        rows=[]
        for run in results:
            sel=run["selection"]
            score=sel.get("candidate_accuracy") if sel["status"]=="validation_eligible" else sel.get("root_accuracy") if sel["status"]=="retain_root" else None
            rows.append({"strategy":run["strategy"],"selection_status":sel["status"],"selected_validation_accuracy":score,
                         "resources":run["resources"],"attempts":len(run["attempts"])})
        comparison={"rows":rows,"equal_limits_not_equal_spend":True,
                    "validation_delta":rows[1]["selected_validation_accuracy"]-rows[0]["selected_validation_accuracy"] if all(x["selected_validation_accuracy"] is not None for x in rows) else None,
                    "interpretation":"descriptive, independent stochastic runs; no statistical superiority claim"}
    result={"schema_version":1,"mode":"live" if factory else "plan_only","plan":plan,"comparison":comparison,
            "strategies":results,"deployment_status":"not_promoted",
            "status":"planned" if not factory else "complete" if all(r["selection"]["status"] in ("retain_root","validation_eligible") for r in results) else "partial"}
    result["search_hash"]=digest(result)
    write_json(output/"search.json",result)
    return result
