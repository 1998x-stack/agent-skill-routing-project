"""Single local research entry point. Stops before human decisions or holdout access."""
from pathlib import Path

from skill_routing.diagnosis.bundle import read_json, require
from skill_routing.diagnosis.pipeline import diagnose
from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.regression_pipeline import ablate, regress
from skill_routing.evaluation.replay import compare_modes, run_frozen
from skill_routing.harness.preflight import preflight
from skill_routing.harness.snapshot import create_snapshot, digest
from skill_routing.memory.ingest import import_experience
from skill_routing.memory.store import ExperienceStore
from skill_routing.optimizer.pipeline import rewrite, write_json
from skill_routing.registry.catalog import Catalog
from skill_routing.runtime.provider import Config, DeepSeek
from skill_routing.search.budget import Limits, Meter, Metered
from skill_routing.search.pipeline import search


def plan_config(spec,config):
    require(spec["schema_version"]==1 and spec["repeat"]==3,"three-repeat experiment protocol required")
    require(Path(spec["development"]).parent.name=="development" and Path(spec["validation"]).parent.name=="validation","invalid dataset split")
    for key in ("concurrency","max_clusters","max_rewrites","search_candidates"):
        require(type(spec[key]) is int and 1<=spec[key]<=32,"invalid "+key)
    for key in ("regression_calls","ablation_calls","search_calls_per_strategy","total_calls","total_tokens"):
        require(type(spec[key]) is int and spec[key]>0,"invalid "+key)
    require(type(spec["run_ablation"]) is bool,"run_ablation must be boolean")
    limits=Limits(spec["total_calls"],spec["search_candidates"],spec["total_tokens"],spec["total_seconds"],
                  spec["total_cost_usd"],spec["input_per_million"] if spec["input_per_million"] is not None else 0.2,
                  spec["output_per_million"] if spec["output_per_million"] is not None else 0.8)
    catalog=Catalog(spec["skills"])
    cases,dh=load_cases(spec["development"])
    val,vh=load_cases(spec["validation"])
    def key(case):
        return digest([[m["role"]," ".join(m["content"].casefold().split())] for m in case["messages"]])
    require(dh!=vh and not {c["case_id"] for c in cases}&{c["case_id"] for c in val} and not {key(c) for c in cases}&{key(c) for c in val},"dataset overlap")
    snap=create_snapshot(catalog,config,cases,dh,3)
    vsnap=create_snapshot(catalog,config,val,vh,3)
    require(preflight(snap,catalog,cases)["status"]==preflight(vsnap,catalog,val)["status"]=="passed","offline preflight failed")
    quota=len(cases)*3*min(config.max_steps,config.max_calls)
    plan={"schema_version":1,"config_hash":digest(spec),"environment_hash":snap["environment_hash"],
          "validation_environment_hash":vsnap["environment_hash"],"cases":len(cases),"validation_cases":len(val),
          "reservations":{"matched_baseline":2*quota,"diagnosis":spec["max_clusters"],"rewrite":2*spec["max_rewrites"],
                          "regression":spec["regression_calls"],"ablation":spec["ablation_calls"] if spec["run_ablation"] else 0,
                          "search":2*spec["search_calls_per_strategy"]},
          "global_call_cap":limits.calls,"holdout_access":False,"status":"planned"}
    plan["worst_case_reserved_calls"]=sum(plan["reservations"].values())
    plan["plan_hash"]=digest(plan)
    return plan,catalog,cases,dh,snap,limits


