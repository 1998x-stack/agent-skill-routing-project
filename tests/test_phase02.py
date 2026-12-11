"""Offline protocol tests only; no model accuracy claims."""
import json
from dataclasses import replace
from pathlib import Path

import pytest

from skill_routing.domain.store import Store
from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.replay import compare_modes, run_frozen, summarize
from skill_routing.harness.preflight import preflight
from skill_routing.harness.snapshot import (
    FrozenCatalog,
    create_snapshot,
    load_snapshot,
    save_snapshot,
    verify_snapshot,
)
from skill_routing.registry.catalog import Catalog
from skill_routing.runtime.agent import run_agent
from skill_routing.runtime.provider import Config
from skill_routing.trajectory.recorder import Recorder

ROOT=Path(__file__).resolve().parents[1]

class Scripted:
    kind="scripted-test"
    def __init__(self,turns):
        self.turns=iter(turns)
        self.requests=[]
    def generate(self,messages,tools):
        self.requests.append((list(messages),tools))
        calls=next(self.turns)
        msg={"role":"assistant","content":calls if isinstance(calls,str) else None}
        if not isinstance(calls,str):
            msg["tool_calls"]=calls
        return {"message":msg,"finish_reason":"stop" if isinstance(calls,str) else "tool_calls","usage":{"prompt_tokens":7,"completion_tokens":3},"model":"fixture"}

def call(name,args,i):
    return {"id":f"call-{i}","type":"function","function":{"name":name,"arguments":json.dumps(args)}}

def prefix():
    return [[call("list_skills",{},0)],[call("search_skills",{"query":"order-query"},1)],
            [call("read_description",{"name":"order-query"},2)],[call("activate_skill",{"name":"order-query"},3)]]

@pytest.fixture
def env():
    cat=Catalog(ROOT/"skills")
    cases,dh=load_cases(ROOT/"datasets/development/cases.jsonl")
    cfg=Config()
    snap=create_snapshot(cat,cfg,cases,dh,3)
    return cat,cfg,cases,dh,snap

def run(provider,cat,cfg,mode,store=None,identity="operator",budget=None):
    rec=Recorder()
    result=run_agent(provider,cfg,cat,store,[{"role":"user","content":"test query"}],rec,identity,
                     call_budget=budget,mode=mode)
    return result,rec

def test_stop_before_body_and_business(env,monkeypatch):
    cat,cfg,_,_,snap=env
    frozen=FrozenCatalog(snap,cat)
    def forbidden(*args):
        raise AssertionError("body loading forbidden")
    monkeypatch.setattr(cat,"activate",forbidden)
    result,rec=run(Scripted(prefix()),frozen,cfg,"first-route")
    assert result["status"]=="ROUTED" and result["first_route"]=="order-query"
    assert result["model_calls"]==4 and result["route_checkpoint"]["model_calls"]==4
    assert result["answer"] is None
    assert rec.events[-2]["event"]=="replay_stop"
    assert all(e.get("tool")!="activate_skill" for e in rec.events if e["event"]=="tool_result")
    with pytest.raises(ValueError,match="must not receive"):
        run(Scripted(prefix()),frozen,cfg,"first-route",object())

def test_prefix_parity_and_full_business(env):
    cat,cfg,_,_,snap=env
    frozen=FrozenCatalog(snap,cat)
    a=Scripted(prefix()+[[call("aggregate_orders",{"filters":{}},4)],"done"])
    b=Scripted(prefix())
    store=Store()
    try:
        store.seed()
        full,_=run(a,frozen,cfg,"full",store)
        replay,_=run(b,frozen,cfg,"first-route")
    finally:
        store.close()
    assert a.requests[:4]==b.requests
    assert full["prefix"]==replay["prefix"]
    assert full["first_route"]==replay["first_route"]
    assert full["route_checkpoint"]["usage"]==replay["usage"]
    assert full["model_calls"]==6 and replay["model_calls"]==4

def test_overlay_changes_search_not_environment(env):
    cat,cfg,cases,dh,snap=env
    orig=FrozenCatalog(snap,cat)
    patched=FrozenCatalog(snap,cat,{"order-query":"unique_overlay_token"})
    assert orig.environment_hash==patched.environment_hash
    assert orig.candidate_hash!=patched.candidate_hash
    assert patched.search("unique_overlay_token")==[patched.read("order-query")]
    assert orig.search("unique_overlay_token")==[]
    assert cat.read("order-query")==orig.read("order-query")
    assert verify_snapshot(snap,cat,cfg,cases,dh,3)==snap
    for bad in ({"unknown":"hi"},{"order-query":" "},{"order-query":"a"*601},["not a map"]):
        with pytest.raises(ValueError):
            FrozenCatalog(snap,cat,bad)

