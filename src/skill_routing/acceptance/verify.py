"""Recompute release evidence from private labels and recorded turns, without API calls."""
import json
import re
from hashlib import sha256

from skill_routing.acceptance.holdout import assert_execution, load_holdout
from skill_routing.diagnosis.bundle import load_bundle, read_json, require
from skill_routing.domain.store import Store
from skill_routing.evaluation.regression import gate, pair_reports
from skill_routing.harness.snapshot import (
    FrozenCatalog,
    digest,
    execution_hash,
    load_snapshot,
    verify_snapshot,
)
from skill_routing.memory.store import scope
from skill_routing.optimizer.direction import verify_hash
from skill_routing.runtime.agent import run_agent
from skill_routing.runtime.provider import Config
from skill_routing.trajectory.recorder import Recorder


def normalized(event):
    """Remove only nondeterministic recorder timing and the local verifier kind."""
    value={k:v for k,v in event.items() if k not in ("elapsed_ms","execution_kind")}
    if "checkpoint" in value:
        value["checkpoint"]={k:v for k,v in value["checkpoint"].items() if k!="elapsed_ms"}
    return value


def verify_full_row(folder,row,case,snapshot,catalog,config,overlay):
    rid=row["run_id"]
    require(isinstance(rid,str) and re.fullmatch(r"[a-f0-9]{32}",rid),"invalid full run ID")
    path=folder/"runs"/rid
    require(path.resolve().is_relative_to((folder/"runs").resolve()),"full trace path escape")
    manifest=read_json(path/"manifest.json")
    raw=(path/"trace.jsonl").read_bytes()
    require(sha256(raw).hexdigest()==row["trace_hash"]==manifest["trace_sha256"],"full trace hash mismatch")
    events=[json.loads(line) for line in raw.decode().splitlines() if line]
    require(events and events[0]["event"]=="start" and events[-1]["event"]=="terminal","invalid full trace boundaries")
    frozen=FrozenCatalog(snapshot,catalog,overlay)
    context={"case_id":case["case_id"],"environment_hash":snapshot["environment_hash"],"candidate_hash":frozen.candidate_hash}
    require(manifest["run_id"]==rid and manifest["mode"]=="full" and manifest["execution_kind"]=="live" and manifest["context"]==context,"full manifest mismatch")
    responses=[{k:v for k,v in e.items() if k not in ("schema_version","run_id","seq","event","elapsed_ms","step")}
               for e in events if e["event"]=="model_response"]
    class Recorded:
        kind="recorded-verifier"
        def generate(self,messages,tools):
            return next(iterator)
    iterator=iter(responses)
    recorder=Recorder()
    recorder.run_id=rid
    store=Store()
    try:
        store.seed()
        before=digest(list(store.db.iterdump()))
        result=run_agent(Recorded(),config,frozen,store,case["messages"],recorder,case["identity"],case.get("approvals",[]),
                         call_budget=min(config.max_steps,config.max_calls),mode="full",context=context)
        require(next(iterator,None) is None,"unused recorded response")
        require([normalized(e) for e in events]==[normalized(e) for e in recorder.events],"full deterministic trace replay mismatch")
        require(all(result[k]==manifest[k] for k in ("status","route_status","first_route","answer","model_calls","tool_calls","usage")),"full terminal manifest mismatch")
        rebuilt=assert_execution(case,result,recorder.events,digest(list(store.db.iterdump())),before)
        rebuilt.update(trace_hash=row["trace_hash"],route_status=result["route_status"],first_route=result["first_route"],
                       terminal_status=result["status"],answer_hash=digest(result.get("answer")))
        require(rebuilt==row and rebuilt["passed"],"full business assertion mismatch")
    finally:
        store.close()
    return rebuilt


def verify_acceptance(directory,manifest_path,holdout_path,development,validation,catalog):
    result=read_json(directory/"acceptance.json")
    verify_hash(result,"acceptance_hash")
    require(result["status"]=="pending_human_answer_review","machine acceptance required")
    seal=read_json(directory/"seal.json")
    verify_hash(seal,"seal_hash")
    require(seal["schema_version"]==2 and seal["status"]=="sealed_before_holdout" and result["seal_hash"]==seal["seal_hash"],"acceptance seal mismatch")
    require(digest(seal["root_metadata"])==seal["root_hash"] and digest(seal["candidate_metadata"])==seal["candidate_hash"],"sealed metadata mismatch")
    hold,hh,_=load_holdout(seal,manifest_path,holdout_path,development,validation)
    require(result["holdout_hash"]==hh,"holdout identity mismatch")
    snapshot=load_snapshot(directory/"snapshot.json")
    config=Config(**snapshot["environment"]["model_config"])
    verify_snapshot(snapshot,catalog,config,hold,hh,3)
    require(scope(snapshot)==seal["scope"] and execution_hash(snapshot)==seal["execution_hash"],"sealed execution environment drift")
    a=load_bundle(directory/"route-root",holdout_path,catalog)
    b=load_bundle(directory/"route-candidate",holdout_path,catalog)
    require(a["snapshot"]==b["snapshot"]==snapshot and a["cases"]==b["cases"]==hold,"holdout replay scope mismatch")
    require(a["report"]["candidate_hash"]==seal["root_hash"] and b["report"]["candidate_hash"]==seal["candidate_hash"],"holdout candidate mismatch")
    pair=pair_reports(a["report"],b["report"],hold,[c["case_id"] for c in hold])
    require(read_json(directory/"route-pair.json")==pair and digest(pair)==result["route_pair_hash"] and gate(pair,"full")==result["route_gate"] and result["route_gate"]["status"]=="champion_eligible","route gate mismatch")
    full=read_json(directory/"full-candidate/full.json")
    verify_hash(full,"full_hash")
    require(full["full_hash"]==result["full_hash"] and full["candidate_hash"]==seal["candidate_hash"] and full["environment_hash"]==snapshot["environment_hash"],"full evidence mismatch")
    require([r["case_id"] for r in full["rows"]]==[c["case_id"] for c in hold] and len({r["run_id"] for r in full["rows"]})==len(hold),"full holdout coverage mismatch")
    baseline={m["name"]:m["description"] for m in snapshot["environment"]["skill_metadata"]}
    overlay={s:v for s,v in seal["candidate_metadata"].items() if baseline[s]!=v}
    for row,case in zip(full["rows"],hold):
        verify_full_row(directory/"full-candidate",row,case,snapshot,catalog,config,overlay)
    return result,seal,full
