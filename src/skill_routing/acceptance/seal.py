"""Rebuild search DAG and validation selection before sealing an immutable candidate."""
import re
from pathlib import Path

from skill_routing.diagnosis.bundle import load_bundle, read_json, require
from skill_routing.diagnosis.conflicts import analyze
from skill_routing.diagnosis.evidence import make_pack
from skill_routing.diagnosis.hypotheses import validate_hypotheses
from skill_routing.evaluation.baseline import load_cases
from skill_routing.harness.snapshot import digest, execution_hash
from skill_routing.memory.store import scope
from skill_routing.optimizer.direction import directions, verify_hash
from skill_routing.optimizer.patch import apply_patch
from skill_routing.optimizer.pipeline import write_json
from skill_routing.search.pool import Pool, assess, merge_metadata
from skill_routing.search.proposals import merge_patch
from skill_routing.search.seeds import load_seeds
from skill_routing.validation.semantic import validate_review


def rebuild_selection(folder,bundle,seeds,cases,dataset,validation_dataset,catalog):
    folder=Path(folder)
    result=read_json(folder/"strategy.json")
    dag=read_json(folder/"dag.json")
    verify_hash(dag,"seal_hash")
    require(result["dag"]==dag and result["selection"]["status"]=="validation_eligible","validated improved candidate required")
    root=load_bundle(folder/"root",dataset,catalog)
    rr=root["report"]
    require(root["cases"]==cases and rr["candidate_hash"]==bundle["report"]["candidate_hash"] and scope(root["snapshot"])==scope(bundle["snapshot"]),"search root mismatch")
    metadata={m["name"]:m["description"] for m in root["candidate"]["metadata"]}
    pool=Pool(cases,rr["environment_hash"])
    require(rr["metrics"]["eligible"]==rr["metrics"]["planned"],"root incomplete")
    root_safe=all(not (c.get("protected") and c.get("criticality")=="critical") or row["unanimous_correct"] is True for c,row in zip(cases,rr["metrics"]["per_case"]))
    root_node=pool.add(metadata,(),rr,safe=root_safe,status="root",evidence_ref="root",cost_calls=dag["nodes"][0]["cost_calls"])
    reports={root_node.candidate_hash:rr}
    bundles={root_node.candidate_hash:root}
    by_seed={a["arm"]:a for a in seeds}
    for i,rec in enumerate(result["attempts"],1):
        require(rec["attempt"]==i,"attempt order mismatch")
        path=folder/f"attempt-{i:03d}"
        require(read_json(path/"attempt.json")==rec,"attempt record mismatch")
        if "node" not in rec:
            continue
        parents=rec["parents"]
        require(all(h in pool.nodes for h in parents),"unknown DAG parent")
        op=rec["operation"]
        if op=="verified_seed":
            require(parents==[root_node.candidate_hash] and rec["source_arm"] in by_seed,"seed provenance mismatch")
            candidate=by_seed[rec["source_arm"]]["candidate"]
        elif op=="mutation":
            require(len(parents)==1,"mutation parent mismatch")
            parent=pool.nodes[parents[0]]
            source=bundles[parents[0]]
            analysis=analyze(source)
            require(bool(analysis["clusters"]),"no observed conflict")
            pack=make_pack(source,analysis["clusters"][0],catalog)
            require(read_json(path/"evidence.json")==pack,"mutation evidence mismatch")
            diagnosis=read_json(path/"diagnosis.json")
            require(diagnosis["pack_hash"]==pack["pack_hash"] and diagnosis["status"]=="hypotheses_only","mutation diagnosis mismatch")
            validate_hypotheses({"hypotheses":diagnosis["hypotheses"]},pack)
            dr={"records":[diagnosis],"analysis":analysis,"environment_hash":rr["environment_hash"],"candidate_hash":parent.candidate_hash}
            dr["diagnosis_hash"]=digest(dr)
            plan=directions(source,dr,{pack["cluster_id"]:pack})
            require(bool(plan) and read_json(path/"direction.json")==plan[0],"mutation direction mismatch")
            patch=read_json(path/"patch.json")
            candidate=apply_patch(patch,plan[0],pack,parent.text(),source["snapshot"],catalog)
            review=read_json(path/"review.json")["review"]
            require(validate_review(review,candidate,plan[0],pack)["verdict"]=="approve","mutation review rejected")
            require(read_json(path/"candidate.json")==candidate,"mutation candidate mismatch")
        elif op=="merge":
            require(len(parents)==2,"merge parent mismatch")
            a,b=[pool.nodes[h] for h in parents]
            merged=merge_metadata(root_node.text(),a.text(),b.text())
            require(merged is not None,"merge conflict")
            candidate,patch,direction,pack=merge_patch(root_node,[a,b],merged,root["snapshot"],catalog)
            for name,value in (("candidate",candidate),("patch",patch),("direction",direction),("evidence",pack)):
                require(read_json(path/(name+".json"))==value,"merge artifact mismatch")
            require(validate_review(read_json(path/"review.json")["review"],candidate,direction,pack)["verdict"]=="approve","merge review rejected")
        else:
            raise ValueError("unknown proposal")
        current=load_bundle(path/"replay",dataset,catalog)
        report=current["report"]
        require(current["cases"]==cases and report["candidate_hash"]==candidate["candidate_hash"]==rec["candidate_hash"],"candidate replay identity mismatch")
        safe,status,pair=assess(rr,report,cases,[reports[h] for h in parents])
        require(read_json(path/"pair.json")==pair and rec["pair_hash"]==digest(pair) and rec["status"]==status,"candidate pair mismatch")
        node=pool.add(candidate["effective_metadata"],parents,report,safe=safe,status=status,evidence_ref=f"{path.name}/replay",cost_calls=rec["calls_attempted"])
        require(node.record()==rec["node"],"node reconstruction mismatch")
        reports[node.candidate_hash]=report
        bundles[node.candidate_hash]=current
    champ=pool.champion()
    rebuilt={"root_hash":pool.root,"dev_champion":champ.candidate_hash,"frontier":[n.candidate_hash for n in pool.frontier()],
             "theoretical_union_cases":sorted(pool.union()),"nodes":[n.record() for n in pool.nodes.values()]}
    require(digest(rebuilt)==dag["seal_hash"],"DAG reconstruction mismatch")
    require(champ.candidate_hash!=root_node.candidate_hash and result["selection"]["candidate_hash"]==champ.candidate_hash,"selection mismatch")
    val,vh=load_cases(validation_dataset)
    vr=load_bundle(folder/"validation-root",validation_dataset,catalog)
    vc=load_bundle(folder/"validation-candidate",validation_dataset,catalog)
    require(vr["cases"]==vc["cases"]==val and vr["report"]["dataset_hash"]==vh,"validation scope mismatch")
    require(vr["report"]["candidate_hash"]==root_node.candidate_hash and vc["report"]["candidate_hash"]==champ.candidate_hash,"validation candidate mismatch")
    require(execution_hash(vr["snapshot"])==execution_hash(vc["snapshot"])==execution_hash(root["snapshot"]),"validation execution environment mismatch")
    safe,status,pair=assess(vr["report"],vc["report"],val)
    require(safe and status=="champion_eligible" and read_json(folder/"validation-pair.json")==pair and result["selection"]["pair_hash"]==digest(pair),"validation gate mismatch")
    return root_node.text(),champ.text(),dag["seal_hash"],digest(pair),scope(root["snapshot"]),execution_hash(root["snapshot"])


