"""Release audit regression cases. Local scripted transport, never external evidence."""
import json
from hashlib import sha256
from pathlib import Path

import pytest
from test_phase02 import Scripted, call

from skill_routing.acceptance.pipeline import full_execution
from skill_routing.acceptance.verify import verify_full_row
from skill_routing.domain.store import Store
from skill_routing.harness.snapshot import FrozenCatalog, create_snapshot, digest
from skill_routing.registry.catalog import Catalog
from skill_routing.runtime.provider import Config

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("kwargs",[{"timeout":float("nan")},{"timeout":float("inf")},{"max_steps":0},{"max_calls":True},{"model":""}])
def test_direct_config_rejects_invalid_limits(kwargs):
    with pytest.raises(ValueError):
        Config(**kwargs)


def test_frozen_baseline_and_overlay_format():
    cat=Catalog(ROOT/"skills")
    snapshot=create_snapshot(cat,Config(),[{"case_id":"a"}],"fixture")
    for value in (" padded ","two\nlines","bad\x00text"):
        with pytest.raises(ValueError,match="invalid description"):
            FrozenCatalog(snapshot,cat,{"order-query":value})
    snapshot["environment"]["skill_metadata"][0]["description"]="fabricated"
    snapshot["environment_hash"]=digest(snapshot["environment"])
    with pytest.raises(ValueError,match="baseline metadata"):
        FrozenCatalog(snapshot,cat)


def test_full_deterministic_reconstruction_and_rehashed_tamper(tmp_path):
    cat=Catalog(ROOT/"skills")
    cfg=Config()
    store=Store()
    try:
        store.seed()
        before=digest(list(store.db.iterdump()))
        expected=store.aggregate({})
    finally:
        store.close()
    case={"case_id":"a","identity":"viewer","messages":[{"role":"user","content":"count orders"}],"allowed_routes":["order-query"],
          "expected_status":"ROUTED","approvals":[],"e2e":{"expected_db_hash":before,
          "required_tools":[{"tool":"aggregate_orders","arguments":{"filters":{}},"result_hash":digest(expected)}],
          "allowed_mutations":[],"answer_review_required":True}}
    snapshot=create_snapshot(cat,cfg,[case],"fixture")
    class Double(Scripted):
        kind="live"
        def close(self):
            pass
    def factory():
        return Double([[call("read_description",{"name":"order-query"},1)],[call("activate_skill",{"name":"order-query"},2)],
                       [call("aggregate_orders",{"filters":{}},3)],"120 orders"])
    path=tmp_path/"full"
    row=full_execution(factory,cfg,cat,snapshot,{},[case],path,16)["rows"][0]
    assert row["passed"]
    assert verify_full_row(path,row,case,snapshot,cat,cfg,{})==row
    run=path/"runs"/row["run_id"]
    trace=run/"trace.jsonl"
    events=[json.loads(line) for line in trace.read_text().splitlines()]
    next(e for e in events if e.get("tool")=="aggregate_orders")["result"]=[{"count":999}]
    trace.write_text("".join(json.dumps(e,ensure_ascii=False)+"\n" for e in events))
    row["trace_hash"]=sha256(trace.read_bytes()).hexdigest()
    manifest=json.loads((run/"manifest.json").read_text())
    manifest["trace_sha256"]=row["trace_hash"]
    (run/"manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match="deterministic trace"):
        verify_full_row(path,row,case,snapshot,cat,cfg,{})
