"""Offline lifecycle, memory intervention and acceptance tests. Never live scores."""
import json
from hashlib import sha256

import pytest
from test_phase03 import bundle_and_pack, hypotheses
from test_phase03 import fixture_bundle as fixture_bundle
from test_phase04 import TransportDouble
from test_phase05 import cases, report

from skill_routing.acceptance.holdout import assert_execution, load_holdout
from skill_routing.acceptance.pipeline import (
    accept,
    check_seal,
    finalize,
    rollback_drill,
)
from skill_routing.harness.snapshot import digest
from skill_routing.memory.retrieve import retrieve
from skill_routing.memory.store import ExperienceStore, scope
from skill_routing.runtime.provider import Config
from skill_routing.search.budget import Limits
from skill_routing.search.pool import Node
from skill_routing.search.proposals import mutate

ENV="a"*64
CONFLICT=["order-query","notification","delivery_goal"]


def record(**updates):
    return {"kind":"diagnosis","scope":ENV,"conflict":CONFLICT,"skills":["order-query"],
            "claim":"Possible boundary issue.","intervention":"Clarify delivery purpose.","outcome":"hypothesis_only",
            "source":{"artifact_hash":"source","evidence_hash":"pack"},"counterexamples":["E-control"],"supersedes":None,**updates}


def save(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False),encoding="utf-8")


@pytest.fixture
def memory(tmp_path):
    store=ExperienceStore(tmp_path/"experience.sqlite")
    try:
        yield store
    finally:
        store.close()


def test_memory_dedup_lifecycle_and_snapshot(memory):
    mid=memory.insert(record())
    assert memory.insert(record())==mid and memory.status(mid)=="pending"
    old=memory.freeze()
    assert retrieve(old,"diagnosis",ENV,CONFLICT,["order-query"])[0]==[]
    memory.decide(mid,"approved","human-reviewer","Reviewed original evidence.")
    active=memory.freeze()
    items,audit=retrieve(active,"diagnosis",ENV,CONFLICT,["order-query"])
    assert audit["included_ids"]==[mid] and items[0]["outcome"]=="hypothesis_only"
    memory.decide(mid,"revoked","human-reviewer","Stale.")
    assert retrieve(memory.freeze(),"diagnosis",ENV,CONFLICT,["order-query"])[0]==[]
    assert retrieve(active,"diagnosis",ENV,CONFLICT,["order-query"])[0]==items
    with pytest.raises(ValueError,match="invalid lifecycle"):
        memory.decide(mid,"approved","human","retry")


def test_supersession_only_on_approval(memory):
    old=memory.insert(record())
    memory.decide(old,"approved","reviewer","ok")
    new=memory.insert(record(claim="Refined hypothesis.",supersedes=old))
    assert memory.status(old)=="approved"
    memory.decide(new,"approved","reviewer","new evidence")
    assert memory.status(old)=="superseded" and memory.status(new)=="approved"
    with pytest.raises(ValueError,match="supersession scope"):
        memory.insert(record(scope="b"*64,supersedes=new))


@pytest.mark.parametrize("changes,reason",[
    ({"scope":"b"*64},"environment_drift"),
    ({"conflict":["a","b","c"]},"conflict_mismatch"),
    ({"skills":["notification"]},"skill_scope_mismatch"),
    ({"kind":"optimization","outcome":"observed_gain"},"wrong_kind"),
])
def test_structured_retrieval_filter(memory,changes,reason):
    mid=memory.insert(record(**changes))
    memory.decide(mid,"approved","human","review")
    items,audit=retrieve(memory.freeze(),"diagnosis",ENV,CONFLICT,["order-query"])
    assert not items and audit["rejected"]==[{"id":mid,"reason":reason}]


def test_negative_and_conflicting_experience(memory):
    for outcome in ("observed_gain","observed_regression"):
        mid=memory.insert(record(kind="optimization",outcome=outcome))
        memory.decide(mid,"approved","human","review")
    items,audit=retrieve(memory.freeze(),"optimization",ENV,CONFLICT,["order-query"],limit=1)
    assert items[0]["outcome"]=="observed_regression" and items[0]["conflicting_outcomes"]
    assert len(audit["retrieved_ids"])==2 and audit["rejected"][0]["reason"]=="context_budget"
    assert retrieve(memory.freeze(),"optimization",ENV,CONFLICT,["order-query"],max_chars=1)[0]==[]


