"""Phase 05 protocol fixtures only; no actual model measurements."""
import copy
import json

import pytest
from test_phase03 import fixture_bundle as fixture_bundle
from test_phase04 import TransportDouble, patch_for
from test_phase04 import context as context

from skill_routing.evaluation.ablation import factorial_metadata, factorial_report
from skill_routing.evaluation.regression import gate, pair_reports
from skill_routing.evaluation.regression_pipeline import ablate, regress
from skill_routing.evaluation.replay import summarize
from skill_routing.evaluation.reviewed import load_reviewed
from skill_routing.harness.snapshot import digest
from skill_routing.optimizer.patch import apply_patch
from skill_routing.optimizer.pipeline import rewrite
from skill_routing.runtime.provider import Config


def cases():
    return [
        {"case_id":"a","allowed_routes":["q"],"expected_status":"ROUTED","family_id":"query"},
        {"case_id":"b","allowed_routes":["n"],"expected_status":"ROUTED","family_id":"notify"},
        {"case_id":"c","allowed_routes":["q"],"expected_status":"ROUTED","protected":True,"criticality":"critical"},
        {"case_id":"d","allowed_routes":[],"expected_status":"NO_ROUTE","protected":True,"criticality":"normal"},
    ]


def report(data,values,hash_value="candidate",env="env"):
    protocol={"repeat":3,"concurrency":8,"max_calls":len(data)*48,
              "quotas":[[c["case_id"],i,16] for c in data for i in range(3)]}
    ph=digest(protocol)
    rows=[]
    for c,vs in zip(data,values):
        for i,v in enumerate(vs if isinstance(vs,list) else [vs]*3):
            status=v if v in ("NO_ROUTE","INFRA_ERROR","BUDGET_LIMIT","STEP_LIMIT") else "ROUTED"
            rows.append({"case_id":c["case_id"],"repeat_index":i,"route_status":status,"status":status,
                         "first_route":v if status=="ROUTED" else None,"run_id":hash_value+":"+c["case_id"]+":"+str(i),
                         "environment_hash":env,"candidate_hash":hash_value,"protocol_hash":ph})
    return {"schema_version":2,"mode":"first-route","execution_kind":"live","environment_hash":env,
            "dataset_hash":"dataset","protocol_hash":ph,"protocol":protocol,"candidate_hash":hash_value,
            "observations":rows,"metrics":summarize(data,rows,3),"model_calls":len(rows)*2,
            "usage":{"prompt_tokens":100,"completion_tokens":30},"wall_ms":100}


def test_repair_regression_and_target_gate():
    cs=cases()
    before=report(cs,["n","n","q","NO_ROUTE"],"base")
    after=report(cs,["q","q","q","NO_ROUTE"])
    pair=pair_reports(before,after,cs,["a"])
    assert pair["case_transitions"]=={"repair":1,"regression":1,"unchanged_correct":2}
    assert pair["repeat_transitions"]["repair"]==3
    assert pair["majority_delta"]==0
    assert gate(pair,"small")["status"]=="small_pass"
    assert gate(pair,"full")["status"]=="safe_nonchampion"
    assert pair["per_case"][0]["target"]
    assert pair["control_confusion"] and pair["candidate_confusion"]


def test_positive_full_gain():
    cs=cases()
    pair=pair_reports(report(cs,["n","n","q","NO_ROUTE"],"base"),
                      report(cs,["q","n","q","NO_ROUTE"]),cs,["a"])
    assert pair["majority_delta"]==0.25
    assert gate(pair,"full")["status"]=="champion_eligible"


@pytest.mark.parametrize("values,status",[
    (["q","n",["q","q","n"],"NO_ROUTE"],"rejected_protection"),
    (["q","n","q","q"],"rejected_protection"),
    (["q","n",["q","q","INFRA_ERROR"],"NO_ROUTE"],"blocked_incomplete"),
    (["q","n","q",["NO_ROUTE","NO_ROUTE","BUDGET_LIMIT"]],"blocked_incomplete"),
    (["n","n","q","NO_ROUTE"],"no_target_gain"),
])
def test_hard_gates(values,status):
    cs=cases()
    pair=pair_reports(report(cs,["n","n","q","NO_ROUTE"],"base"),report(cs,values),cs,["a"])
    assert gate(pair,"small")["status"]==status
    if status=="blocked_incomplete":
        assert pair["majority_delta"] is None and pair["paired_coverage"]<1


