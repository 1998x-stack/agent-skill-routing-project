"""One-use holdout, complete business execution, and manual release readiness."""
from hashlib import sha256
from pathlib import Path

from skill_routing.acceptance.holdout import assert_execution, load_holdout
from skill_routing.diagnosis.bundle import read_json, require
from skill_routing.domain.store import Store
from skill_routing.evaluation.regression import gate, pair_reports
from skill_routing.evaluation.regression_pipeline import _replay
from skill_routing.harness.preflight import preflight
from skill_routing.harness.snapshot import FrozenCatalog, create_snapshot, digest
from skill_routing.memory.store import scope
from skill_routing.optimizer.direction import verify_hash
from skill_routing.optimizer.pipeline import write_json
from skill_routing.runtime.agent import run_agent
from skill_routing.search.budget import Limits, Meter, Metered
from skill_routing.trajectory.recorder import Recorder


def check_seal(seal):
    verify_hash(seal,"seal_hash")
    require(seal["schema_version"]==1 and seal["status"]=="sealed_before_holdout","invalid seal")
    require(digest(seal["root_metadata"])==seal["root_hash"] and digest(seal["candidate_metadata"])==seal["candidate_hash"],"sealed metadata mismatch")
    require(seal["root_hash"]!=seal["candidate_hash"],"candidate equals root")


def full_execution(factory,config,catalog,snapshot,overlay,cases,folder,cap):
    folder.mkdir()
    frozen=FrozenCatalog(snapshot,catalog,overlay)
    rows=[]
    for case in cases:
        store=Store()
        provider=None
        recorder=Recorder(folder/"runs")
        try:
            provider=factory()
            store.seed()
            before=digest(list(store.db.iterdump()))
            result=run_agent(provider,config,frozen,store,case["messages"],recorder,case["identity"],case.get("approvals",[]),
                             call_budget=cap,mode="full",context={"case_id":case["case_id"],"environment_hash":snapshot["environment_hash"],"candidate_hash":frozen.candidate_hash})
            row=assert_execution(case,result,recorder.events,digest(list(store.db.iterdump())),before)
            row.update(trace_hash=result["trace_sha256"],route_status=result["route_status"],first_route=result["first_route"],
                       terminal_status=result["status"],answer_hash=digest(result.get("answer")))
            rows.append(row)
        finally:
            store.close()
            if provider is not None:
                provider.close()
    report={"schema_version":1,"candidate_hash":frozen.candidate_hash,"environment_hash":snapshot["environment_hash"],
            "rows":rows,"status":"machine_pass_pending_answer_review" if all(r["passed"] for r in rows) else "machine_failed"}
    report["full_hash"]=digest(report)
    write_json(folder/"full.json",report)
    return report


def accept(seal_path,manifest_path,holdout_path,development,validation,catalog,config,ledger,output,*,factory=None,limits=None,concurrency=4):
    seal=read_json(seal_path)
    check_seal(seal)
    require(Path(development).parent.name=="development" and Path(validation).parent.name=="validation","invalid source splits")
    hold,hh,_=load_holdout(seal,manifest_path,holdout_path,development,validation)
    snapshot=create_snapshot(catalog,config,hold,hh,3)
    require(scope(snapshot)==seal["scope"],"sealed semantic environment drift")
    baseline={m["name"]:m["description"] for m in snapshot["environment"]["skill_metadata"]}
    def overlay(metadata):
        require(set(metadata)==set(baseline),"sealed catalog mismatch")
        return {s:v for s,v in metadata.items() if baseline[s]!=v}
    before,after=overlay(seal["root_metadata"]),overlay(seal["candidate_metadata"])
    for arm in (before,after):
        require(preflight(snapshot,catalog,hold,arm)["status"]=="passed","holdout preflight failed")
    require(type(concurrency) is int and 1<=concurrency<=32,"invalid concurrency")
    limits=limits or Limits()
    cap=min(config.max_steps,config.max_calls)
    reservation=len(hold)*cap*7  # 2 x 3 route repeats plus one full candidate execution
    plan={"seal_hash":seal["seal_hash"],"holdout_hash":hh,"holdout_count":len(hold),"reserved_calls":reservation,
          "call_limit":limits.calls,"deployment_status":"not_promoted","status":"planned"}
    if factory is None:
        # Plan-only does not consume the one-use ledger, and contains no holdout requests.
        output=Path(output)
        output.mkdir(parents=True,exist_ok=False)
        write_json(output/"plan.json",plan)
        return plan
    require(limits.calls>=reservation,"insufficient complete holdout call reservation")
    probe=factory()
    try:
        require(probe.kind=="live","live provider required")
    finally:
        probe.close()
    output=Path(output)
    require(not output.exists(),"output already exists")
    ledger=Path(ledger)
    ledger.mkdir(parents=True,exist_ok=True)
    lock={"seal_hash":seal["seal_hash"],"holdout_hash":hh,"status":"consumed_before_first_call"}
    # One use per dataset in this local ledger, including aborted experiments.
    write_json(ledger/(hh+".json"),lock)
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/"seal.json",seal)
    write_json(output/"plan.json",plan)
    write_json(output/"snapshot.json",snapshot)
    meter=Meter(limits)
    def metered():
        return Metered(factory(),meter)
    common=(metered,config,catalog,snapshot,hold,hh,holdout_path)
    a=_replay(*common,output/"route-root",before,concurrency,cap)
    b=_replay(*common,output/"route-candidate",after,concurrency,cap)
    pair=pair_reports(a,b,hold,[c["case_id"] for c in hold])
    decision=gate(pair,"full")
    write_json(output/"route-pair.json",pair)
    full=None
    if decision["status"]=="champion_eligible" and meter.can_start(len(hold)*cap):
        # Use same frozen holdout catalog and full Agent Loop. No memory injected.
        full=full_execution(metered,config,catalog,snapshot,after,hold,output/"full-candidate",cap)
    result={"schema_version":1,"seal_hash":seal["seal_hash"],"holdout_hash":hh,"route_pair_hash":digest(pair),
            "route_gate":decision,"full_hash":full["full_hash"] if full else None,
            "resources":meter.record(),"status":"pending_human_answer_review" if full and full["status"]=="machine_pass_pending_answer_review" else "rejected_or_blocked",
            "deployment_status":"not_promoted","rollback_hash":seal["root_hash"]}
    result["acceptance_hash"]=digest(result)
    write_json(output/"acceptance.json",result)
    return result