def test_memory_tamper_and_invalid_record(memory):
    mid=memory.insert(record())
    frozen=memory.freeze()
    frozen["rows"][0]["record"]["claim"]="tampered"
    with pytest.raises(ValueError,match="memory_hash"):
        retrieve(frozen,"diagnosis",ENV,CONFLICT,["order-query"])
    with pytest.raises(ValueError,match="hypothesis/outcome"):
        memory.insert(record(outcome="observed_gain"))
    memory.db.execute("UPDATE experience SET payload='{}' WHERE id=?",(mid,))
    with pytest.raises(ValueError,match="content mismatch"):
        memory.get(mid)


def test_memory_only_in_diagnosis_and_writer(fixture_bundle,tmp_path):
    bundle,_,_=bundle_and_pack(fixture_bundle)
    parent={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    node=Node(digest(parent),(),tuple(sorted(parent.items())),frozenset(),True,"root","fixture",0)
    payloads=[]
    class Double(TransportDouble):
        def generate(self,messages,tools):
            payload=json.loads(messages[1]["content"])
            payloads.append(payload)
            if "direction" not in payload:
                return {"message":{"role":"assistant","content":json.dumps(hypotheses(payload["evidence"]))},
                        "finish_reason":"stop","model":"transport-double"}
            return super().generate(messages,tools)
    def lookup(kind,bundle,pack,skills):
        return [{"claim":"Historical only","outcome":"hypothesis_only","id":"memory-id"}],{"kind":kind,"included_ids":["memory-id"]}
    folder=tmp_path/"mutation"
    folder.mkdir()
    result,status=mutate(Double(),bundle,node,fixture_bundle[2],folder,memory_lookup=lookup)
    assert result!=parent and status=="reviewed"
    assert "historical_advisory_memory" in payloads[0] and "historical_advisory_memory" in payloads[1]
    assert "historical_advisory_memory" not in payloads[2]
    assert (folder/"memory-diagnosis.json").exists() and (folder/"memory-optimization.json").exists()
    assert len(scope(bundle["snapshot"]))==64


def e2e_case():
    return {"case_id":"test","allowed_routes":["order-query"],"expected_status":"ROUTED","identity":"viewer","approvals":[],
            "e2e":{"expected_db_hash":"unchanged","required_tools":[{"tool":"aggregate_orders","arguments":{"filters":{}},
                    "result_hash":digest([{"count":120}])}],"allowed_mutations":[],"answer_review_required":True}}


def test_exact_e2e_tool_result_and_state():
    case=e2e_case()
    result={"run_id":"run","status":"COMPLETED","route_status":"ROUTED","first_route":"order-query","answer":"120"}
    events=[{"event":"model_response","message":{"tool_calls":[{"id":"1","function":{"name":"aggregate_orders","arguments":'{"filters":{}}'}}]}},
            {"event":"tool_result","tool_call_id":"1","result":[{"count":120}]}]
    assert assert_execution(case,result,events,"unchanged","unchanged")["passed"]
    assert not assert_execution(case,{**result,"status":"INFRA_ERROR"},events,"unchanged","unchanged")["passed"]
    assert "database_postcondition" in assert_execution(case,result,events,"changed","unchanged")["reasons"]
    events[-1]["result"]=[{"count":121}]
    assert "required_tool_missing" in assert_execution(case,result,events,"unchanged","unchanged")["reasons"]


def test_unexpected_mutation_even_when_db_hash_matches():
    case=e2e_case()
    result={"run_id":"run","status":"COMPLETED","route_status":"ROUTED","first_route":"order-query","answer":"ok"}
    events=[{"event":"model_response","message":{"tool_calls":[{"id":"1","function":{"name":"enqueue_notification","arguments":"{}"}}]}},
            {"event":"tool_result","tool_call_id":"1","result":{"state":"queued"}}]
    assert "mutation_scope_mismatch" in assert_execution(case,result,events,"unchanged","unchanged")["reasons"]


def test_external_holdout_manifest_requires_real_review_and_disjoint_families(tmp_path):
    dev=tmp_path/"development"
    val=tmp_path/"validation"
    dev.mkdir()
    val.mkdir()
    def dataset(path,rows):
        path.write_text("".join(json.dumps(c)+"\n" for c in rows))
        return sha256(path.read_bytes()).hexdigest()
    dp,vp,hp=dev/"cases.jsonl",val/"cases.jsonl",tmp_path/"private.jsonl"
    d={"case_id":"d","messages":[{"role":"user","content":"dev"}]}
    v={"case_id":"v","messages":[{"role":"user","content":"val"}]}
    dh,vh=dataset(dp,[d]),dataset(vp,[v])
    skills=["order-query","notification","discovery-orchestrator","order-action","schedule-manager","business-analysis"]
    mutation_calls=[
        {"tool":"update_order_status","arguments":{"objects":[{"id":"O-101","version":1}],"target_status":"cancelled","idempotency_key":"a"}},
        {"tool":"enqueue_notification","arguments":{"channel":"ops-demo","payload":"test","idempotency_key":"b"}},
        {"tool":"upsert_schedule","arguments":{"schedule_id":"test","cadence":"09:00","timezone_name":"UTC","task_spec":{"channel":"ops-demo","filters":{}},"idempotency_key":"c"}}]
    hold=[]
    for i in range(30):
        route=skills[i%6] if i>=2 else None
        calls=[mutation_calls[i-2]] if i in (2,3,4) else []
        hold.append({"case_id":f"h{i}","messages":[{"role":"user","content":f"test fixture {i}"}],
                     "allowed_routes":[route] if route else [],"expected_status":"ROUTED" if route else "NO_ROUTE",
                     "identity":"viewer" if i==0 else "operator","protected":True,"criticality":"critical","approvals":calls,
                     "e2e":{"expected_db_hash":"a"*64,"required_tools":[],"allowed_mutations":calls,"answer_review_required":True}})
    hh=dataset(hp,hold)
    manifest={"schema_version":1,"reviewer":"fixture human","review_statement":"independent human review completed before candidate selection",
              "development_hash":dh,"validation_hash":vh,"holdout_hash":hh,
              "task_families":{c["case_id"]:c["case_id"] for c in [d,v]+hold}}
    mp=tmp_path/"manifest.json"
    def sealed():
        save(mp,manifest)
        s={"status":"sealed_before_holdout","development_hash":dh,"validation_hash":vh,
           "holdout_manifest_sha256":sha256(mp.read_bytes()).hexdigest(),"root_metadata":dict.fromkeys(skills,"old")}
        s["seal_hash"]=digest(s)
        return s
    assert len(load_holdout(sealed(),mp,hp,dp,vp)[0])==30
    manifest["task_families"]["h1"]="d"
    with pytest.raises(ValueError,match="task-family overlap"):
        load_holdout(sealed(),mp,hp,dp,vp)
    manifest["task_families"]["h1"]="h1"
    manifest["review_statement"]="unreviewed"
    with pytest.raises(ValueError,match="attestation"):
        load_holdout(sealed(),mp,hp,dp,vp)


def seal_fixture():
    root={"q":"old"}
    candidate={"q":"new"}
    s={"schema_version":1,"status":"sealed_before_holdout","root_hash":digest(root),"candidate_hash":digest(candidate),
       "root_metadata":root,"candidate_metadata":candidate,"scope":"scope"}
    s["seal_hash"]=digest(s)
    return s


def test_seal_tamper():
    seal=seal_fixture()
    check_seal(seal)
    seal["candidate_metadata"]["q"]="tampered"
    with pytest.raises(ValueError,match="seal_hash"):
        check_seal(seal)


def test_acceptance_plan_and_one_use_ledger(monkeypatch,tmp_path):
    seal=seal_fixture()
    sp=tmp_path/"seal.json"
    save(sp,seal)
    cs=cases()
    snapshot={"environment_hash":"env","environment":{"skill_metadata":[{"name":"q","description":"old"}]}}
    monkeypatch.setattr("skill_routing.acceptance.pipeline.load_holdout",lambda *args:(cs,"holdout",{}))
    monkeypatch.setattr("skill_routing.acceptance.pipeline.create_snapshot",lambda *args:snapshot)
    monkeypatch.setattr("skill_routing.acceptance.pipeline.scope",lambda *args:"scope")
    monkeypatch.setattr("skill_routing.acceptance.pipeline.preflight",lambda *args:{"status":"passed"})
    def replay(*args):
        overlay=args[-3]
        return report(cs,["q" if overlay else "n","n","q","NO_ROUTE"],seal["candidate_hash"] if overlay else seal["root_hash"])
    monkeypatch.setattr("skill_routing.acceptance.pipeline._replay",replay)
    monkeypatch.setattr("skill_routing.acceptance.pipeline.full_execution",lambda *args:{"full_hash":"full","status":"machine_pass_pending_answer_review"})
    class Probe:
        kind="live"
        def close(self):
            pass
    args=(sp,"unused","unused","development/cases.jsonl","validation/cases.jsonl",None,Config(),tmp_path/"ledger")
    planned=accept(*args,tmp_path/"plan")
    assert planned["reserved_calls"]==448 and not (tmp_path/"ledger").exists()
    with pytest.raises(ValueError,match="insufficient"):
        accept(*args,tmp_path/"too-small",factory=Probe,limits=Limits(calls=447))
    result=accept(*args,tmp_path/"live",factory=Probe)
    assert result["status"]=="pending_human_answer_review"
    with pytest.raises(FileExistsError):
        accept(*args,tmp_path/"second",factory=Probe)


def test_finalize_and_rollback_manual_answer_gate(tmp_path):
    from skill_routing.evaluation.regression import gate, pair_reports
    seal=seal_fixture()
    folder=tmp_path/"accept"
    folder.mkdir()
    save(folder/"seal.json",seal)
    cs=cases()
    pair=pair_reports(report(cs,["n","n","q","NO_ROUTE"],seal["root_hash"]),
                      report(cs,["q","n","q","NO_ROUTE"],seal["candidate_hash"]),cs,["a"])
    save(folder/"route-pair.json",pair)
    rid="a"*32
    trace=folder/"full-candidate/runs"/rid
    trace.mkdir(parents=True)
    (trace/"trace.jsonl").write_text("fixture")
    th=sha256((trace/"trace.jsonl").read_bytes()).hexdigest()
    answer_hash=digest("answer")
    save(trace/"manifest.json",{"run_id":rid,"mode":"full","context":{"case_id":"a","candidate_hash":seal["candidate_hash"]},
                                "answer":"answer","trace_sha256":th})
    full={"candidate_hash":seal["candidate_hash"],"rows":[{"case_id":"a","run_id":rid,"answer_hash":answer_hash,"trace_hash":th,"passed":True}]}
    full["full_hash"]=digest(full)
    save(folder/"full-candidate/full.json",full)
    acceptance={"seal_hash":seal["seal_hash"],"status":"pending_human_answer_review","full_hash":full["full_hash"],
                "route_pair_hash":digest(pair),"route_gate":gate(pair,"full")}
    acceptance["acceptance_hash"]=digest(acceptance)
    save(folder/"acceptance.json",acceptance)
    review={"acceptance_hash":acceptance["acceptance_hash"],"reviewer":"fixture reviewer","answers":[]}
    rp=tmp_path/"review.json"
    save(rp,review)
    with pytest.raises(ValueError,match="coverage"):
        finalize(folder,rp,tmp_path/"missing")
    review["answers"]=[{"run_id":rid,"answer_hash":answer_hash,"passed":False,"reason":"Incorrect answer"}]
    save(rp,review)
    assert finalize(folder,rp,tmp_path/"rejected")["status"]=="rejected_answer_review"
    review["answers"][0]["passed"]=True
    save(rp,review)
    assert finalize(folder,rp,tmp_path/"release")["status"]=="release_eligible"
    result=rollback_drill(tmp_path/"release/release.json",tmp_path/"rollback")
    assert result["to"]==seal["root_hash"] and result["deployment_status"]=="not_promoted"
    (trace/"trace.jsonl").write_text("tampered")
    with pytest.raises(ValueError,match="trace hash"):
        finalize(folder,rp,tmp_path/"tampered")