def test_critical_baseline_failure_not_excused():
    cs=cases()
    pair=pair_reports(report(cs,["n","n","n","NO_ROUTE"],"base"),
                      report(cs,["q","n","n","NO_ROUTE"]),cs,["a"])
    assert pair["critical_failures"]==["c"]
    assert gate(pair,"full")["status"]=="rejected_protection"


@pytest.mark.parametrize("mutation,match",[
    ("env","pair mismatch"),("protocol","pair mismatch"),("same","equals control"),
    ("metrics","metrics mismatch"),("observation","provenance"),("fixture","live first-route"),
    ("missing","observations must include"),
])
def test_pair_invalid(mutation,match):
    cs=cases()
    before=report(cs,["n","n","q","NO_ROUTE"],"base")
    after=report(cs,["q","n","q","NO_ROUTE"])
    if mutation=="env":
        after["environment_hash"]="other"
    elif mutation=="protocol":
        after["protocol_hash"]="different"
    elif mutation=="same":
        after["candidate_hash"]="base"
    elif mutation=="metrics":
        after["metrics"]["eligible"]=999
    elif mutation=="observation":
        after["observations"][0]["candidate_hash"]="wrong"
    elif mutation=="fixture":
        after["execution_kind"]="scripted-test"
    else:
        after["observations"].pop()
    with pytest.raises(ValueError,match=match):
        pair_reports(before,after,cs,["a"])


def test_factorial_exact_text_and_effect():
    cs=cases()
    parent={"order-query":"old q","notification":"old n","other":"unchanged"}
    joint={**parent,"order-query":"new q","notification":"new n"}
    metadata=factorial_metadata(parent,joint)
    reports={a:report(cs,v,digest(metadata[a])) for a,v in {
        "D00":["n","q","q","NO_ROUTE"],"D10":["q","q","q","NO_ROUTE"],
        "D01":["n","n","q","NO_ROUTE"],"D11":["q","n","q","NO_ROUTE"]}.items()}
    result=factorial_report(reports,metadata,cs)
    assert result["scores"]=={"D00":0.5,"D10":0.75,"D01":0.75,"D11":1.0}
    assert result["effects"]["interaction"]==0
    assert result["effects"]["joint"]==0.5
    reports["D11"]=report(cs,["q","q","q","NO_ROUTE"],digest(metadata["D11"]))
    assert factorial_report(reports,metadata,cs)["effects"]["interaction"]==-0.25
    bad=copy.deepcopy(metadata)
    bad["D10"]["order-query"]="independently rewritten"
    with pytest.raises(ValueError,match="factor text"):
        factorial_report(reports,bad,cs)
    with pytest.raises(ValueError,match="exactly both"):
        factorial_metadata(parent,{**joint,"other":"changed"})
    reports["D11"]=report(cs,["q","n",["q","q","INFRA_ERROR"],"NO_ROUTE"],digest(metadata["D11"]))
    result=factorial_report(reports,metadata,cs)
    assert result["status"]=="partial" and result["effects"] is None


def test_reviewed_loader_reconstructs_and_rejects_changed_overlay(context,monkeypatch,tmp_path):
    bundle,diagnosis,packs,_,_,catalog=context
    monkeypatch.setattr("skill_routing.optimizer.pipeline.load_diagnosis",lambda *args:(bundle,diagnosis,packs))
    out=tmp_path/"rewrite"
    rewrite("unused","unused","unused",catalog,out,provider=TransportDouble())
    monkeypatch.setattr("skill_routing.evaluation.reviewed.load_diagnosis",lambda *args:(bundle,diagnosis,packs))
    _,_,_,accepted,_,_=load_reviewed("unused","unused",out,"unused",catalog)
    assert len(accepted)==3
    path=out/accepted[0]["arm"]/"overlay.json"
    path.write_text(json.dumps({"notification":"tampered"}))
    with pytest.raises(ValueError,match="overlay mismatch"):
        load_reviewed("unused","unused",out,"unused",catalog)


class Probe:
    kind="live"
    def close(self):
        pass