def seal_candidate(root,diagnosis_dir,rewrite_dir,regression_dir,search_arm,dataset,validation_dataset,catalog,manifest_hash,output):
    require(Path(dataset).parent.name=="development" and Path(validation_dataset).parent.name=="validation","invalid source splits")
    require(bool(re.fullmatch(r"[a-f0-9]{64}",manifest_hash)),"external holdout manifest SHA-256 required")
    bundle,source,_,seeds,cases,dh=load_seeds(root,diagnosis_dir,rewrite_dir,regression_dir,dataset,catalog)
    before,after,dag_hash,val_hash,env,execution=rebuild_selection(search_arm,bundle,seeds,cases,dataset,validation_dataset,catalog)
    _,vh=load_cases(validation_dataset)
    seal={"schema_version":2,"execution_hash":execution,"source_regression_hash":source["regression_hash"],"dag_hash":dag_hash,"validation_pair_hash":val_hash,
          "scope":env,"development_hash":dh,"validation_hash":vh,"holdout_manifest_sha256":manifest_hash,
          "root_hash":digest(before),"candidate_hash":digest(after),"root_metadata":before,"candidate_metadata":after,
          "status":"sealed_before_holdout","deployment_status":"not_promoted"}
    seal["seal_hash"]=digest(seal)
    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    write_json(output,seal)
    return seal
