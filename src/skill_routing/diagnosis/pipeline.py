"""Write-once diagnosis artifacts; optionally request live competing hypotheses."""
import json
from pathlib import Path

from skill_routing.diagnosis.bundle import load_bundle
from skill_routing.diagnosis.conflicts import analyze
from skill_routing.diagnosis.evidence import make_pack
from skill_routing.diagnosis.hypotheses import generate
from skill_routing.harness.snapshot import digest
from skill_routing.trajectory.recorder import redact


def diagnose(root,dataset,catalog,output,*,provider=None,max_clusters=8,max_misses=3,max_controls=2):
    if not 1<=max_clusters<=32:
        raise ValueError("max_clusters must be in 1..32")
    # Only the development dataset is accepted by the public optimization pipeline.
    if Path(dataset).parent.name!="development":
        raise ValueError("diagnosis requires development data, never validation or holdout")
    bundle=load_bundle(root,dataset,catalog)
    if provider is not None and provider.kind!="live":
        raise ValueError("live provider required")
    analysis=analyze(bundle)
    packs=[make_pack(bundle,c,catalog,max_misses=max_misses,max_controls=max_controls)
           for c in analysis["clusters"][:max_clusters]]
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    records=[]
    for pack in packs:
        # Persist the exact pack; source bundle already contains redacted traces.
        path=output/(pack["cluster_id"]+".evidence.json")
        path.write_text(json.dumps(pack,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        if provider is None:
            record={"cluster_id":pack["cluster_id"],"pack_hash":pack["pack_hash"],"status":"pending_live_hypotheses"}
        else:
            try:
                record=generate(provider,pack)
                # A secret in a provider response must not be written or accepted as a hypothesis.
                if redact(record)!=record:
                    raise ValueError("response failed redaction check")
            except Exception as exc:  # noqa: BLE001 - persist failure without leaking response contents
                record={"cluster_id":pack["cluster_id"],"pack_hash":pack["pack_hash"],
                        "status":"hypothesis_failed","error_type":type(exc).__name__}
        records.append(record)
        (output/(pack["cluster_id"]+".diagnosis.json")).write_text(json.dumps(record,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    report={"schema_version":1,"execution_kind":"live_source","hypothesis_mode":"live" if provider else "offline",
            "environment_hash":bundle["report"]["environment_hash"],"candidate_hash":bundle["report"]["candidate_hash"],
            "dataset_hash":bundle["report"]["dataset_hash"],"source_hashes":bundle["source_hashes"],
            "analysis":analysis,"records":records,"unprocessed_clusters":[c["cluster_id"] for c in analysis["clusters"][max_clusters:]],
            "hypothesis_calls_attempted":len(packs) if provider else 0,
            "status":"partial" if analysis["status"]=="partial" or len(packs)<len(analysis["clusters"]) or any(r["status"]=="hypothesis_failed" for r in records) else "complete",
            "causal_validation":"pending_intervention"}
    report["diagnosis_hash"]=digest(report)
    (output/"diagnosis.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report
