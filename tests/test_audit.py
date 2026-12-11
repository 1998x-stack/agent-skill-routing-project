"""Release audit regression cases. Local scripted transport, never external evidence."""
import json
from hashlib import sha256
from pathlib import Path

import pytest
from test_phase02 import Scripted, call
from test_phase03 import hypotheses
from test_phase04 import patch_for, review_for

from skill_routing.acceptance.pipeline import full_execution
from skill_routing.acceptance.seal import seal_candidate
from skill_routing.acceptance.verify import verify_full_row
from skill_routing.domain.store import Store
from skill_routing.experiment import run_experiment
from skill_routing.harness.snapshot import FrozenCatalog, create_snapshot, digest
from skill_routing.memory.store import ExperienceStore
from skill_routing.registry.catalog import Catalog
from skill_routing.runtime.provider import Config

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("kwargs",[{"timeout":float("nan")},{"timeout":float("inf")},{"max_steps":0},{"max_calls":True},{"model":""}])
def test_direct_config_rejects_invalid_limits(kwargs):
    with pytest.raises(ValueError):
        Config(**kwargs)


def test_frozen_baseline_and_overlay_format():
    cat=Catalog(ROOT/"skills")
    snapshot=create_snapshot(cat,Config(),[{"case_id":"a"}],"fixture")
    for value in (" padded ","two\nlines","bad\x00text"):
        with pytest.raises(ValueError,match="invalid description"):
            FrozenCatalog(snapshot,cat,{"order-query":value})
    snapshot["environment"]["skill_metadata"][0]["description"]="fabricated"
    snapshot["environment_hash"]=digest(snapshot["environment"])
    with pytest.raises(ValueError,match="baseline metadata"):
        FrozenCatalog(snapshot,cat)


