"""Reconstruct historical Phase 05 passing full reports, never inherit their scores."""
import re
from pathlib import Path

from skill_routing.diagnosis.bundle import load_bundle, read_json, require
from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.regression import gate, pair_reports
from skill_routing.evaluation.reviewed import load_reviewed
from skill_routing.harness.snapshot import digest
from skill_routing.optimizer.direction import verify_hash


def load_seeds(root,diagnosis_dir,rewrite_dir,regression_dir,dataset,catalog):
    bundle,rewrite,control,accepted,_,_=load_reviewed(root,diagnosis_dir,rewrite_dir,dataset,catalog)
    folder=Path(regression_dir)
    report=read_json(folder/"regression.json")
    verify_hash(report,"regression_hash")
    require(report["schema_version"]==1 and report["mode"]=="live" and report["execution_kind"]=="live_source","live regression required")
    require(report["source_rewrite_hash"]==rewrite["rewrite_hash"] and report["control_hash"]==rewrite["parent_candidate_hash"],"regression source mismatch")
    cases,dh=load_cases(dataset)
    require(dh==report["dataset_hash"]==rewrite["dataset_hash"],"dataset mismatch")
    by_arm={a["arm"]:a for a in accepted}
    seen=set()
    seeds=[]
    full=None
    for rec in report["records"]:
        arm=rec["arm"]
        require(re.fullmatch(r"arm-[0-9]{3}",arm) and arm in by_arm and arm not in seen,"invalid regression arm")
        seen.add(arm)
        require(read_json(folder/arm/"record.json")==rec,"regression record mismatch")
        if rec["status"] not in ("champion_eligible","safe_nonchampion"):
            continue
        a=by_arm[arm]
        require(rec["candidate_hash"]==a["candidate"]["candidate_hash"] and rec["target_case_ids"]==sorted(a["direction"]["target_case_ids"]),"regression target mismatch")
        targets=rec["target_case_ids"]
        expected=[c for c in cases if c["case_id"] in targets or c.get("protected")]
        require(rec["small_case_ids"]==[c["case_id"] for c in expected],"protected selection mismatch")
        small_control=load_bundle(folder/arm/"small-control",dataset,catalog)
        small_candidate=load_bundle(folder/arm/"small-candidate",dataset,catalog)
        require(small_control["cases"]==small_candidate["cases"]==expected,"small case mismatch")
        require(small_control["report"]["candidate_hash"]==report["control_hash"] and small_candidate["report"]["candidate_hash"]==rec["candidate_hash"],"small identity mismatch")
        small_pair=pair_reports(small_control["report"],small_candidate["report"],expected,targets)
        require(read_json(folder/arm/"small-pair.json")==small_pair and gate(small_pair,"small")==rec["small_gate"] and rec["small_gate"]["status"]=="small_pass","small gate mismatch")
        if full is None:
            full=load_bundle(folder/"full-control",dataset,catalog)
        cand=load_bundle(folder/arm/"full-candidate",dataset,catalog)
        require(full["cases"]==cand["cases"]==cases,"full case scope mismatch")
        require(full["report"]["environment_hash"]==report["environment_hash"] and full["report"]["candidate_hash"]==report["control_hash"] and cand["report"]["candidate_hash"]==rec["candidate_hash"],"full identity mismatch")
        pair=pair_reports(full["report"],cand["report"],cases,targets)
        require(read_json(folder/arm/"full-pair.json")==pair and digest(pair)==rec["full_pair_hash"] and gate(pair,"full")==rec["full_gate"] and rec["status"]==rec["full_gate"]["status"],"full gate mismatch")
        seeds.append(a)
    require(set(report["unprocessed_arms"])==set(by_arm)-seen,"regression coverage mismatch")
    return bundle,report,control,seeds,cases,dh
