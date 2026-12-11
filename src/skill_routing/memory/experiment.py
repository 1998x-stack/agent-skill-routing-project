"""Equal-limit memory OFF/ON comparison using the same adaptive search."""
from dataclasses import asdict
from pathlib import Path

from skill_routing.diagnosis.bundle import require
from skill_routing.evaluation.baseline import load_cases
from skill_routing.harness.snapshot import create_snapshot, digest
from skill_routing.memory.retrieve import retrieve
from skill_routing.memory.store import scope
from skill_routing.optimizer.pipeline import write_json
from skill_routing.search.budget import Limits
from skill_routing.search.pipeline import run_strategy
from skill_routing.search.proposals import mutate
from skill_routing.search.seeds import load_seeds


def memory_lookup(frozen):
    def lookup(kind,bundle,pack,skills):
        return retrieve(frozen,kind,scope(bundle["snapshot"]),
                        [pack[k] for k in ("expected","actual","boundary_hint")],skills)
    return lookup


def compare_memory(root,diagnosis_dir,rewrite_dir,regression_dir,dataset,validation_dataset,catalog,config,output,
                   *,memory,limits=None,factory=None,concurrency=4):
    limits=limits or Limits()
    require(Path(dataset).parent.name=="development" and Path(validation_dataset).parent.name=="validation","invalid splits")
    require(type(concurrency) is int and 1<=concurrency<=32,"invalid concurrency")
    bundle,source,_,seeds,cases,dh=load_seeds(root,diagnosis_dir,rewrite_dir,regression_dir,dataset,catalog)
    validation,vh=load_cases(validation_dataset)
    def key(c):
        return digest([[m["role"]," ".join(m["content"].casefold().split())] for m in c["messages"]])
    require(dh!=vh and not {key(c) for c in cases}&{key(c) for c in validation} and not {c["case_id"] for c in cases}&{c["case_id"] for c in validation},"split overlap")
    snapshot=create_snapshot(catalog,config,cases,dh,3)
    vsnapshot=create_snapshot(catalog,config,validation,vh,3)
    require(scope(snapshot)==scope(bundle["snapshot"]),"semantic environment drift")
    frozen=memory.freeze()
    matching=[r for r in frozen["rows"] if r["status"]=="approved" and r["record"]["scope"]==scope(snapshot)]
    require(bool(matching),"no approved compatible experience")
    parent={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    require(digest(parent)==source["control_hash"],"root identity mismatch")
    if factory:
        p=factory()
        try:
            require(p.kind=="live","live provider required")
        finally:
            p.close()
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/"memory-snapshot.json",frozen)
    write_json(output/"development-snapshot.json",snapshot)
    write_json(output/"validation-snapshot.json",vsnapshot)
    # Do not warm-start with prior successful seeds: experience is the intervention.
    plan={"root_hash":digest(parent),"source_regression_hash":source["regression_hash"],"memory_hash":frozen["memory_hash"],
          "environment_hash":snapshot["environment_hash"],"validation_hash":vsnapshot["environment_hash"],
          "limits_per_arm":asdict(limits),"concurrency":concurrency,"excluded_seed_count":len(seeds),
          "scope":"same development requests as source; not held-out transfer","strategy":"complementary"}
    write_json(output/"plan.json",plan)
    results={}
    if factory:
        def enriched(provider,bundle,parent,catalog,folder):
            return mutate(provider,bundle,parent,catalog,folder,memory_lookup=memory_lookup(frozen))
        for arm in ("off","on"):
            results[arm]=run_strategy("complementary",output/arm,parent,[],cases,dh,dataset,snapshot,
                                     validation,vh,validation_dataset,vsnapshot,catalog,config,factory,limits,concurrency,
                                     mutator=mutate if arm=="off" else enriched)
    comparison=None
    if results:
        rows={}
        for arm,result in results.items():
            sel=result["selection"]
            attempts=result["attempts"]
            first=next((x["attempt"] for x in attempts if x["status"]=="champion_eligible"),None)
            audits=[read_json_safe(path) for path in sorted((output/arm).glob("attempt-*/memory-*.json"))]
            rows[arm]={"first_dev_improvement_attempt":first,"attempts":len(attempts),
                       "failed_attempts":sum(x["status"] not in ("champion_eligible","safe_nonchampion") for x in attempts),
                       "memory_contexts":len(audits),"included_memory_count":sum(len(x["included_ids"]) for x in audits),
                       "selection_status":sel["status"],"selected_validation_accuracy":sel.get("candidate_accuracy") if sel["status"]=="validation_eligible" else sel.get("root_accuracy") if sel["status"]=="retain_root" else None,
                       "resources":result["resources"]}
        a,b=rows["off"]["selected_validation_accuracy"],rows["on"]["selected_validation_accuracy"]
        comparison={"arms":rows,"validation_delta":b-a if a is not None and b is not None else None,
                    "memory_exposure_observed":rows["on"]["included_memory_count"]>0,"equal_limits_not_equal_spend":True}
    result={"schema_version":1,"mode":"live" if factory else "plan_only","plan":plan,"arms":results,"comparison":comparison,
            "status":"planned" if not factory else "complete" if all(r["selection"]["status"] in ("retain_root","validation_eligible") for r in results.values()) else "partial",
            "deployment_status":"not_promoted"}
    result["experiment_hash"]=digest(result)
    write_json(output/"memory-experiment.json",result)
    return result


def read_json_safe(path):
    import json
    return json.loads(path.read_text(encoding="utf-8"))
