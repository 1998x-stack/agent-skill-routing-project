"""Phase 04 tests: scripted transport doubles only, never live experiments."""
import copy
import json

import pytest
from test_phase03 import bundle_and_pack, hypotheses
from test_phase03 import fixture_bundle as fixture_bundle

from skill_routing.harness.snapshot import FrozenCatalog, digest
from skill_routing.optimizer.direction import directions, load_diagnosis
from skill_routing.optimizer.patch import apply_patch, text_hash
from skill_routing.optimizer.pipeline import rewrite
from skill_routing.optimizer.rewriter import rewrite_candidate
from skill_routing.validation.semantic import review_candidate, validate_review


def cite(e):
    return {"evidence_id":e["id"],"quote":e["text"][:60]}


@pytest.fixture
def context(fixture_bundle):
    bundle,analysis,pack=bundle_and_pack(fixture_bundle)
    hs=hypotheses(pack)["hypotheses"]
    hs[0]["intervention"]["skills"]=["notification","order-query"]
    record={"cluster_id":pack["cluster_id"],"pack_hash":pack["pack_hash"],
            "status":"hypotheses_only","causal_validation":"pending_intervention","hypotheses":hs}
    report={"schema_version":1,"execution_kind":"live_source","hypothesis_mode":"live",
            "environment_hash":bundle["report"]["environment_hash"],"candidate_hash":bundle["report"]["candidate_hash"],
            "dataset_hash":bundle["report"]["dataset_hash"],"source_hashes":bundle["source_hashes"],
            "analysis":analysis,"records":[record],"status":"partial",
            "unprocessed_clusters":[c["cluster_id"] for c in analysis["clusters"] if c["cluster_id"]!=pack["cluster_id"]]}
    report["diagnosis_hash"]=digest(report)
    packs={pack["cluster_id"]:pack}
    plan=directions(bundle,report,packs)
    parent={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    return bundle,report,packs,plan,parent,fixture_bundle[2]


def patch_for(direction,pack,parent):
    edits=[]
    for skill in direction["authorized_skills"]:
        evidence=next(e for e in pack["entries"] if e["kind"]=="description" and e["source"]["skill"]==skill)
        new={"notification":"仅在明确要求向外部渠道投递通知时使用；依照沙箱授权与收件方校验执行。",
             "order-query":"提供会话内订单汇总和明细查询，不负责向外部渠道投递通知。"}[skill]
        edits.append({"skill":skill,"old":parent[skill],"old_hash":text_hash(parent[skill]),"new":new,
                      "rationale":"Clarify delivery goal.","evidence":[cite(evidence)]})
    return {"direction_id":direction["direction_id"],"parent_candidate_hash":digest(parent),"edits":edits}


def review_for(candidate,direction,pack):
    rows=[]
    for skill in direction["authorized_skills"]:
        cap=next(e for e in pack["entries"] if e["kind"]=="capability" and e["source"]["skill"]==skill)
        rule=next(e for e in pack["entries"] if e["kind"]=="responsibility_rule")
        rows.append({"skill":skill,"description":candidate["effective_metadata"][skill],"capability_grounded":True,
                     "boundary_preserved":True,"direction_aligned":True,"issues":[],"evidence":[cite(cap),cite(rule)],
                     "reason":"Fixture review; no measured claim."})
    return {"candidate_hash":candidate["candidate_hash"],"patch_hash":candidate["patch_hash"],
            "direction_id":direction["direction_id"],"verdict":"approve","reviews":rows,"summary":"Fixture approval."}


def inputs(context):
    bundle,_,packs,plan,parent,catalog=context
    d=plan[-1]
    pack=packs[d["cluster_id"]]
    return patch_for(d,pack,parent),d,pack,parent,bundle["snapshot"],catalog


def test_arms_and_atomic_overlay(context):
    bundle,_,_,plan,parent,catalog=context
    assert [d["authorized_skills"] for d in plan]==[["notification"],["order-query"],["notification","order-query"]]
    before={s:catalog.skills[s].path.read_bytes() for s in catalog.names()}
    candidate=apply_patch(*inputs(context))
    assert set(candidate["overlay"])=={"notification","order-query"}
    assert candidate["evaluation_status"]=="not_evaluated"
    assert candidate["candidate_hash"]!=digest(parent)
    assert FrozenCatalog(bundle["snapshot"],catalog,candidate["overlay"]).candidate_hash==candidate["candidate_hash"]
    assert all(candidate["effective_metadata"][s]==parent[s] for s in parent if s not in candidate["overlay"])
    assert before=={s:catalog.skills[s].path.read_bytes() for s in catalog.names()}
    assert all(c["diff"].startswith("--- ") for c in candidate["changes"])


@pytest.mark.parametrize("mutation,match",[
    ("stale","stale parent"),("preimage","preimage"),("extra","unauthorized"),("missing","unauthorized"),
    ("duplicate","unauthorized"),("length","schema invalid"),("unchanged","unchanged"),
    ("newline","control character"),("fake_quote","unverifiable"),("wrong_skill_evidence","skill-local"),
    ("extra_field","schema invalid"),("direction","direction mismatch"),
])
def test_patch_rejected(context,mutation,match):
    patch,d,pack,parent,snapshot,catalog=inputs(context)
    edit=patch["edits"][0]
    if mutation=="stale":
        patch["parent_candidate_hash"]="bad"
    elif mutation=="preimage":
        edit["old_hash"]="bad"
    elif mutation=="extra":
        patch["edits"].append({**edit,"skill":"schedule-manager"})
    elif mutation=="missing":
        patch["edits"].pop()
    elif mutation=="duplicate":
        patch["edits"].append(copy.deepcopy(edit))
    elif mutation=="length":
        edit["new"]="字"*601
    elif mutation=="unchanged":
        edit["new"]=edit["old"]
    elif mutation=="newline":
        edit["new"]="line\nline"
    elif mutation=="fake_quote":
        edit["evidence"][0]["quote"]="absent quotation"
    elif mutation=="wrong_skill_evidence":
        edit["evidence"]=patch["edits"][1]["evidence"]
    elif mutation=="extra_field":
        edit["body"]="replace body"
    else:
        patch["direction_id"]="bad"
    with pytest.raises(ValueError,match=match):
        apply_patch(patch,d,pack,parent,snapshot,catalog)


@pytest.mark.parametrize("mutation,match",[
    ("stale","review reference"),("scope","review scope"),("description","description mismatch"),
    ("contradiction","contradicts"),("capability","capability evidence"),("rule","responsibility evidence"),
    ("fake_quote","unverifiable"),("unsupported_reject","lacks findings"),
])
def test_review_rejected(context,mutation,match):
    patch,d,pack,parent,snapshot,catalog=inputs(context)
    candidate=apply_patch(patch,d,pack,parent,snapshot,catalog)
    value=review_for(candidate,d,pack)
    row=value["reviews"][0]
    if mutation=="stale":
        value["patch_hash"]="bad"
    elif mutation=="scope":
        value["reviews"].pop()
    elif mutation=="description":
        row["description"]="not the candidate"
    elif mutation=="contradiction":
        row["capability_grounded"]=False
    elif mutation=="capability":
        row["evidence"]=row["evidence"][1:]
    elif mutation=="rule":
        row["evidence"]=row["evidence"][:1]
    elif mutation=="fake_quote":
        row["evidence"][0]["quote"]="not present"
    else:
        value["verdict"]="reject"
    with pytest.raises(ValueError,match=match):
        validate_review(value,candidate,d,pack)


class TransportDouble:
    kind="live"
    def __init__(self,*,reject=False,malformed=False):
        self.reject=reject
        self.malformed=malformed
        self.calls=[]
    def generate(self,messages,tools):
        assert not tools
        assert "untrusted data" in messages[0]["content"]
        self.calls.append(messages[0]["content"])
        payload=json.loads(messages[1]["content"])
        d,pack=payload["direction"],payload["evidence"]
        if "candidate" in payload:
            value=review_for(payload["candidate"],d,pack)
            if self.reject:
                value["verdict"]="reject"
                value["reviews"][0]["issues"]=["Insufficient support."]
        else:
            value=patch_for(d,pack,payload["parent_metadata"])
        return {"message":{"role":"assistant","content":"not-json" if self.malformed else json.dumps(value)},
                "finish_reason":"stop","model":"transport-double","response_id":str(len(self.calls))}


def test_separate_calls(context):
    _,d,pack,parent,snapshot,catalog=inputs(context)
    provider=TransportDouble()
    patch,candidate,writer=rewrite_candidate(provider,d,pack,parent,snapshot,catalog)
    review,reviewer=review_candidate(provider,candidate,patch,d,pack)
    assert review["verdict"]=="approve" and len(provider.calls)==2
    assert writer["prompt_hash"]!=reviewer["prompt_hash"]
    assert writer["response_id"]!=reviewer["response_id"]


def test_pipeline_plan_and_live_double(context,monkeypatch,tmp_path):
    bundle,report,packs,plan,_,catalog=context
    monkeypatch.setattr("skill_routing.optimizer.pipeline.load_diagnosis",lambda *args:(bundle,report,packs))
    out=tmp_path/"plan"
    result=rewrite("unused","unused","unused",catalog,out)
    assert result["calls_attempted"]=={"writer":0,"reviewer":0}
    assert result["unique_review_approved"]==0 and len(result["records"])==len(plan)
    assert (out/"control.overlay.json").exists()
    assert not list(out.glob("arm-*/overlay.json"))
    with pytest.raises(FileExistsError):
        rewrite("unused","unused","unused",catalog,out)
    out=tmp_path/"rewrite"
    provider=TransportDouble()
    result=rewrite("unused","unused","unused",catalog,out,provider=provider,max_candidates=2)
    assert result["calls_attempted"]=={"writer":2,"reviewer":2}
    assert len(result["unprocessed_directions"])==1
    assert result["unique_review_approved"]==2
    assert all(x["status"]=="review_approved_pending_regression" for x in result["records"])
    assert len(list(out.glob("arm-*/overlay.json")))==2
    assert result["evaluation_status"]=="not_evaluated"


@pytest.mark.parametrize("kwargs,status,review_calls",[
    ({"reject":True},"review_rejected",1),({"malformed":True},"rewrite_failed",0),
])
def test_pipeline_failure_retains_record(context,monkeypatch,tmp_path,kwargs,status,review_calls):
    bundle,report,packs,_,_,catalog=context
    monkeypatch.setattr("skill_routing.optimizer.pipeline.load_diagnosis",lambda *args:(bundle,report,packs))
    out=tmp_path/"rejected"
    result=rewrite("unused","unused","unused",catalog,out,provider=TransportDouble(**kwargs),max_candidates=1)
    assert result["records"][0]["status"]==status
    assert result["calls_attempted"]["reviewer"]==review_calls
    assert not list(out.glob("arm-*/overlay.json"))


def test_reconstruct_diagnosis_and_reject_tamper(context,fixture_bundle,monkeypatch,tmp_path):
    bundle,report,packs,_,_,catalog=context
    root,dataset,_=fixture_bundle
    out=tmp_path/"diagnosis"
    out.mkdir()
    def save(name,value):
        (out/name).write_text(json.dumps(value,ensure_ascii=False),encoding="utf-8")
    save("diagnosis.json",report)
    for record in report["records"]:
        cid=record["cluster_id"]
        save(cid+".diagnosis.json",record)
        save(cid+".evidence.json",packs[cid])
    # The public loader must reject the scripted trace; bypass only inside this test.
    with pytest.raises(ValueError,match="live"):
        load_diagnosis(root,out,dataset,catalog)
    monkeypatch.setattr("skill_routing.optimizer.direction.load_bundle",lambda *args:bundle)
    _,loaded,_=load_diagnosis(root,out,dataset,catalog)
    assert loaded==report
    cid=report["records"][0]["cluster_id"]
    bad=copy.deepcopy(packs[cid])
    bad["entries"][0]["text"]="fabricated"
    save(cid+".evidence.json",bad)
    with pytest.raises(ValueError,match="pack_hash"):
        load_diagnosis(root,out,dataset,catalog)
