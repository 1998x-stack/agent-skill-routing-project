"""Reconstruct Phase 04 candidates before regression; no trust in status labels alone."""
import re
from pathlib import Path

from skill_routing.diagnosis.bundle import read_json, require
from skill_routing.harness.snapshot import digest
from skill_routing.optimizer.direction import directions, load_diagnosis, verify_hash
from skill_routing.optimizer.patch import apply_patch
from skill_routing.validation.semantic import validate_review


def load_reviewed(root,diagnosis_dir,rewrite_dir,dataset,catalog):
    bundle,diagnosis,packs=load_diagnosis(root,diagnosis_dir,dataset,catalog)
    directory=Path(rewrite_dir)
    report=read_json(directory/"rewrite.json")
    verify_hash(report,"rewrite_hash")
    require(report["schema_version"]==1 and report["execution_kind"]=="live_source" and report["rewrite_mode"]=="live","live rewrite required")
    for k in ("environment_hash","dataset_hash","diagnosis_hash"):
        require(report[k]==diagnosis[k],"rewrite provenance mismatch: "+k)
    require(report["parent_candidate_hash"]==diagnosis["candidate_hash"],"parent mismatch")
    plan=directions(bundle,diagnosis,packs)
    require(read_json(directory/"directions.json")==plan and digest(plan)==report["direction_plan_hash"],"direction plan mismatch")
    parent={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    snapshot=bundle["snapshot"]
    baseline={m["name"]:m["description"] for m in snapshot["environment"]["skill_metadata"]}
    control={s:v for s,v in parent.items() if baseline[s]!=v}
    require(read_json(directory/"control.overlay.json")==control and digest(control)==report["control_overlay_hash"],"control overlay mismatch")
    by_id={d["direction_id"]:d for d in plan}
    seen=set()
    seen_arms=set()
    accepted=[]
    for record in report["records"]:
        arm=record["arm"]
        did=record["direction_id"]
        require(re.fullmatch(r"arm-[0-9]{3}",arm) and did in by_id and did not in seen and arm not in seen_arms,"invalid arm or direction")
        seen.add(did)
        seen_arms.add(arm)
        folder=directory/arm
        require(read_json(folder/"record.json")==record and read_json(folder/"direction.json")==by_id[did],"arm record mismatch")
        if record["status"]!="review_approved_pending_regression":
            continue
        d=by_id[did]
        require(record["cluster_id"]==d["cluster_id"] and record["authorized_skills"]==d["authorized_skills"],"arm scope mismatch")
        pack=packs[d["cluster_id"]]
        patch=read_json(folder/"patch.json")
        candidate=apply_patch(patch,d,pack,parent,snapshot,catalog)
        require(read_json(folder/"candidate.json")==candidate and record["candidate_hash"]==candidate["candidate_hash"],"candidate reconstruction mismatch")
        review=read_json(folder/"review.json")
        require(digest(review)==record["review_hash"],"review hash mismatch")
        require(validate_review(review,candidate,d,pack)["verdict"]=="approve","review not approved")
        require(record["overlay_path"]==arm+"/overlay.json" and read_json(folder/"overlay.json")==candidate["overlay"],"overlay mismatch")
        accepted.append({"arm":arm,"direction":d,"candidate":candidate,"patch":patch,"review":review,"record":record})
    require(set(report["unprocessed_directions"])==set(by_id)-seen,"rewrite coverage mismatch")
    require(len(accepted)==report["unique_review_approved"] and len({a["candidate"]["candidate_hash"] for a in accepted})==len(accepted),"duplicate or missing approved candidate")
    return bundle,report,control,accepted,packs,plan
