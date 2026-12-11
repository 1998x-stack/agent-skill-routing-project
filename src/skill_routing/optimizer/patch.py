"""Atomic in-memory description patches; never write Skill source files."""
from difflib import unified_diff
from hashlib import sha256

import yaml
from jsonschema import Draft202012Validator

from skill_routing.diagnosis.bundle import require
from skill_routing.diagnosis.hypotheses import CITE
from skill_routing.harness.snapshot import FrozenCatalog, digest

PATCH_SCHEMA={"type":"object","additionalProperties":False,"required":["direction_id","parent_candidate_hash","edits"],
              "properties":{"direction_id":{"type":"string"},"parent_candidate_hash":{"type":"string"},
                            "edits":{"type":"array","minItems":1,"maxItems":6,"items":{
                              "type":"object","additionalProperties":False,
                              "required":["skill","old","old_hash","new","rationale","evidence"],
                              "properties":{"skill":{"type":"string"},"old":{"type":"string","minLength":1,"maxLength":600},
                                            "old_hash":{"type":"string"},"new":{"type":"string","minLength":1,"maxLength":600},
                                            "rationale":{"type":"string","minLength":1,"maxLength":1200},
                                            "evidence":{"type":"array","minItems":1,"maxItems":8,"items":CITE}}}}}}

def text_hash(text):
    return sha256(text.encode("utf-8")).hexdigest()

def schema_check(schema,value):
    errors=list(Draft202012Validator(schema).iter_errors(value))
    if errors:
        raise ValueError("schema invalid: "+errors[0].message[:200])

def check_cites(citations,pack):
    entries={e["id"]:e for e in pack["entries"]}
    for c in citations:
        require(c["evidence_id"] in entries and c["quote"] in entries[c["evidence_id"]]["text"],"unverifiable patch/review citation")
    return [entries[c["evidence_id"]] for c in citations]

def apply_patch(patch,direction,pack,parent,snapshot,catalog):
    schema_check(PATCH_SCHEMA,patch)
    require(direction["direction_id"]=="D-"+digest({k:v for k,v in direction.items() if k!="direction_id"}),"direction hash mismatch")
    require(digest({k:v for k,v in pack.items() if k!="pack_hash"})==pack["pack_hash"]==direction["pack_hash"],"pack hash mismatch")
    require(direction["environment_hash"]==snapshot["environment_hash"]==pack["environment_hash"],"environment mismatch")
    require(patch["direction_id"]==direction["direction_id"],"direction mismatch")
    require(digest(parent)==patch["parent_candidate_hash"]==direction["parent_candidate_hash"]==pack["candidate_hash"],"stale parent candidate")
    edits=patch["edits"]
    names=[e["skill"] for e in edits]
    require(len(set(names))==len(names) and set(names)==set(direction["authorized_skills"]),"unauthorized, missing or duplicate edit")
    require(set(parent)==set(catalog.names()),"parent metadata mismatch")
    effective=dict(parent)
    changes=[]
    for e in edits:
        skill=e["skill"]
        old=parent[skill]
        require(e["old"]==old and e["old_hash"]==text_hash(old),"preimage mismatch")
        new=e["new"]
        require(new.strip()==new and new!=old and bool(new) and len(new)<=600,"empty, unchanged or excessive description")
        require(not any(ord(c)<32 or ord(c)==127 for c in new),"control character or multiline description")
        refs=check_cites(e["evidence"],pack)
        require(any(x["kind"] in ("description","capability","tool_schema") and x["source"].get("skill")==skill for x in refs),"missing skill-local evidence")
        # Serialization check is scoped to the metadata value; actual source is untouched.
        metadata={"name":skill,"description":new}
        require(yaml.safe_load(yaml.safe_dump(metadata,allow_unicode=True))==metadata,"YAML roundtrip failed")
        effective[skill]=new
        changes.append({"skill":skill,"before_chars":len(old),"after_chars":len(new),
                        "delta_chars":len(new)-len(old),"old_hash":text_hash(old),"new_hash":text_hash(new),
                        "diff":"\n".join(unified_diff(old.splitlines(),new.splitlines(),fromfile=skill+":before",tofile=skill+":after",lineterm=""))})
    baseline={m["name"]:m["description"] for m in snapshot["environment"]["skill_metadata"]}
    overlay={s:v for s,v in effective.items() if baseline[s]!=v}
    frozen=FrozenCatalog(snapshot,catalog,overlay)
    require(frozen.candidate_hash==digest(effective),"overlay mismatch")
    require(frozen.candidate_hash!=digest(parent),"no effective change")
    for m in catalog.skills.values():
        require(sha256(m.path.read_bytes()).hexdigest()==m.digest,"source file drift")
    return {"candidate_hash":frozen.candidate_hash,"parent_candidate_hash":digest(parent),
            "environment_hash":snapshot["environment_hash"],"direction_id":direction["direction_id"],
            "pack_hash":pack["pack_hash"],"effective_metadata":effective,"overlay":overlay,
            "changes":sorted(changes,key=lambda x:x["skill"]),"patch_hash":digest(patch),
            "status":"mechanically_valid","evaluation_status":"not_evaluated"}
