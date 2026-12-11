"""Rebuild historical evidence and derive bounded intervention directions."""
import re
from pathlib import Path

from skill_routing.diagnosis.bundle import load_bundle, read_json, require
from skill_routing.diagnosis.conflicts import analyze
from skill_routing.diagnosis.evidence import make_pack
from skill_routing.diagnosis.hypotheses import validate_hypotheses
from skill_routing.harness.snapshot import digest


def verify_hash(record,key):
    require(record.get(key)==digest({k:v for k,v in record.items() if k!=key}),key+" mismatch")

def load_diagnosis(root,diagnosis_dir,dataset,catalog):
    if Path(dataset).parent.name!="development":
        raise ValueError("rewrite requires development data")
    bundle=load_bundle(root,dataset,catalog)
    directory=Path(diagnosis_dir)
    report=read_json(directory/"diagnosis.json")
    verify_hash(report,"diagnosis_hash")
    require(report["schema_version"]==1 and report["execution_kind"]=="live_source","live diagnosis required")
    for key in ("environment_hash","candidate_hash","dataset_hash"):
        require(report[key]==bundle["report"][key],"diagnosis provenance mismatch: "+key)
    require(report["source_hashes"]==bundle["source_hashes"],"diagnosis source hashes mismatch")
    analysis=analyze(bundle)
    require(report["analysis"]==analysis,"diagnosis analysis mismatch")
    clusters={c["cluster_id"]:c for c in analysis["clusters"]}
    packs={}
    seen=set()
    for record in report["records"]:
        cid=record["cluster_id"]
        require(re.fullmatch(r"cluster-[0-9]{3,}",cid) and cid in clusters and cid not in seen,"invalid diagnosis cluster")
        seen.add(cid)
        require(read_json(directory/(cid+".diagnosis.json"))==record,"diagnosis record mismatch")
        pack=read_json(directory/(cid+".evidence.json"))
        verify_hash(pack,"pack_hash")
        require(pack["pack_hash"]==record["pack_hash"],"pack reference mismatch")
        rebuilt=make_pack(bundle,clusters[cid],catalog,max_misses=pack["miss_samples"],max_controls=pack["control_samples"])
        require(rebuilt==pack,"evidence reconstruction mismatch")
        if record["status"]=="hypotheses_only":
            require(report["hypothesis_mode"]=="live" and record["causal_validation"]=="pending_intervention","invalid hypothesis provenance")
            validate_hypotheses({"hypotheses":record["hypotheses"]},pack)
        else:
            require(record["status"] in ("pending_live_hypotheses","hypothesis_failed"),"unknown diagnosis status")
        packs[cid]=pack
    require(set(report["unprocessed_clusters"])==set(clusters)-seen,"diagnosis cluster coverage mismatch")
    return bundle,report,packs

def directions(bundle,report,packs):
    """Deterministic planning; no LLM is needed to choose authorized scopes."""
    result=[]
    clusters={c["cluster_id"]:c for c in report["analysis"]["clusters"]}
    for record in report["records"]:
        if record["status"]!="hypotheses_only":
            continue
        cid=record["cluster_id"]
        pack=packs[cid]
        cluster=clusters[cid]
        eligible=[(i,h) for i,h in enumerate(record["hypotheses"]) if h["intervention"]["kind"]=="description_only"]
        if not eligible:
            continue
        allowed=sorted({s for _,h in eligible for s in h["intervention"]["skills"]})
        # Every arm is scoped to actual authorized hypotheses. A joint arm does
        # not assume independent efficacy; single arms are experimental probes.
        scopes=[(s,) for s in allowed]
        if len(allowed)>1:
            scopes.append(tuple(allowed))
        for scope in scopes:
            relevant=[(i,h) for i,h in eligible if set(scope)&set(h["intervention"]["skills"])]
            direction={"cluster_id":cid,"environment_hash":report["environment_hash"],
                "parent_candidate_hash":report["candidate_hash"],"diagnosis_hash":report["diagnosis_hash"],
                "pack_hash":pack["pack_hash"],"authorized_skills":list(scope),
                "arm":"single" if len(scope)==1 else "joint",
                "hypotheses":[{"index":i,"type":h["type"],"direction":h["intervention"]["direction"],
                               "predicted_observation":h["predicted_observation"],"falsification":h["falsification"],
                               "support":h["support"],"original_scope":h["intervention"]["skills"]} for i,h in relevant],
                "target_case_ids":cluster["case_ids"],
                "protected_case_ids":sorted(c["case_id"] for c in bundle["cases"] if c.get("protected")),
                "constraints":["description only","preserve actual capabilities and exclusions","preserve all other metadata and bodies",
                               "prefer replace/merge/delete to append","maximum 600 Unicode code points","no case-specific memorization"],
                "status":"planned_intervention_not_causal_proof"}
            direction["direction_id"]="D-"+digest(direction)
            result.append(direction)
    return result
