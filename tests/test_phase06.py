"""Offline search contract tests; no actual DeepSeek scores."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from test_phase03 import bundle_and_pack, hypotheses
from test_phase03 import fixture_bundle as fixture_bundle
from test_phase04 import TransportDouble, patch_for
from test_phase04 import context as context
from test_phase05 import cases, report

from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.regression import gate, pair_reports
from skill_routing.harness.snapshot import digest
from skill_routing.optimizer.patch import apply_patch
from skill_routing.runtime.provider import Config
from skill_routing.search.budget import BudgetStop, Limits, Meter, Metered
from skill_routing.search.pipeline import run_strategy
from skill_routing.search.pool import Node, Pool, assess, merge_metadata
from skill_routing.search.proposals import merge, merge_patch, mutate
from skill_routing.search.seeds import load_seeds

ROOT=Path(__file__).resolve().parents[1]


def build_pool():
    cs=cases()
    base={"order-query":"old q","notification":"old n"}
    a={**base,"order-query":"new q"}
    b={**base,"notification":"new n"}
    pool=Pool(cs,"env")
    def add(meta,parents,values,safe,status,cost=5):
        return pool.add(meta,parents,report(cs,values,digest(meta)),safe=safe,status=status,evidence_ref="fixture",cost_calls=cost)
    root=add(base,(),["n","q","q","NO_ROUTE"],True,"root")
    na=add(a,(root.candidate_hash,),["q","q","q","NO_ROUTE"],True,"champion_eligible")
    nb=add(b,(root.candidate_hash,),["n","n","q","NO_ROUTE"],True,"champion_eligible")
    return pool,root,na,nb


def test_frontier_complement_and_immutable_dag():
    pool,root,a,b=build_pool()
    assert set(pool.frontier())=={a,b}
    assert pool.union()==pool.cases
    champ=pool.champion()
    assert pool.choose_mutation("greedy",set())==champ
    other=b if champ==a else a
    assert pool.choose_mutation("complementary",set())==other
    assert pool.choose_mutation("greedy",{champ.candidate_hash}) is None
    count,parents,combined=pool.choose_merge(set())
    assert count==4 and set(parents)=={a.candidate_hash,b.candidate_hash}
    assert combined=={"order-query":"new q","notification":"new n"}
    assert digest(combined) not in pool.nodes
    assert pool.choose_merge({parents}) is None
    with pytest.raises(AttributeError):
        a.safe=False
    changed=a.text()
    changed["order-query"]="bad"
    assert a.text()["order-query"]=="new q"
    assert root.candidate_hash==pool.root


def test_no_unsafe_parent_or_inherited_score():
    pool,root,a,b=build_pool()
    cs=cases()
    combined=merge_metadata(root.text(),a.text(),b.text())
    h=digest(combined)
    merged=pool.add(combined,(a.candidate_hash,b.candidate_hash),report(cs,["n","q","n","NO_ROUTE"],h),
                    safe=False,status="rejected_protection",evidence_ref="fixture",cost_calls=7)
    assert merged not in pool.frontier() and len(merged.correct)==1
    assert pool.union()==pool.cases
    with pytest.raises(ValueError,match="duplicate"):
        pool.add(combined,(root.candidate_hash,),report(cs,["q","n","q","NO_ROUTE"],h),safe=True,status="root",evidence_ref="x",cost_calls=0)
    new={**combined,"notification":"different"}
    with pytest.raises(ValueError,match="unsafe parent"):
        pool.add(new,(h,),report(cs,["q","n","q","NO_ROUTE"],digest(new)),safe=True,status="root",evidence_ref="x",cost_calls=0)


def test_conflicting_text_and_tie_break():
    pool,root,a,b=build_pool()
    assert merge_metadata(root.text(),a.text(),{**root.text(),"order-query":"other"}) is None
    newer={**a.text(),"order-query":"alternative"}
    node=pool.add(newer,(root.candidate_hash,),report(cases(),["q","q","q","NO_ROUTE"],digest(newer)),
                  safe=True,status="champion_eligible",evidence_ref="fixture",cost_calls=1)
    assert node in pool.frontier() and a not in pool.frontier()
    assert pool.champion()==node
    assert b in pool.frontier()


def test_parent_protection_in_addition_to_root():
    cs=cases()
    root=report(cs,["n","q","q","q"],"root")
    parent=report(cs,["q","q","q","NO_ROUTE"],"parent")
    child=report(cs,["q","n","q","q"],"child")
    safe,status,_=assess(root,child,cs,[parent])
    assert not safe and status=="rejected_parent_protection"
    incomplete=report(cs,["q","n",["q","q","INFRA_ERROR"],"NO_ROUTE"],"child")
    assert assess(root,incomplete,cs)[1]=="blocked_incomplete"


def test_concurrent_hard_call_budget():
    meter=Meter(Limits(calls=7,tokens=10000))
    def call(i):
        try:
            meter.begin()
        except BudgetStop:
            return False
        meter.end({"prompt_tokens":2,"completion_tokens":1})
        return True
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(call,range(40)))
    assert sum(results)==7 and meter.record()["calls_attempted"]==7
    assert meter.record()["prompt_tokens"]==14
    assert meter.record()["stop_reason"]=="call_budget"


@pytest.mark.parametrize("limits,usage,reason",[
    (Limits(tokens=5),{"prompt_tokens":5,"completion_tokens":1},"token_threshold"),
    (Limits(cost_usd=0.001,input_per_million=1000),{"prompt_tokens":2,"completion_tokens":1},"estimated_cost_threshold"),
    (Limits(),None,"unknown_usage"),
])
def test_resource_stop(limits,usage,reason):
    meter=Meter(limits)
    meter.begin()
    meter.end(usage)
    assert not meter.can_start()
    with pytest.raises(BudgetStop,match=reason):
        meter.begin()


def test_deadline_and_provider_usage(monkeypatch):
    meter=Meter(Limits(seconds=1))
    monkeypatch.setattr("skill_routing.search.budget.monotonic",lambda:meter.started+2)
    assert not meter.can_start()
    assert meter.record()["stop_reason"]=="wall_dispatch_deadline"


def test_failed_provider_counts_unknown_usage():
    class Failing:
        kind="live"
        def generate(self,*args):
            raise RuntimeError("provider failure")
    meter=Meter(Limits())
    with pytest.raises(RuntimeError):
        Metered(Failing(),meter).generate([],[])
    assert meter.record()["calls_attempted"]==1 and meter.record()["unknown_usage_calls"]==1
    assert not meter.can_start()


def test_merge_patch_and_separate_review(context,tmp_path):
    bundle,_,packs,plan,parent,catalog=context
    d=plan[-1]
    patch=patch_for(d,packs[d["cluster_id"]],parent)
    joint=apply_patch(patch,d,packs[d["cluster_id"]],parent,bundle["snapshot"],catalog)["effective_metadata"]
    def node(meta,parents=()):
        return Node(digest(meta),parents,tuple(sorted(meta.items())),frozenset(),True,"fixture","fixture",0)
    root=node(parent)
    a=node({**parent,"order-query":joint["order-query"]},(root.candidate_hash,))
    b=node({**parent,"notification":joint["notification"]},(root.candidate_hash,))
    candidate,_,_,pack=merge_patch(root,[a,b],joint,bundle["snapshot"],catalog)
    assert candidate["candidate_hash"]==digest(joint)
    assert set(pack["parent_ids"])=={a.candidate_hash,b.candidate_hash}
    before={s:catalog.skills[s].path.read_bytes() for s in parent}
    approved=tmp_path/"approved"
    approved.mkdir()
    assert merge(TransportDouble(),root,[a,b],joint,bundle["snapshot"],catalog,approved)==(joint,"reviewed")
    rejected=tmp_path/"rejected"
    rejected.mkdir()
    assert merge(TransportDouble(reject=True),root,[a,b],joint,bundle["snapshot"],catalog,rejected)==(None,"review_rejected")
    assert before=={s:catalog.skills[s].path.read_bytes() for s in parent}


def test_split_no_exact_request_overlap():
    dev,dh=load_cases(ROOT/"datasets/development/cases.jsonl")
    val,vh=load_cases(ROOT/"datasets/validation/cases.jsonl")
    def key(c):
        return digest([[m["role"]," ".join(m["content"].casefold().split())] for m in c["messages"]])
    assert len(dev)==38 and len(val)==26 and dh!=vh
    assert not {key(c) for c in dev}&{key(c) for c in val}


def test_strategy_fresh_replay_and_sealed_validation(monkeypatch,tmp_path):
    cs=cases()
    base={"order-query":"old q","notification":"old n"}
    a={**base,"order-query":"new q"}
    b={**base,"notification":"new n"}
    seeds=[{"arm":"arm-001","candidate":{"effective_metadata":a}},{"arm":"arm-002","candidate":{"effective_metadata":b}}]
    snap={"environment_hash":"env","environment":{"skill_metadata":[{"name":s,"description":v} for s,v in base.items()]}}
    vsnap={**snap,"environment_hash":"val"}
    seen=[]
    def replay(factory,config,catalog,snapshot,subset,dh,dataset,path,overlay,concurrency,cap):
        if dataset=="validation":
            assert (path.parent/"dag.json").is_file()
        seen.append((path.parent.name,path.name,dataset,dict(overlay)))
        q="q" if "order-query" in overlay else "n"
        n="n" if "notification" in overlay else "q"
        return report(subset,[q,n,"q","NO_ROUTE"],digest({**base,**overlay}),snapshot["environment_hash"])
    monkeypatch.setattr("skill_routing.search.pipeline._replay",replay)
    monkeypatch.setattr("skill_routing.search.pipeline.load_bundle",lambda *args:{})
    monkeypatch.setattr("skill_routing.search.pipeline.mutate",lambda *args:(None,"no_description_intervention"))
    monkeypatch.setattr("skill_routing.search.pipeline.merge",lambda provider,root,parents,metadata,*args:(metadata,"reviewed"))
    class Probe:
        kind="live"
        def close(self):
            pass
    def run(strategy):
        return run_strategy(strategy,tmp_path/strategy,base,seeds,cs,"dev","development",snap,cs,"val",
                            "validation",vsnap,None,Config(),Probe,Limits(candidates=3),1)
    greedy=run("greedy")
    comp=run("complementary")
    assert greedy["attempts"][-1]["operation"]=="mutation"
    assert comp["attempts"][-1]["operation"]=="merge"
    assert len(comp["dag"]["nodes"])==4 and len(greedy["dag"]["nodes"])==3
    assert comp["selection"]["candidate_accuracy"]==1
    assert greedy["selection"]["candidate_accuracy"]==0.75
    assert comp["limits"]==greedy["limits"]
    assert comp["selection"]["deployment_status"]=="not_promoted"
    sealed=json.loads((tmp_path/"complementary"/"dag.json").read_text())
    assert sealed["seal_hash"]==digest({k:v for k,v in sealed.items() if k!="seal_hash"})
    assert len([x for x in seen if x[1]=="root"])==2


def test_mutation_uses_observed_conflict_writer_and_reviewer(fixture_bundle,tmp_path):
    bundle,_,_=bundle_and_pack(fixture_bundle)
    catalog=fixture_bundle[2]
    parent={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    node=Node(digest(parent),(),tuple(sorted(parent.items())),frozenset(),True,"root","fixture",0)
    class DiagnosisDouble(TransportDouble):
        def generate(self,messages,tools):
            payload=json.loads(messages[1]["content"])
            if "direction" not in payload:
                assert not tools and "evidence" in payload
                self.calls.append("diagnosis")
                return {"message":{"role":"assistant","content":json.dumps(hypotheses(payload["evidence"]))},
                        "finish_reason":"stop","model":"transport-double","response_id":"diagnosis-fixture"}
            return super().generate(messages,tools)
    provider=DiagnosisDouble()
    path=tmp_path/"mutation"
    path.mkdir()
    metadata,status=mutate(provider,bundle,node,catalog,path)
    assert status=="reviewed" and len(provider.calls)==3 and metadata!=parent
    assert len([s for s in parent if parent[s]!=metadata[s]])==1
    assert (path/"diagnosis.json").is_file() and (path/"review.json").is_file()


def test_seed_import_reconstructs_both_gates_and_rejects_tampering(monkeypatch,tmp_path):
    cs=cases()
    root_hash="root"
    candidate_hash="candidate"
    control={}
    accepted=[{"arm":"arm-001","direction":{"target_case_ids":["a"]},"candidate":{"candidate_hash":candidate_hash}}]
    source={"rewrite_hash":"rewrite","parent_candidate_hash":root_hash,"dataset_hash":"dataset"}
    monkeypatch.setattr("skill_routing.search.seeds.load_reviewed",lambda *args:({},source,control,accepted,{},[]))
    monkeypatch.setattr("skill_routing.search.seeds.load_cases",lambda *args:(cs,"dataset"))
    small=[c for c in cs if c["case_id"]=="a" or c.get("protected")]
    a=report(small,["n","q","NO_ROUTE"],root_hash,"small")
    b=report(small,["q","q","NO_ROUTE"],candidate_hash,"small")
    x=report(cs,["n","n","q","NO_ROUTE"],root_hash)
    y=report(cs,["q","n","q","NO_ROUTE"],candidate_hash)
    small_pair=pair_reports(a,b,small,["a"])
    full_pair=pair_reports(x,y,cs,["a"])
    arm=tmp_path/"arm-001"
    arm.mkdir()
    rows={"small-control":(a,small),"small-candidate":(b,small),"full-control":(x,cs),"full-candidate":(y,cs)}
    def load(path,*args):
        r,scope=rows[path.name]
        return {"report":r,"cases":scope}
    monkeypatch.setattr("skill_routing.search.seeds.load_bundle",load)
    rec={"arm":arm.name,"candidate_hash":candidate_hash,"target_case_ids":["a"],"small_case_ids":[c["case_id"] for c in small],
         "small_gate":gate(small_pair,"small"),"full_gate":gate(full_pair,"full"),"full_pair_hash":digest(full_pair),
         "status":"champion_eligible"}
    reg={"schema_version":1,"mode":"live","execution_kind":"live_source","source_rewrite_hash":"rewrite",
         "control_hash":root_hash,"dataset_hash":"dataset","environment_hash":"env","records":[rec],"unprocessed_arms":[]}
    reg["regression_hash"]=digest(reg)
    def save(path,value):
        path.write_text(json.dumps(value),encoding="utf-8")
    save(tmp_path/"regression.json",reg)
    save(arm/"record.json",rec)
    save(arm/"small-pair.json",small_pair)
    save(arm/"full-pair.json",full_pair)
    assert load_seeds("unused","unused","unused",tmp_path,"unused",None)[3]==accepted
    save(arm/"full-pair.json",{**full_pair,"majority_delta":0.99})
    with pytest.raises(ValueError,match="full gate mismatch"):
        load_seeds("unused","unused","unused",tmp_path,"unused",None)