def test_snapshot_roundtrip_and_drift(env,tmp_path):
    cat,cfg,cases,dh,snap=env
    path=tmp_path/"snapshot.json"
    save_snapshot(path,snap)
    assert load_snapshot(path)==snap
    with pytest.raises(FileExistsError):
        save_snapshot(path,snap)
    with pytest.raises(ValueError,match="drift"):
        verify_snapshot(snap,cat,replace(cfg,max_steps=20),cases,dh,3)
    with pytest.raises(ValueError,match="drift"):
        verify_snapshot(snap,cat,cfg,cases[:-1],dh,3)
    damaged=json.loads(path.read_text())
    damaged["environment"]["clock"]="bad"
    path.write_text(json.dumps(damaged))
    with pytest.raises(ValueError,match="integrity"):
        load_snapshot(path)

def test_preflight_all_identities_and_cases(env):
    cat,_,cases,_,snap=env
    report=preflight(snap,cat,cases)
    assert report["status"]=="passed" and report["cases"]==38
    invalid={**cases[0],"identity":"viewer","allowed_routes":["notification"]}
    assert preflight(snap,cat,[invalid])["status"]=="failed"

@pytest.mark.parametrize("turns,expected",[
    ([[call("activate_skill",{"name":"order-query"},0)]],"INVALID_ARGUMENTS"),
    ([[call("activate_skill",{"name":"order-query"},0),call("list_skills",{},1)]],"INVALID_ARGUMENTS"),
    (["clarify"],"NO_ROUTE"),
    ([],"INFRA_ERROR"),
])
def test_terminal_taxonomy(env,turns,expected):
    cat,cfg,_,_,snap=env
    result,_=run(Scripted(turns),FrozenCatalog(snap,cat),cfg,"first-route")
    assert result["route_status"]==expected and result["first_route"] is None

def test_budget_and_legitimate_empty_search(env):
    cat,cfg,_,_,snap=env
    result,rec=run(Scripted([[call("search_skills",{"query":"不存在 xyz"},0)]]),FrozenCatalog(snap,cat),cfg,"first-route",budget=1)
    assert result["route_status"]=="BUDGET_LIMIT"
    assert any(e.get("result")=={"matches":[]} for e in rec.events)
    assert result["model_calls"]==1

def test_permission_and_illegal_args(env):
    cat,cfg,_,_,snap=env
    frozen=FrozenCatalog(snap,cat)
    result,_=run(Scripted([[call("read_description",{"name":"notification"},0)],[call("activate_skill",{"name":"notification"},1)]]),frozen,cfg,"first-route",identity="viewer")
    assert result["route_status"]=="INVALID_ARGUMENTS"
    result,_=run(Scripted([[call("activate_skill",{"name":"order-query","unexpected":1},0)]]),frozen,cfg,"first-route")
    assert result["route_status"]=="INVALID_ARGUMENTS"

def test_majority_partial_and_three_way_tie():
    cases=[{"case_id":"a","allowed_routes":["q"],"expected_status":"ROUTED"},{"case_id":"b","allowed_routes":["q"],"expected_status":"ROUTED"},{"case_id":"c","allowed_routes":["q"],"expected_status":"ROUTED"}]
    observations=[]
    for case,values in zip(cases,[[("ROUTED","q"),("ROUTED","q"),("ROUTED","n")],[("ROUTED","q"),("ROUTED","n"),("NO_ROUTE",None)],[("ROUTED","q"),("INFRA_ERROR",None),("UNSTARTED",None)]]):
        for index,(status,route) in enumerate(values):
            observations.append({"case_id":case["case_id"],"repeat_index":index,"route_status":status,"status":status,"first_route":route})
    m=summarize(cases,observations,3)
    assert m["eligible"]==7 and m["complete_cases"]==2
    assert m["majority_correct"]==1 and m["majority_accuracy"]==0.5
    assert m["majority_conservative_lower_bound"]==1/3
    assert m["per_case"][1]["correct"] is False and m["per_case"][2]["correct"] is None
    with pytest.raises(ValueError):
        summarize(cases,observations[:-1],3)

