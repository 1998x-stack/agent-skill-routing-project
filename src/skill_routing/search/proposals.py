"""Mutate from observed misses; merge compatible safe parents with fresh review."""
from skill_routing.diagnosis.bundle import require
from skill_routing.diagnosis.conflicts import analyze
from skill_routing.diagnosis.evidence import RULES, make_pack
from skill_routing.diagnosis.hypotheses import generate
from skill_routing.domain.store import canonical
from skill_routing.harness.snapshot import digest
from skill_routing.optimizer.direction import directions
from skill_routing.optimizer.patch import apply_patch, text_hash
from skill_routing.optimizer.pipeline import write_json
from skill_routing.optimizer.rewriter import rewrite_candidate
from skill_routing.trajectory.recorder import redact
from skill_routing.validation.semantic import review_candidate


def mutate(provider,bundle,parent,catalog,folder,*,memory_lookup=None):
    analysis=analyze(bundle)
    if not analysis["clusters"]:
        return None,"no_observed_miss"
    cluster=analysis["clusters"][0]
    pack=make_pack(bundle,cluster,catalog)
    write_json(folder/"evidence.json",pack)
    advisory=None
    if memory_lookup is not None:
        skills=sorted({e['source']['skill'] for e in pack['entries'] if e['kind']=='description'})
        advisory,audit=memory_lookup('diagnosis',bundle,pack,skills)
        write_json(folder/'memory-diagnosis.json',audit)
    diagnosis=generate(provider,pack,memory=advisory)
    require(redact(diagnosis)==diagnosis,"diagnosis redaction failed")
    write_json(folder/"diagnosis.json",diagnosis)
    report={"records":[diagnosis],"analysis":analysis,
            "environment_hash":bundle["report"]["environment_hash"],
            "candidate_hash":parent.candidate_hash}
    report["diagnosis_hash"]=digest(report)
    plan=directions(bundle,report,{pack["cluster_id"]:pack})
    if not plan:
        return None,"no_description_intervention"
    # Prefer one narrow edit; ties follow deterministic direction order.
    direction=plan[0]
    write_json(folder/"direction.json",direction)
    advisory=None
    if memory_lookup is not None:
        advisory,audit=memory_lookup('optimization',bundle,pack,direction['authorized_skills'])
        write_json(folder/'memory-optimization.json',audit)
    patch,candidate,writer=rewrite_candidate(provider,direction,pack,parent.text(),bundle["snapshot"],catalog,memory=advisory)
    write_json(folder/"patch.json",patch)
    write_json(folder/"candidate.json",candidate)
    review,provenance=review_candidate(provider,candidate,patch,direction,pack)
    write_json(folder/"review.json",{"review":review,"writer":writer,"reviewer":provenance})
    if review["verdict"]!="approve":
        return None,"review_rejected"
    return candidate["effective_metadata"],"reviewed"


def merge_patch(root,parents,metadata,snapshot,catalog):
    """Mechanical patch from common ancestor; evidence is capability, not causal diagnosis."""
    before=root.text()
    changed=sorted(s for s in before if before[s]!=metadata[s])
    require(bool(changed),"empty merge")
    entries=[]
    def add(kind,source,value):
        text=value if isinstance(value,str) else canonical(value)
        quote=text[:1600]
        entry={"id":"E-"+digest([kind,source,quote])[:20],"kind":kind,"source":source,"text":quote,
               "source_text_hash":digest(text),"truncated":len(text)>len(quote)}
        entries.append(entry)
        return entry
    edits=[]
    for s in changed:
        desc=add("description",{"skill":s,"candidate_hash":root.candidate_hash},before[s])
        add("capability",{"skill":s,"file_hash":catalog.skills[s].digest},catalog.activate(s))
        for tool in snapshot["environment"]["business_tools"][s]:
            add("tool_schema",{"skill":s,"name":tool["function"]["name"]},tool)
        contributors=[p.candidate_hash for p in parents if p.text()[s]==metadata[s]]
        require(bool(contributors),"merge text lacks parent provenance")
        add("parent_description",{"skill":s,"parents":contributors},metadata[s])
        edits.append({"skill":s,"old":before[s],"old_hash":text_hash(before[s]),"new":metadata[s],
                      "rationale":"Exact compatible text inherited from reviewed and replayed parent(s).",
                      "evidence":[{"evidence_id":desc["id"],"quote":desc["text"][:400]}]})
    for rid,rule in RULES.items():
        add("responsibility_rule",{"rule_id":rid},rule)
    pack={"cluster_id":"merge","environment_hash":snapshot["environment_hash"],"candidate_hash":root.candidate_hash,
          "entries":entries,"parent_ids":[p.candidate_hash for p in parents],
          "coverage_note":"Parent coverage union is a theoretical opportunity, not a new candidate result."}
    pack["pack_hash"]=digest(pack)
    direction={"cluster_id":"merge","environment_hash":snapshot["environment_hash"],"parent_candidate_hash":root.candidate_hash,
               "pack_hash":pack["pack_hash"],"authorized_skills":changed,"parent_ids":pack["parent_ids"],
               "constraints":["exact compatible parent text","review combined responsibilities","no inherited score"],
               "status":"merge_intervention_not_causal_proof"}
    direction["direction_id"]="D-"+digest(direction)
    patch={"direction_id":direction["direction_id"],"parent_candidate_hash":root.candidate_hash,"edits":edits}
    candidate=apply_patch(patch,direction,pack,before,snapshot,catalog)
    require(candidate["effective_metadata"]==metadata,"merge reconstruction mismatch")
    return candidate,patch,direction,pack


def merge(provider,root,parents,metadata,snapshot,catalog,folder):
    candidate,patch,direction,pack=merge_patch(root,parents,metadata,snapshot,catalog)
    for name,value in (("candidate",candidate),("patch",patch),("direction",direction),("evidence",pack)):
        write_json(folder/(name+".json"),value)
    review,provenance=review_candidate(provider,candidate,patch,direction,pack)
    write_json(folder/"review.json",{"review":review,"reviewer":provenance})
    if review["verdict"]!="approve":
        return None,"review_rejected"
    return metadata,"reviewed"
