"""Import only reconstructed development evidence; pending human review."""
from pathlib import Path

from skill_routing.diagnosis.bundle import load_bundle, read_json, require
from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.regression import gate, pair_reports
from skill_routing.evaluation.reviewed import load_reviewed
from skill_routing.harness.snapshot import digest
from skill_routing.memory.store import scope
from skill_routing.optimizer.direction import load_diagnosis, verify_hash


def import_experience(store,root,diagnosis_dir,rewrite_dir,regression_dir,dataset,catalog):
    require(Path(dataset).parent.name=="development","development experience only")
    bundle,diagnosis,packs=load_diagnosis(root,diagnosis_dir,dataset,catalog)
    _,rewrite,_,accepted,_,_=load_reviewed(root,diagnosis_dir,rewrite_dir,dataset,catalog)
    folder=Path(regression_dir)
    report=read_json(folder/"regression.json")
    verify_hash(report,"regression_hash")
    require(report["mode"]=="live" and report["execution_kind"]=="live_source" and report["source_rewrite_hash"]==rewrite["rewrite_hash"],"live regression provenance required")
    require(report["dataset_hash"]==diagnosis["dataset_hash"] and report["control_hash"]==diagnosis["candidate_hash"],"regression identity mismatch")
    all_cases,_=load_cases(dataset)
    env=scope(bundle["snapshot"])
    records=[]
    for rec in diagnosis["records"]:
        if rec["status"]!="hypotheses_only":
            continue
        pack=packs[rec["cluster_id"]]
        conflict=[pack[k] for k in ("expected","actual","boundary_hint")]
        for i,h in enumerate(rec["hypotheses"]):
            skills=sorted(h["intervention"]["skills"])
            if not skills:
                continue
            records.append({"kind":"diagnosis","scope":env,"conflict":conflict,"skills":skills,
                            "claim":h["claim"],"intervention":h["intervention"]["direction"],"outcome":"hypothesis_only",
                            "source":{"artifact_hash":diagnosis["diagnosis_hash"],"evidence_hash":pack["pack_hash"],
                                      "cluster_id":rec["cluster_id"],"hypothesis_index":i,"confidence":h["confidence"],
                                      "limitations":h["limitations"],"falsification":h["falsification"],"support":h["support"],
                                      "counterevidence":h["counterevidence"]},
                            "counterexamples":[c["evidence_id"] for c in h["counterevidence"]],"supersedes":None})
    by_arm={a["arm"]:a for a in accepted}
    seen=set()
    for rec in report["records"]:
        arm=rec["arm"]
        require(arm in by_arm and arm not in seen,"invalid regression arm")
        seen.add(arm)
        require(read_json(folder/arm/"record.json")==rec,"regression record mismatch")
        a=by_arm[arm]
        require(rec["candidate_hash"]==a["candidate"]["candidate_hash"] and rec["target_case_ids"]==sorted(a["direction"]["target_case_ids"]),"arm identity mismatch")
        stage="full" if "full_gate" in rec else "small" if "small_gate" in rec else None
        if stage is None:
            continue
        before=load_bundle(folder/"full-control" if stage=="full" else folder/arm/"small-control",dataset,catalog)
        after=load_bundle(folder/arm/(stage+"-candidate"),dataset,catalog)
        require(before["cases"]==after["cases"] and before["report"]["candidate_hash"]==report["control_hash"] and after["report"]["candidate_hash"]==rec["candidate_hash"],"paired source mismatch")
        require(scope(before["snapshot"])==scope(after["snapshot"])==env,"experience scope mismatch")
        if stage=="full":
            require(before["report"]["environment_hash"]==report["environment_hash"],"full environment mismatch")
            require(before["cases"]==all_cases,"full scope mismatch")
        else:
            expected=[c for c in all_cases if c["case_id"] in rec["target_case_ids"] or c.get("protected")]
            require(before["cases"]==expected and [c["case_id"] for c in expected]==rec["small_case_ids"],"small scope mismatch")
        pair=pair_reports(before["report"],after["report"],before["cases"],rec["target_case_ids"])
        require(read_json(folder/arm/(stage+"-pair.json"))==pair and gate(pair,stage)==rec[stage+"_gate"],"pair reconstruction mismatch")
        if stage=="full":
            require(digest(pair)==rec["full_pair_hash"],"full pair hash mismatch")
        if not pair["complete"]:
            continue
        pack=packs[a["direction"]["cluster_id"]]
        conflict=[pack[k] for k in ("expected","actual","boundary_hint")]
        status=gate(pair,stage)["status"]
        outcome="rejected_protection" if status=="rejected_protection" else "observed_gain" if pair["majority_delta"]>0 else "observed_regression" if pair["majority_delta"]<0 else "observed_no_gain"
        # Do not treat a small-screen gain as full experimental improvement.
        if stage=="small" and outcome=="observed_gain":
            continue
        records.append({"kind":"optimization","scope":env,"conflict":conflict,"skills":a["direction"]["authorized_skills"],
                        "claim":f"{stage} paired observation: {status}; net majority delta {pair['majority_delta']:.6f}",
                        "intervention":" | ".join(e["skill"]+": "+e["new"] for e in a["patch"]["edits"])[:1200],
                        "outcome":outcome,"source":{"artifact_hash":report["regression_hash"],"evidence_hash":digest(pair),
                            "candidate_hash":rec["candidate_hash"],"parent_hash":report["control_hash"],"stage":stage,
                            "pack_hash":pack["pack_hash"],"patch_hash":a["candidate"]["patch_hash"],
                            "before_report_hash":before["source_hashes"]["report.json"],"after_report_hash":after["source_hashes"]["report.json"]},
                        "counterexamples":sorted({x["case_id"] for x in pair["per_case"] if x["transition"]=="regression"}|set(pair["critical_failures"])),
                        "supersedes":None})
    # Verify all source evidence before writing any records.
    require(set(report["unprocessed_arms"])==set(by_arm)-seen,"regression coverage mismatch")
    ids=[store.insert(r) for r in records]
    return {"status":"imported_pending_review","memory_ids":sorted(set(ids)),"source_regression_hash":report["regression_hash"]}