def test_replay_refuses_scripted_provider(env,tmp_path):
    cat,cfg,cases,dh,snap=env
    with pytest.raises(ValueError,match="live provider"):
        run_frozen(lambda:Scripted(prefix()),cfg,cat,snap,cases,dh,tmp_path/"runs")
    assert not (tmp_path/"runs").exists()

def test_compare_report_contract():
    # Synthetic report dictionaries for comparison math only, never exported as live evidence.
    row={"case_id":"a","repeat_index":0,"status":"COMPLETED","route_status":"ROUTED","first_route":"q","prefix":[],"elapsed_ms":20,"model_calls":3}
    full={"execution_kind":"live","mode":"full","environment_hash":"e","candidate_hash":"c","dataset_hash":"d","protocol_hash":"p","wall_ms":30,"model_calls":3,"usage":{},"observations":[row]}
    replay={**full,"mode":"first-route","observations":[{**row,"status":"ROUTED","elapsed_ms":10,"model_calls":2}]}
    report=compare_modes(full,replay)
    assert report["route_agreement"]==1 and report["prefix_exact_agreement"]==1
    with pytest.raises(ValueError,match="candidate_hash"):
        compare_modes(full,{**replay,"candidate_hash":"other"})
    partial=compare_modes(full,{**replay,"observations":[{**row,"route_status":"INFRA_ERROR"}]})
    assert partial["status"]=="partial" and partial["paired"]==0


def test_concurrent_budget_and_artifact_isolation(env,tmp_path):
    # Contract test only: the adapter is a test double, with live marker solely
    # to exercise the production evaluator path. Outputs stay in pytest tempdir.
    class TransportDouble(Scripted):
        kind="live"

    cat,cfg,cases,dh,_=env
    subset=cases[:3]
    snap=create_snapshot(cat,cfg,subset,dh,1)
    result=run_frozen(lambda:TransportDouble(prefix()),cfg,cat,snap,subset,dh,tmp_path/"runs",
                      repeat=1,concurrency=2,max_calls=5)
    assert result["model_calls"]==5
    assert result["status"]=="partial"
    assert result["metrics"]["route_status_counts"]=={"BUDGET_LIMIT":3}
    assert len({o["run_id"] for o in result["observations"]})==3
    assert all((tmp_path/"runs"/"runs"/o["run_id"]/"manifest.json").is_file() for o in result["observations"])
    second=run_frozen(lambda:TransportDouble(prefix()),cfg,cat,snap,subset,dh,tmp_path/"limited",
                      repeat=1,concurrency=2,max_calls=1)
    assert second["model_calls"]==1
    assert second["metrics"]["route_status_counts"]=={"BUDGET_LIMIT":1,"UNSTARTED":2}
    complete=run_frozen(lambda:TransportDouble(prefix()),cfg,cat,snap,subset,dh,tmp_path/"complete",
                        repeat=1,concurrency=3,max_calls=12)
    assert complete["status"]=="complete"
    assert complete["model_calls"]==12
    assert complete["metrics"]["majority_accuracy"]==1
    assert all(o["business_state_unchanged"] is None for o in complete["observations"])


def test_step_limit_and_fixture_failure(env,monkeypatch):
    cat,cfg,_,_,snap=env
    frozen=FrozenCatalog(snap,cat)
    result,_=run(Scripted([[call("list_skills",{},0)]]),frozen,replace(cfg,max_steps=1),"first-route")
    assert result["route_status"]=="STEP_LIMIT"
    def failure(*args):
        raise RuntimeError("simulator unavailable")
    monkeypatch.setattr(frozen,"search",failure)
    result,_=run(Scripted([[call("search_skills",{"query":"order-query"},0)]]),frozen,cfg,"first-route")
    assert result["route_status"]=="INFRA_ERROR"


def test_post_route_body_failure_does_not_change_route(env,monkeypatch):
    cat,cfg,_,_,snap=env
    frozen=FrozenCatalog(snap,cat)
    def fail(*args):
        raise RuntimeError("body unavailable")
    monkeypatch.setattr(cat,"activate",fail)
    store=Store()
    try:
        result,_=run(Scripted(prefix()),frozen,cfg,"full",store)
    finally:
        store.close()
    assert result["status"]=="INFRA_ERROR"
    assert result["route_status"]=="ROUTED"
    assert result["first_route"]=="order-query"
