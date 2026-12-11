"""Exact two-factor ablation; no separately rewritten text substitutions."""
from skill_routing.diagnosis.bundle import require
from skill_routing.evaluation.regression import index
from skill_routing.harness.snapshot import digest

ARMS=("D00","D10","D01","D11")

def factorial_metadata(parent,joint,skill_a="order-query",skill_b="notification"):
    require(skill_a!=skill_b and set(parent)==set(joint),"invalid factorial skills")
    changed={s for s in parent if parent[s]!=joint[s]}
    require(changed=={skill_a,skill_b},"joint must change exactly both factor skills")
    return {"D00":dict(parent),"D10":{**parent,skill_a:joint[skill_a]},
            "D01":{**parent,skill_b:joint[skill_b]},"D11":dict(joint)}

def factorial_report(reports,metadata,cases,skill_a="order-query",skill_b="notification"):
    require(set(reports)==set(metadata)==set(ARMS),"four arms required")
    require(metadata==factorial_metadata(metadata["D00"],metadata["D11"],skill_a,skill_b),"factor text mismatch")
    control=reports["D00"]
    for arm in ARMS:
        r=reports[arm]
        require(r["candidate_hash"]==digest(metadata[arm]),"factor candidate mismatch")
        require(all(r[k]==control[k] for k in ("environment_hash","dataset_hash","protocol_hash")),"factor environment or protocol mismatch")
        index(r,cases)
    rows=[]
    maps={a:{x["case_id"]:x["correct"] for x in reports[a]["metrics"]["per_case"]} for a in ARMS}
    for c in cases:
        cid=c["case_id"]
        values={a:maps[a][cid] for a in ARMS}
        complete=all(v is not None for v in values.values())
        effect=int(values["D11"])-int(values["D10"])-int(values["D01"])+int(values["D00"]) if complete else None
        rows.append({"case_id":cid,"family_id":c.get("family_id"),"correct":values,"interaction":effect})
    complete=all(x["interaction"] is not None for x in rows)
    scores={a:reports[a]["metrics"]["majority_accuracy"] if complete else None for a in ARMS}
    effects=None
    if complete:
        a,b,c,d=(scores[k] for k in ARMS)
        effects={"a_only":b-a,"b_only":c-a,"joint":d-a,"interaction":d-b-c+a,
                 "a_given_b":d-c,"b_given_a":d-b}
    return {"status":"complete" if complete else "partial","evaluation_kind":"descriptive_factorial_not_causal_proof",
            "factor_a":skill_a,"factor_b":skill_b,"scores":scores,"effects":effects,
            "complete_cases":sum(x["interaction"] is not None for x in rows),"planned_cases":len(rows),
            "per_case":rows,"candidate_hashes":{a:digest(metadata[a]) for a in ARMS},
            "resources":{a:{k:reports[a].get(k) for k in ("model_calls","usage","wall_ms")} for a in ARMS}}