def finalize(acceptance_dir,review_file,output):
    directory=Path(acceptance_dir)
    result=read_json(directory/"acceptance.json")
    verify_hash(result,"acceptance_hash")
    require(result["status"]=="pending_human_answer_review","machine acceptance required")
    seal=read_json(directory/"seal.json")
    check_seal(seal)
    require(result["seal_hash"]==seal["seal_hash"],"acceptance seal mismatch")
    full=read_json(directory/"full-candidate/full.json")
    verify_hash(full,"full_hash")
    require(full["full_hash"]==result["full_hash"] and full["candidate_hash"]==seal["candidate_hash"] and all(r["passed"] for r in full["rows"]),"full evidence mismatch")
    pair=read_json(directory/"route-pair.json")
    require(digest(pair)==result["route_pair_hash"] and gate(pair,"full")==result["route_gate"] and result["route_gate"]["status"]=="champion_eligible","route gate mismatch")
    review=read_json(review_file)
    require(review["acceptance_hash"]==result["acceptance_hash"] and review["reviewer"].strip(),"review provenance required")
    expected={r["run_id"]:r["answer_hash"] for r in full["rows"]}
    require(len(expected)==len(full["rows"]),"duplicate full run IDs")
    for row in full["rows"]:
        rid=row["run_id"]
        require(isinstance(rid,str) and len(rid)==32 and all(c in "0123456789abcdef" for c in rid),"invalid full run ID")
        folder=directory/"full-candidate/runs"/rid
        manifest=read_json(folder/"manifest.json")
        require(sha256((folder/"trace.jsonl").read_bytes()).hexdigest()==row["trace_hash"]==manifest["trace_sha256"],"full trace hash mismatch")
        require(manifest["run_id"]==rid and manifest["mode"]=="full" and manifest["context"]["case_id"]==row["case_id"]
                and manifest["context"]["candidate_hash"]==seal["candidate_hash"] and digest(manifest.get("answer"))==row["answer_hash"],"full manifest mismatch")
    rows=review["answers"]
    require(len(rows)==len(expected) and {r["run_id"]:r["answer_hash"] for r in rows}==expected,"answer review coverage mismatch")
    require(all(type(r["passed"]) is bool and isinstance(r["reason"],str) and r["reason"].strip() for r in rows),"explicit answer verdict and reason required")
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    passed=all(r["passed"] for r in rows)
    release={"schema_version":1,"acceptance_hash":result["acceptance_hash"],"review_hash":digest(review),
             "seal_hash":seal["seal_hash"],"root_hash":seal["root_hash"],"candidate_hash":seal["candidate_hash"],
             "root_metadata":seal["root_metadata"],"candidate_metadata":seal["candidate_metadata"],
             "status":"release_eligible" if passed else "rejected_answer_review","deployment_status":"not_promoted"}
    release["release_hash"]=digest(release)
    write_json(output/"release.json",release)
    return release


def rollback_drill(release_path,output):
    release=read_json(release_path)
    verify_hash(release,"release_hash")
    require(release["status"]=="release_eligible","accepted local release required")
    root,candidate=release["root_metadata"],release["candidate_metadata"]
    require(digest(root)==release["root_hash"] and digest(candidate)==release["candidate_hash"],"release metadata mismatch")
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    # Local immutable pointer snapshots; never edit SKILL.md or deploy.
    write_json(output/"before.json",{"active_hash":release["candidate_hash"],"metadata":candidate})
    write_json(output/"after.json",{"active_hash":release["root_hash"],"metadata":root})
    require(digest(read_json(output/"after.json")["metadata"])==release["root_hash"],"rollback verification failed")
    result={"release_hash":release["release_hash"],"from":release["candidate_hash"],"to":release["root_hash"],
            "status":"local_rollback_drill_passed","deployment_status":"not_promoted"}
    write_json(output/"rollback.json",result)
    return result