def run_experiment(spec_path,output,*,live=False,provider_factory=None):
    spec=read_json(spec_path)
    config=Config.from_env()
    plan,catalog,cases,dh,snapshot,limits=plan_config(spec,config)
    if live:
        require(spec["input_per_million"] is not None and spec["output_per_million"] is not None,"explicit live price estimates required")
        require(limits.calls>=plan["reservations"]["matched_baseline"],"insufficient matched baseline reservation")
        factory=provider_factory or (lambda:DeepSeek(config))
        probe=factory()
        try:
            require(probe.kind=="live","live provider required")
        finally:
            probe.close()
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/"plan.json",plan)
    write_json(output/"config.json",spec)
    write_json(output/"snapshot.json",snapshot)
    if not live:
        return plan
    meter=Meter(limits)
    def metered():
        return Metered(factory(),meter)
    stages=[]
    status="pending_human_review"
    def reserve(name):
        if not meter.can_start(plan["reservations"][name]):
            raise RuntimeError("budget_blocked_"+name)
    def record(name,result):
        stages.append({"stage":name,"status":result.get("status"),"result_hash":digest(result),"resources":meter.record()})
        write_json(output/(f"stage-{len(stages):02d}.json"),stages[-1])
    dataset=spec["development"]
    common=(output/"replay",output/"diagnosis",output/"rewrite")
    try:
        reserve("matched_baseline")
        quota=plan["reservations"]["matched_baseline"]//2
        first=run_frozen(metered,config,catalog,snapshot,cases,dh,common[0],repeat=3,concurrency=spec["concurrency"],max_calls=quota)
        record("first_route",first)
        full=run_frozen(metered,config,catalog,snapshot,cases,dh,output/"full-baseline",repeat=3,concurrency=spec["concurrency"],max_calls=quota,mode="full")
        record("full_baseline",full)
        comparison=compare_modes(full,first)
        write_json(output/"mode-comparison.json",comparison)
        require(first["status"]==comparison["status"]=="complete","incomplete matched baseline")
        reserve("diagnosis")
        provider=metered()
        try:
            diagnosis=diagnose(common[0],dataset,catalog,common[1],provider=provider,max_clusters=spec["max_clusters"])
        finally:
            provider.close()
        record("diagnosis",diagnosis)
        if not any(r["status"]=="hypotheses_only" for r in diagnosis["records"]):
            raise RuntimeError("no_valid_hypotheses")
        reserve("rewrite")
        provider=metered()
        try:
            rewritten=rewrite(common[0],common[1],dataset,catalog,common[2],provider=provider,max_candidates=spec["max_rewrites"])
        finally:
            provider.close()
        record("rewrite",rewritten)
        if not rewritten["unique_review_approved"]:
            raise RuntimeError("no_reviewed_candidates")
        reserve("regression")
        regression=regress(*common,dataset,catalog,config,output/"regression",provider_factory=metered,
                           concurrency=spec["concurrency"],max_calls=spec["regression_calls"],max_candidates=spec["max_rewrites"])
        record("regression",regression)
        if regression["status"]!="complete":
            raise RuntimeError("incomplete_regression")
        if spec["run_ablation"]:
            joint=next((r["arm"] for r in rewritten["records"] if r["status"]=="review_approved_pending_regression" and r["authorized_skills"]==["notification","order-query"]),None)
            if joint:
                reserve("ablation")
                factorial=ablate(*common,dataset,catalog,config,output/"ablation",joint_arm=joint,
                                 provider_factory=metered,concurrency=spec["concurrency"],max_calls=spec["ablation_calls"])
                record("ablation",factorial)
            else:
                record("ablation",{"status":"skipped_no_reviewed_joint"})
        reserve("search")
        arm_limits=Limits(spec["search_calls_per_strategy"],spec["search_candidates"],limits.tokens,limits.seconds,limits.cost_usd,
                          limits.input_per_million,limits.output_per_million)
        result=search(*common,output/"regression",dataset,spec["validation"],catalog,config,output/"search",
                      factory=metered,limits=arm_limits,concurrency=spec["concurrency"])
        record("search",result)
        memory=ExperienceStore(output/"experience.sqlite")
        try:
            imported=import_experience(memory,*common,output/"regression",dataset,catalog)
        finally:
            memory.close()
        record("memory_import",imported)
        if result["status"]!="complete":
            status="partial"
    except Exception as exc:  # noqa: BLE001 - retain partial evidence without raw provider error text
        status="blocked"
        stages.append({"stage":"stop","error_type":type(exc).__name__})
    result={"schema_version":1,"status":status,"plan_hash":plan["plan_hash"],"stages":stages,"resources":meter.record(),
            "deployment_status":"not_promoted","next_gate":"human experience review, memory comparison and predeclared sealed candidate"}
    result["experiment_hash"]=digest(result)
    write_json(output/"experiment.json",result)
    return result
