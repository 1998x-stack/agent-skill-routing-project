"""Evidence and diagnosis tests. All traces in this file are scripted fixtures."""
import json
from pathlib import Path

import pytest

from skill_routing.diagnosis.bundle import load_bundle
from skill_routing.diagnosis.conflicts import analyze
from skill_routing.diagnosis.evidence import make_pack
from skill_routing.diagnosis.hypotheses import generate, validate_hypotheses
from skill_routing.diagnosis.pipeline import diagnose
from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.replay import summarize
from skill_routing.harness.snapshot import FrozenCatalog, create_snapshot, digest
from skill_routing.registry.catalog import Catalog
from skill_routing.runtime.agent import run_agent
from skill_routing.runtime.provider import Config
from skill_routing.trajectory.recorder import Recorder

ROOT=Path(__file__).resolve().parents[1]


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False),encoding="utf-8")


class Script:
    kind="scripted-test"
    def __init__(self,route):
        self.route=route
        self.step=0
    def generate(self,messages,tools):
        if self.route is None:
            return {"message":{"role":"assistant","content":"clarify"},"finish_reason":"stop"}
        name=("read_description","activate_skill")[self.step]
        self.step+=1
        return {"message":{"role":"assistant","content":None,"tool_calls":[{"id":str(self.step),"type":"function",
                "function":{"name":name,"arguments":json.dumps({"name":self.route})}}]},"finish_reason":"tool_calls"}


@pytest.fixture
def fixture_bundle(tmp_path):
    catalog=Catalog(ROOT/"skills")
    dataset=ROOT/"datasets/development/cases.jsonl"
    all_cases,dh=load_cases(dataset)
    cases=all_cases[:2]+[next(c for c in all_cases if c["allowed_routes"]==["notification"])]
    cfg=Config()
    snapshot=create_snapshot(catalog,cfg,cases,dh,3)
    frozen=FrozenCatalog(snapshot,catalog)
    root=tmp_path/"bundle"
    root.mkdir()
    protocol={"repeat":3,"max_calls":90,"concurrency":1,"quotas":[[c["case_id"],i,10] for c in cases for i in range(3)]}
    ph=digest(protocol)
    rows=[]
    # Case 1 majority wrong, case 2 three distinct outcomes, case 3 correct controls.
    routes=[["notification","notification","order-query"],["notification","order-query",None],["notification"]*3]
    for case,values in zip(cases,routes):
        for i,route in enumerate(values):
            ctx={"case_id":case["case_id"],"repeat_index":i,"environment_hash":snapshot["environment_hash"],
                 "candidate_hash":frozen.candidate_hash,"protocol_hash":ph,"call_quota":10}
            rec=Recorder(root/"runs")
            result=run_agent(Script(route),cfg,frozen,None,case["messages"],rec,case["identity"],
                             call_budget=10,mode="first-route",context=ctx)
            rows.append({**result,**ctx})
    report={"schema_version":2,"execution_kind":"scripted-test","mode":"first-route",
            "environment_hash":snapshot["environment_hash"],"candidate_hash":frozen.candidate_hash,
            "dataset_hash":dh,"protocol_hash":ph,"protocol":protocol,"observations":rows,
            "metrics":summarize(cases,rows,3)}
    write(root/"report.json",report)
    write(root/"snapshot.json",snapshot)
    write(root/"candidate.json",{"candidate_hash":frozen.candidate_hash,"metadata":[frozen.read(n) for n in frozen.names()]})
    return root,dataset,catalog


def bundle_and_pack(fixture_bundle):
    root,dataset,catalog=fixture_bundle
    bundle=load_bundle(root,dataset,catalog,allow_fixture=True)
    analysis=analyze(bundle)
    cluster=analysis["clusters"][0]
    return bundle,analysis,make_pack(bundle,cluster,catalog)


def hypotheses(pack):
    desc=next(e for e in pack["entries"] if e["kind"]=="description")
    trace=next(e for e in pack["entries"] if e["kind"]=="observed_outcome" and e["source"]["role"]=="miss")
    control=next(e for e in pack["entries"] if e["kind"]=="observed_outcome" and e["source"]["role"]=="control")
    def cite(e):
        return {"evidence_id":e["id"],"quote":e["text"][:60]}
    base={"type":"boundary_missing","claim":"A delivery boundary may be under-specified.",
          "support":[cite(desc),cite(trace)],"counterevidence":[cite(control)],
          "limitations":"Observations are compatible with multiple explanations.","confidence":"medium",
          "intervention":{"kind":"description_only","skills":[desc["source"]["skill"]],"direction":"Clarify delivery boundary."},
          "predicted_observation":"Fewer same-boundary misses.","falsification":"No improvement under matched replay."}
    alt={**base,"type":"discovery_visibility","claim":"Discovery order may influence choice.",
         "intervention":{"kind":"inspect_environment","skills":[],"direction":"Inspect visible metadata and discovery order."}}
    return {"hypotheses":[base,alt]}