def test_full_deterministic_reconstruction_and_rehashed_tamper(tmp_path):
    cat=Catalog(ROOT/"skills")
    cfg=Config()
    store=Store()
    try:
        store.seed()
        before=digest(list(store.db.iterdump()))
        expected=store.aggregate({})
    finally:
        store.close()
    case={"case_id":"a","identity":"viewer","messages":[{"role":"user","content":"count orders"}],"allowed_routes":["order-query"],
          "expected_status":"ROUTED","approvals":[],"e2e":{"expected_db_hash":before,
          "required_tools":[{"tool":"aggregate_orders","arguments":{"filters":{}},"result_hash":digest(expected)}],
          "allowed_mutations":[],"answer_review_required":True}}
    snapshot=create_snapshot(cat,cfg,[case],"fixture")
    class Double(Scripted):
        kind="live"
        def close(self):
            pass
    def factory():
        return Double([[call("read_description",{"name":"order-query"},1)],[call("activate_skill",{"name":"order-query"},2)],
                       [call("aggregate_orders",{"filters":{}},3)],"120 orders"])
    path=tmp_path/"full"
    row=full_execution(factory,cfg,cat,snapshot,{},[case],path,16)["rows"][0]
    assert row["passed"]
    assert verify_full_row(path,row,case,snapshot,cat,cfg,{})==row
    run=path/"runs"/row["run_id"]
    trace=run/"trace.jsonl"
    events=[json.loads(line) for line in trace.read_text().splitlines()]
    next(e for e in events if e.get("tool")=="aggregate_orders")["result"]=[{"count":999}]
    trace.write_text("".join(json.dumps(e,ensure_ascii=False)+"\n" for e in events))
    row["trace_hash"]=sha256(trace.read_bytes()).hexdigest()
    manifest=json.loads((run/"manifest.json").read_text())
    manifest["trace_sha256"]=row["trace_hash"]
    (run/"manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match="deterministic trace"):
        verify_full_row(path,row,case,snapshot,cat,cfg,{})


def test_unified_runner_real_cross_phase_artifacts(tmp_path):
    """Only the provider is a test double; actual stage implementations and files are used."""
    dev=tmp_path/"development"
    val=tmp_path/"validation"
    dev.mkdir()
    val.mkdir()
    def case(cid,text,route,protected=False):
        return {"case_id":cid,"family_id":"fixture-"+cid,"identity":"operator",
                "messages":[{"role":"user","content":text}],"allowed_routes":[route],"expected_status":"ROUTED",
                "protected":protected,"criticality":"critical" if protected else "normal",
                "rationale":"Fixture responsibility boundary; not a human-reviewed label.","approvals":[]}
    cases=[case("d1","target dev","order-query"),case("d2","query control","order-query",True),
           case("d3","notify control","notification",True)]
    validation=[case("v1","target val","order-query"),case("v2","query val","order-query",True),
                case("v3","notify val","notification",True)]
    dp,vp=dev/"cases.jsonl",val/"cases.jsonl"
    for file,rows in ((dp,cases),(vp,validation)):
        file.write_text("".join(json.dumps(c)+"\n" for c in rows),encoding="utf-8")
    spec=json.loads((ROOT/"configs/experiment.example.json").read_text())
    spec.update(development=str(dp),validation=str(vp),skills=str(ROOT/"skills"),
                max_clusters=2,max_rewrites=2,search_candidates=2,concurrency=1,
                regression_calls=1000,search_calls_per_strategy=1000,total_calls=5000,
                input_per_million=0.2,output_per_million=0.8,run_ablation=False)
    sp=tmp_path/"spec.json"
    sp.write_text(json.dumps(spec))
    class Double:
        kind="live"  # test-only adapter marker; outputs never leave pytest tempdir
        def __init__(self):
            self.index=0
            self.route=None
        def close(self):
            pass
        def generate(self,messages,tools):
            self.index+=1
            def response(msg,finish):
                return {"message":{"role":"assistant",**msg},"finish_reason":finish,"model":"test-double",
                        "response_id":f"fixture-{self.index}","usage":{"prompt_tokens":10,"completion_tokens":5}}
            if not tools:
                payload=json.loads(messages[1]["content"])
                if "direction" not in payload:
                    value=hypotheses(payload["evidence"])
                elif "candidate" in payload:
                    value=review_for(payload["candidate"],payload["direction"],payload["evidence"])
                else:
                    value=patch_for(payload["direction"],payload["evidence"],payload["parent_metadata"])
                return response({"content":json.dumps(value)},"stop")
            names={t["function"]["name"] for t in tools}
            if "read_description" not in names:
                return response({"content":"fixture final answer"},"stop")
            if self.index==1:
                name,args="read_description",{"name":"notification"}
            elif self.index==2:
                original=messages[1]["content"]
                metadata=json.loads(messages[-1]["content"])
                changed=metadata["description"].startswith("仅在明确")
                self.route="notification" if original.startswith("notify") or (original.startswith("target") and not changed) else "order-query"
                name,args=("activate_skill",{"name":self.route}) if self.route=="notification" else ("read_description",{"name":self.route})
            else:
                name,args="activate_skill",{"name":self.route}
            return response({"content":None,"tool_calls":[call(name,args,self.index)]},"tool_calls")
    planned=run_experiment(sp,tmp_path/"plan",provider_factory=lambda:pytest.fail("offline called provider"))
    assert planned["status"]=="planned" and not planned["holdout_access"]
    out=tmp_path/"experiment"
    result=run_experiment(sp,out,live=True,provider_factory=Double)
    assert result["status"]=="pending_human_review",result
    assert [r["stage"] for r in result["stages"]]==["first_route","full_baseline","diagnosis","rewrite","regression","search","memory_import"]
    memory=ExperienceStore(out/"experience.sqlite")
    try:
        rows=memory.freeze()["rows"]
        assert {r["record"]["kind"] for r in rows}=={"diagnosis","optimization"}
        assert all(r["status"]=="pending" for r in rows)
    finally:
        memory.close()
    candidate=seal_candidate(out/"replay",out/"diagnosis",out/"rewrite",out/"regression",out/"search/complementary",
                             dp,vp,Catalog(ROOT/"skills"),"a"*64,tmp_path/"seal.json")
    assert candidate["schema_version"]==2 and candidate["candidate_hash"]!=candidate["root_hash"]
    assert result["resources"]["calls_attempted"]<=spec["total_calls"]
