"""Read historical Phase 02 artifacts without re-freezing the current runtime."""
import json
import re
from hashlib import sha256
from pathlib import Path

from skill_routing.evaluation.baseline import load_cases
from skill_routing.evaluation.replay import EXCLUDED, summarize
from skill_routing.harness.snapshot import digest, load_snapshot


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def file_hash(path):
    return sha256(Path(path).read_bytes()).hexdigest()

def require(condition, message):
    if not condition:
        raise ValueError(message)

def load_bundle(root, dataset, catalog, *, allow_fixture=False):
    root=Path(root).resolve()
    report=read_json(root/"report.json")
    snapshot=load_snapshot(root/"snapshot.json")
    candidate=read_json(root/"candidate.json")
    env=snapshot["environment"]
    kind=report.get("execution_kind")
    require(kind=="live" or (allow_fixture and kind=="scripted-test"),"live replay report required")
    require(report.get("schema_version")==2 and report.get("mode")=="first-route","Phase 02 first-route report required")
    require(report["environment_hash"]==snapshot["environment_hash"],"environment mismatch")
    metadata=candidate["metadata"]
    descriptions={m["name"]:m["description"] for m in metadata}
    require(len(descriptions)==len(metadata) and set(descriptions)==set(catalog.names()),"candidate catalog mismatch")
    require(all(isinstance(v,str) and v.strip() and len(v)<=600 for v in descriptions.values()),"invalid candidate descriptions")
    require(digest(descriptions)==candidate["candidate_hash"]==report["candidate_hash"],"candidate hash mismatch")
    require(catalog.fingerprint()==env["baseline_catalog_hash"],"baseline skill catalog drift")
    require(env["skill_metadata"]==[catalog.read(n) for n in catalog.names()],"snapshot baseline metadata mismatch")
    for n in catalog.names():
        require(file_hash(catalog.skills[n].path)==env["skill_file_hashes"][n],"skill file drift: "+n)
    all_cases,dh=load_cases(dataset)
    require(dh==env["dataset_hash"]==report["dataset_hash"],"dataset hash mismatch")
    by_id={c["case_id"]:c for c in all_cases}
    ids=env["case_ids"]
    require(len(set(ids))==len(ids) and set(ids)<=set(by_id),"invalid case selection")
    cases=[by_id[i] for i in ids]
    require(digest(cases)==env["selection_hash"],"selected cases drift")
    protocol=report["protocol"]
    repeat=protocol["repeat"]
    require(type(repeat) is int and repeat>0 and repeat==env["repeat"],"repeat mismatch")
    require(digest(protocol)==report["protocol_hash"],"protocol hash mismatch")
    quotas={(c,i):q for c,i,q in protocol["quotas"]}
    expected={(c,i) for c in ids for i in range(repeat)}
    require(set(quotas)==expected and len(quotas)==len(protocol["quotas"]),"invalid quota plan")
    observations=report["observations"]
    require(summarize(cases,observations,repeat)==report["metrics"],"report metrics mismatch")
    traces={}
    seen=set()
    for o in observations:
        key=(o["case_id"],o["repeat_index"])
        for k in ("environment_hash","candidate_hash","protocol_hash"):
            require(o[k]==report[k],"observation hash mismatch: "+k)
        require(o["call_quota"]==quotas[key] and 0<=o["model_calls"]<=quotas[key],"call quota mismatch")
        if o["route_status"]=="UNSTARTED":
            require(not quotas[key] and not o.get("run_id") and o["first_route"] is None,"invalid unstarted observation")
            continue
        rid=o["run_id"]
        require(isinstance(rid,str) and re.fullmatch(r"[a-f0-9]{32}",rid) and rid not in seen,"invalid or duplicate run ID")
        seen.add(rid)
        folder=root/"runs"/rid
        require(folder.resolve().is_relative_to(root/"runs"),"trace path escapes bundle")
        manifest=read_json(folder/"manifest.json")
        trace=folder/"trace.jsonl"
        require(file_hash(trace)==manifest["trace_sha256"]==o["trace_sha256"],"trace hash mismatch: "+rid)
        require(manifest["run_id"]==rid and manifest["mode"]=="first-route","manifest identity mismatch")
        require(manifest.get("execution_kind") in (("live","live-attempt") if kind=="live" else ("scripted-test",)),"execution kind mismatch")
        for k in ("status","route_status","first_route","model_calls"):
            require(manifest[k]==o[k],"manifest mismatch: "+k)
        for k in ("case_id","repeat_index","environment_hash","candidate_hash","protocol_hash","call_quota"):
            require(manifest["context"][k]==o[k],"manifest context mismatch: "+k)
        rows=[json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines() if line]
        require(bool(rows) and all(row["seq"]==i and row["run_id"]==rid for i,row in enumerate(rows)),"invalid trace sequence")
        if o["route_status"] not in EXCLUDED:
            require(rows[0]["event"]=="start" and rows[-1]["event"]=="terminal","missing trace boundaries")
            require(rows[0]["context"]==manifest["context"],"trace context mismatch")
            require(rows[0]["identity"]==by_id[key[0]]["identity"],"trace identity mismatch")
            require(rows[0]["messages"][1:]==by_id[key[0]]["messages"],"trace request mismatch")
            system=env["system_template"].format(clock=env["clock"],names=", ".join(env["identity_visibility"][by_id[key[0]]["identity"]]))
            require(rows[0]["messages"][0]=={"role":"system","content":system},"trace system mismatch")
            require(rows[0]["config"]==env["model_config"] and rows[0]["catalog_hash"]==candidate["candidate_hash"],"trace configuration mismatch")
            require(sum(e["event"]=="model_request" for e in rows)==o["model_calls"],"trace model call count mismatch")
            require(not any(e["event"]=="tool_result" and e["tool"] not in ("list_skills","search_skills","read_description") for e in rows),"business or activation result in first-route trace")
            for k in ("status","route_status","first_route"):
                require(rows[-1][k]==o[k],"trace terminal mismatch: "+k)
            routes=[e["skill"] for e in rows if e["event"]=="first_route"]
            require(routes==([o["first_route"]] if o["route_status"]=="ROUTED" else []),"trace activation mismatch")
            if routes:
                require(routes[0] in env["identity_visibility"][by_id[key[0]]["identity"]],"invisible actual route")
                require(any(e["event"]=="replay_stop" and e["skill"]==routes[0] for e in rows),"missing replay stop")
        traces[rid]=rows
    return {"report":report,"snapshot":snapshot,"candidate":candidate,"cases":cases,"traces":traces,
            "source_hashes":{name:file_hash(root/name) for name in ("report.json","snapshot.json","candidate.json")},
            "execution_kind":kind}