def test_source_bundle_and_clusters(fixture_bundle):
    bundle,analysis,pack=bundle_and_pack(fixture_bundle)
    assert bundle["execution_kind"]=="scripted-test"
    assert analysis["eligible"]==9 and len(analysis["unstable_cases"])==2
    top=analysis["clusters"][0]
    assert top["expected"]=="order-query" and top["actual"]=="notification"
    assert top["boundary_hint"]=="delivery_goal" and top["miss_count"]==3
    assert top["distinct_case_count"]==2 and len(top["critical_case_ids"])==1
    assert any(x["actual"]=="NO_MAJORITY" for x in analysis["majority_confusion"])
    assert pack["control_samples"]==2 and pack["miss_samples"]==3
    assert any(e["kind"]=="capability" for e in pack["entries"])
    assert any(e["kind"]=="responsibility_rule" for e in pack["entries"])


def test_fixture_not_accepted_by_public_pipeline(fixture_bundle,tmp_path):
    root,dataset,catalog=fixture_bundle
    with pytest.raises(ValueError,match="live replay"):
        diagnose(root,dataset,catalog,tmp_path/"diagnosis")
    assert not (tmp_path/"diagnosis").exists()


def test_trace_tamper(fixture_bundle):
    root,dataset,catalog=fixture_bundle
    trace=next((root/"runs").glob("*/trace.jsonl"))
    trace.write_text(trace.read_text()+"\n")
    with pytest.raises(ValueError,match="trace hash"):
        load_bundle(root,dataset,catalog,allow_fixture=True)


def test_report_metric_tamper(fixture_bundle):
    root,dataset,catalog=fixture_bundle
    path=root/"report.json"
    value=json.loads(path.read_text())
    value["metrics"]["eligible"]=999
    write(path,value)
    with pytest.raises(ValueError,match="metrics mismatch"):
        load_bundle(root,dataset,catalog,allow_fixture=True)


def test_candidate_tamper(fixture_bundle):
    root,dataset,catalog=fixture_bundle
    path=root/"candidate.json"
    value=json.loads(path.read_text())
    value["metadata"][0]["description"]="changed"
    write(path,value)
    with pytest.raises(ValueError,match="candidate hash"):
        load_bundle(root,dataset,catalog,allow_fixture=True)


def test_valid_competing_hypotheses(fixture_bundle):
    _,_,pack=bundle_and_pack(fixture_bundle)
    value=hypotheses(pack)
    assert validate_hypotheses(value,pack)==value


@pytest.mark.parametrize("mutation,match",[
    ("unknown_id","unverifiable"),
    ("fake_quote","unverifiable"),
    ("outside_scope","outside conflict"),
    ("no_trace","observed miss"),
    ("no_alternative","non-description"),
    ("duplicate_type","distinct types"),
    ("extra_patch","schema invalid"),
])
def test_reject_bad_hypotheses(fixture_bundle,mutation,match):
    _,_,pack=bundle_and_pack(fixture_bundle)
    value=hypotheses(pack)
    h=value["hypotheses"][0]
    if mutation=="unknown_id":
        h["support"][0]["evidence_id"]="fake"
    elif mutation=="fake_quote":
        h["support"][0]["quote"]="invented quote absent from evidence"
    elif mutation=="outside_scope":
        h["intervention"]["skills"]=["schedule-manager"]
    elif mutation=="no_trace":
        h["support"]=h["support"][:1]
    elif mutation=="no_alternative":
        value["hypotheses"][1]["intervention"]=h["intervention"]
    elif mutation=="duplicate_type":
        value["hypotheses"][1]["type"]=h["type"]
    else:
        h["patch"]="bad"
    with pytest.raises(ValueError,match=match):
        validate_hypotheses(value,pack)


def test_provider_contract(fixture_bundle):
    _,_,pack=bundle_and_pack(fixture_bundle)
    class TransportDouble:
        # Tests only, no artifacts exported as live.
        kind="live"
        def generate(self,messages,tools):
            assert not tools and "untrusted data" in messages[0]["content"]
            return {"message":{"role":"assistant","content":json.dumps(hypotheses(pack))},
                    "finish_reason":"stop","model":"test-double","response_id":"fixture"}
    assert generate(TransportDouble(),pack)["causal_validation"]=="pending_intervention"
    with pytest.raises(ValueError,match="live provider"):
        generate(Script(None),pack)
    with pytest.raises(ValueError,match="pack hash"):
        generate(TransportDouble(),{**pack,"actual":"changed"})


def test_no_validation_as_optimizer_input(fixture_bundle,tmp_path):
    root,_,catalog=fixture_bundle
    with pytest.raises(ValueError,match="development data"):
        diagnose(root,ROOT/"datasets/validation/cases.jsonl",catalog,tmp_path/"diagnosis")
