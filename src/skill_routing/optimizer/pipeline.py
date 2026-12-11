"""Write-once candidate artifacts, bounded generation and separate review."""
import json
from pathlib import Path

from skill_routing.diagnosis.bundle import require
from skill_routing.harness.snapshot import FrozenCatalog, digest
from skill_routing.optimizer.direction import directions, load_diagnosis
from skill_routing.optimizer.rewriter import rewrite_candidate
from skill_routing.validation.semantic import review_candidate


def write_json(path,value):
    with path.open("x",encoding="utf-8") as handle:
        json.dump(value,handle,ensure_ascii=False,indent=2)
        handle.write("\n")

def rewrite(root,diagnosis_dir,dataset,catalog,output,*,provider=None,max_candidates=8):
    require(type(max_candidates) is int and 1<=max_candidates<=32,"max_candidates must be in 1..32")
    if provider is not None:
        require(provider.kind=="live","live provider required")
    bundle,diagnosis,packs=load_diagnosis(root,diagnosis_dir,dataset,catalog)
    plan=directions(bundle,diagnosis,packs)
    parent={m["name"]:m["description"] for m in bundle["candidate"]["metadata"]}
    snapshot=bundle["snapshot"]
    baseline={m["name"]:m["description"] for m in snapshot["environment"]["skill_metadata"]}
    control={s:v for s,v in parent.items() if baseline[s]!=v}
    require(FrozenCatalog(snapshot,catalog,control).candidate_hash==diagnosis["candidate_hash"],"control mismatch")
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/"control.overlay.json",control)
    write_json(output/"directions.json",plan)
    records=[]
    attempts={"writer":0,"reviewer":0}
    approved=set()
    for index,direction in enumerate(plan[:max_candidates],1):
        arm=output/f"arm-{index:03d}"
        arm.mkdir()
        write_json(arm/"direction.json",direction)
        record={"arm":arm.name,"direction_id":direction["direction_id"],"cluster_id":direction["cluster_id"],
                "authorized_skills":direction["authorized_skills"],"status":"pending_live_rewrite"}
        if provider is not None:
            try:
                attempts["writer"]+=1
                patch,candidate,writer=rewrite_candidate(provider,direction,packs[direction["cluster_id"]],parent,snapshot,catalog)
                write_json(arm/"patch.json",patch)
                write_json(arm/"candidate.json",candidate)
                record.update(candidate_hash=candidate["candidate_hash"],writer=writer,status="mechanically_valid")
            except Exception as exc:  # noqa: BLE001 - invalid model output is not a candidate
                record.update(status="rewrite_failed",error_type=type(exc).__name__)
            if record["status"]=="mechanically_valid":
                try:
                    attempts["reviewer"]+=1
                    review,reviewer=review_candidate(provider,candidate,patch,direction,packs[direction["cluster_id"]])
                    write_json(arm/"review.json",review)
                    record.update(reviewer=reviewer,review_hash=digest(review),
                                  status="review_rejected" if review["verdict"]=="reject" else "review_approved_pending_regression")
                    if review["verdict"]=="approve":
                        if candidate["candidate_hash"] in approved:
                            record["status"]="duplicate_reviewed_candidate"
                        else:
                            approved.add(candidate["candidate_hash"])
                            write_json(arm/"overlay.json",candidate["overlay"])
                            record["overlay_path"]=f"{arm.name}/overlay.json"
                except Exception as exc:  # noqa: BLE001 - persist failure without model text
                    record.update(status="review_failed",error_type=type(exc).__name__)
        write_json(arm/"record.json",record)
        records.append(record)
    failures=any(x["status"] in ("rewrite_failed","review_failed") for x in records)
    report={"schema_version":1,"execution_kind":"live_source","rewrite_mode":"live" if provider else "plan_only",
            "environment_hash":diagnosis["environment_hash"],"parent_candidate_hash":diagnosis["candidate_hash"],
            "dataset_hash":diagnosis["dataset_hash"],"diagnosis_hash":diagnosis["diagnosis_hash"],
            "control_overlay_hash":digest(control),"direction_plan_hash":digest(plan),"records":records,
            "unprocessed_directions":[x["direction_id"] for x in plan[max_candidates:]],"calls_attempted":attempts,
            "unique_review_approved":len(approved),"evaluation_status":"not_evaluated",
            "status":"partial" if failures or len(plan)>max_candidates or diagnosis["status"]=="partial" else "complete"}
    report["rewrite_hash"]=digest(report)
    write_json(output/"rewrite.json",report)
    return report