def test_staged_pipeline_budget_shared_control_and_no_deployment(monkeypatch,tmp_path):
    cs=cases()
    control={}
    accepted=[{"arm":f"arm-00{i}","direction":{"target_case_ids":["a"]},
               "candidate":{"candidate_hash":f"cand{i}","overlay":{"q":f"new{i}"}}} for i in (1,2)]
    snapshot={"environment_hash":"env"}
    source={"rewrite_hash":"source","parent_candidate_hash":"base"}
    monkeypatch.setattr("skill_routing.evaluation.regression_pipeline._setup",
                        lambda *args:({},source,control,accepted,{},[],cs,"dataset",snapshot))
    monkeypatch.setattr("skill_routing.evaluation.regression_pipeline.create_snapshot",lambda *args:snapshot)
    paths=[]
    def replay(factory,config,catalog,snap,subset,dh,dataset,path,overlay,concurrency,cap):
        paths.append(path.name)
        values={c["case_id"]:("q" if overlay else "n") if c["case_id"]=="a" else
                (c["allowed_routes"][0] if c["allowed_routes"] else "NO_ROUTE") for c in subset}
        return report(subset,[values[c["case_id"]] for c in subset],next(iter(overlay.values())) if overlay else "base")
    monkeypatch.setattr("skill_routing.evaluation.regression_pipeline._replay",replay)
    args=("unused","unused","unused","unused",None,Config())
    planned=regress(*args,tmp_path/"plan")
    assert not paths and planned["recommended_champion"] is None
    result=regress(*args,tmp_path/"live",provider_factory=Probe,max_calls=2000)
    assert paths.count("full-control")==1 and paths.count("full-candidate")==2
    assert all(r["status"]=="champion_eligible" for r in result["records"])
    assert result["recommended_champion"]=="cand1" and result["deployment_status"]=="not_promoted"
    assert result["budget"]["actual_replay_calls"]<=result["budget"]["reserved"]<=2000
    paths.clear()
    partial=regress(*args,tmp_path/"budget",provider_factory=Probe,max_calls=300)
    assert paths==["small-control","small-candidate"]
    assert partial["status"]=="partial" and partial["recommended_champion"] is None
    assert partial["records"][0]["status"]=="budget_blocked_full"
    assert partial["records"][1]["status"]=="budget_blocked_small"


def test_ablation_pipeline_projection_review_budget_and_artifacts(context,monkeypatch,tmp_path):
    bundle,diagnosis,packs,plan,parent,catalog=context
    d=plan[-1]
    pack=packs[d["cluster_id"]]
    patch=patch_for(d,pack,parent)
    candidate=apply_patch(patch,d,pack,parent,bundle["snapshot"],catalog)
    accepted=[{"arm":"arm-003","direction":d,"patch":patch,"candidate":candidate}]
    cs=cases()
    snapshot=bundle["snapshot"]
    source={"rewrite_hash":"source"}
    monkeypatch.setattr("skill_routing.evaluation.regression_pipeline._setup",
                        lambda *args:(bundle,source,{},accepted,packs,plan,cs,"dataset",snapshot))
    calls=[]
    class ReviewDouble(TransportDouble):
        def generate(self,messages,tools):
            calls.append("review")
            return super().generate(messages,tools)
        def close(self):
            pass
    def replay(factory,config,catalog,snap,subset,dh,dataset,path,overlay,concurrency,cap):
        calls.append(path.name)
        return report(subset,["q","n","q","NO_ROUTE"],digest({**parent,**overlay}),snapshot["environment_hash"])
    monkeypatch.setattr("skill_routing.evaluation.regression_pipeline._replay",replay)
    args=("unused","unused","unused","unused",catalog,Config())
    result=ablate(*args,tmp_path/"plan",joint_arm="arm-003")
    assert not calls and result["status"]=="planned"
    assert result["required_reserved_calls"]==770
    with pytest.raises(ValueError,match="insufficient budget"):
        ablate(*args,tmp_path/"too-small",joint_arm="arm-003",provider_factory=ReviewDouble,max_calls=769)
    assert not calls and not (tmp_path/"too-small").exists()
    rejected=ablate(*args,tmp_path/"reject",joint_arm="arm-003",provider_factory=lambda:ReviewDouble(reject=True))
    assert calls==["review"] and rejected["status"]=="projection_rejected"
    calls.clear()
    result=ablate(*args,tmp_path/"success",joint_arm="arm-003",provider_factory=ReviewDouble,max_calls=770)
    assert calls==["review","review","D00","D10","D01","D11"]
    assert result["factorial"]["effects"]["interaction"]==0
    assert result["review_calls_attempted"]==2 and result["deployment_status"]=="research_only_not_promoted"
    assert (tmp_path/"success"/"D10.review.json").is_file()
