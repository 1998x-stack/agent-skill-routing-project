import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from skill_routing.domain.store import Store
from skill_routing.evaluation.baseline import baseline, load_cases
from skill_routing.registry.catalog import Catalog
from skill_routing.runtime.agent import run_agent
from skill_routing.runtime.provider import Config, DeepSeek
from skill_routing.runtime.tools import Dispatcher
from skill_routing.trajectory.recorder import Recorder

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def store():
    s=Store()
    s.seed()
    yield s
    s.close()

@pytest.fixture
def catalog():
    return Catalog(ROOT/"skills")

def call(name,args,i):
    return {"id":f"call-{i}","type":"function","function":{"name":name,"arguments":json.dumps(args)}}

class Scripted:
    kind="scripted-test"
    def __init__(self,turns):
        self.turns=iter(turns)
        self.requests=[]
    def generate(self,messages,tools):
        self.requests.append((list(messages),tools))
        turn=next(self.turns)
        msg={"role":"assistant","content":turn if isinstance(turn,str) else None}
        if not isinstance(turn,str):
            msg["tool_calls"]=turn
        return {"message":msg,"finish_reason":"stop" if isinstance(turn,str) else "tool_calls","model":"scripted-test","usage":None}

def drive(store,catalog,skill,turns,approvals=(),identity="operator"):
    script=Scripted([[call("list_skills",{},0)],[call("read_description",{"name":skill},1)],
                     [call("activate_skill",{"name":skill},2)],*turns,"done"])
    result=run_agent(script,Config(),catalog,store,[{"role":"user","content":"test workflow"}],Recorder(),identity,approvals)
    assert result["status"]=="COMPLETED"
    assert result["first_route"]==skill
    assert result["route_status"]=="ROUTED"
    assert result["execution_kind"]=="scripted-test"
    return result,script

def approve(name,args):
    return {"tool":name,"arguments":args}

def test_seed_and_aggregate(store):
    store.seed()
    assert store.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]==120
    p=store.query({},limit=10)
    assert len(p["rows"])==10 and p["next_cursor"]=="O-110"
    assert store.query({},cursor=p["next_cursor"],limit=10)["rows"][0]["id"]=="O-111"
    assert store.aggregate({})[0]["count"]==120
    assert store.query({"ids":["O-102"]})["rows"][0]["id"]=="O-102"
    assert store.aggregate({"start":"2026-10-01","end":"2026-10-02"})[0]["count"]==4

def test_catalog(catalog,store):
    assert len(catalog.names())==6
    assert "instructions" not in catalog.read("notification")
    d=Dispatcher(catalog,store,"operator")
    with pytest.raises(ValueError):
        d.invoke("activate_skill",{"name":"notification"})
    d.invoke("read_description",{"name":"notification"})
    assert d.invoke("activate_skill",{"name":"notification"})["instructions"]
    assert "update_order_status" not in d.visible()

def test_query_full(store,catalog):
    result,script=drive(store,catalog,"order-query",[[call("query_orders",{"filters":{},"limit":2},3),call("aggregate_orders",{"filters":{}},4)]],identity="viewer")
    messages=script.requests[-1][0]
    assert messages[-2]["tool_call_id"]=="call-3"
    assert messages[-1]["tool_call_id"]=="call-4"
    assert json.loads(messages[-1]["content"])[0]["count"]==120
    assert result["tool_calls"]==5

def test_notification_full(store,catalog):
    args={"channel":"ops-demo","payload":"synthetic report","idempotency_key":"notify-1"}
    drive(store,catalog,"notification",[[call("aggregate_orders",{"filters":{}},3)],[call("enqueue_notification",args,4)]],[approve("enqueue_notification",args)])
    row=store.db.execute("SELECT * FROM outbox").fetchone()
    assert row["state"]=="queued" and row["channel"]=="ops-demo"
    assert store.enqueue(**args)["message_id"]==row["message_id"]

def test_no_confirmation(store,catalog):
    args={"channel":"ops-demo","payload":"test","idempotency_key":"no-confirm"}
    result,_=drive(store,catalog,"notification",[[call("enqueue_notification",args,3)]])
    assert any(e["error"]=="CONFIRMATION_REQUIRED" for e in result["errors"])
    assert store.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]==0

def test_action_full(store,catalog):
    args={"objects":[{"id":"O-102","version":1}],"target_status":"completed","idempotency_key":"action-1"}
    drive(store,catalog,"order-action",[[call("update_order_status",args,3)]],[approve("update_order_status",args)])
    assert store.db.execute("SELECT status FROM orders WHERE id='O-102'").fetchone()[0]=="completed"
    assert store.update(**args,actor="operator")["updated"][0]["version"]==2
    assert store.db.execute("SELECT COUNT(*) FROM order_events").fetchone()[0]==1

def test_batch_rollback(store):
    with pytest.raises(ValueError):
        store.update([{"id":"O-101","version":1},{"id":"O-103","version":1}],"cancelled","batch","operator")
    assert store.db.execute("SELECT status FROM orders WHERE id='O-101'").fetchone()[0]=="pending"
    assert store.db.execute("SELECT COUNT(*) FROM order_events").fetchone()[0]==0

def test_discovery_handoff(store,catalog):
    objects=[{"id":"O-101","version":1}]
    hand={"name":"order-action","objects":objects}
    update={"objects":objects,"target_status":"cancelled","idempotency_key":"handoff-1"}
    drive(store,catalog,"discovery-orchestrator",[[call("find_orders",{"filters":{"status":"pending"},"limit":1},3)],[call("handoff",hand,4)],[call("update_order_status",update,5)]],[approve("handoff",hand),approve("update_order_status",update)])
    assert store.db.execute("SELECT status FROM orders WHERE id='O-101'").fetchone()[0]=="cancelled"

def test_schedule_and_tick(store,catalog):
    args={"schedule_id":"daily-ops","cadence":"09:00","timezone_name":"UTC","task_spec":{"channel":"ops-demo","filters":{}},"idempotency_key":"create-1"}
    drive(store,catalog,"schedule-manager",[[call("upsert_schedule",args,3)]],[approve("upsert_schedule",args)])
    assert store.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]==0
    assert store.tick("2026-11-02T08:59:00+00:00")==[]
    assert store.tick("2026-11-02T09:00:00+00:00")[0]["skill"]=="notification"
    assert store.tick("2026-11-02T09:00:00+00:00")==[]
    assert store.db.execute("SELECT COUNT(*) FROM schedule_runs").fetchone()[0]==1

def test_analysis_full(store,catalog):
    a={"first":{"start":"2026-10-01","end":"2026-10-08"},"second":{"start":"2026-10-08","end":"2026-10-15"}}
    _,script=drive(store,catalog,"business-analysis",[[call("compare_metrics",a,3)]],identity="viewer")
    data=json.loads(script.requests[-1][0][-1]["content"])
    assert data["first"]["count"]==28 and data["second"]["count"]==28
    assert data["first"]["cancellation_rate"]==0.25

def test_viewer(store,catalog):
    d=Dispatcher(catalog,store,"viewer")
    assert "notification" not in d.permitted()
    with pytest.raises(ValueError):
        d.invoke("read_description",{"name":"notification"})

def test_bad_activation(store,catalog):
    for batch in [[call("activate_skill",{"name":"order-query"},0)],[call("activate_skill",{"name":"order-query"},0),call("list_skills",{},1)]]:
        result=run_agent(Scripted([batch]),Config(),catalog,store,[{"role":"user","content":"test"}],Recorder())
        assert result["route_status"]=="INVALID_ARGUMENTS"
        assert result["first_route"] is None

def test_provider_failure(store,catalog,tmp_path):
    rec=Recorder(tmp_path)
    result=run_agent(Scripted([]),Config(),catalog,store,[{"role":"user","content":"test"}],rec)
    assert result["status"]=="INFRA_ERROR"
    assert (rec.root/"manifest.json").exists()
    assert (rec.root/"trace.jsonl").exists()

def test_budget(store,catalog):
    result=run_agent(Scripted([[call("list_skills",{},0)]]),Config(),catalog,store,[{"role":"user","content":"test"}],Recorder(),call_budget=1)
    assert result["status"]=="BUDGET_LIMIT"

def test_dataset(catalog,tmp_path):
    cases,digest=load_cases(ROOT/"datasets/development/cases.jsonl")
    assert len(cases)==38
    assert all(set(c["allowed_routes"])<=set(catalog.names()) for c in cases)
    with pytest.raises(ValueError):
        baseline(Scripted([]),Config(),catalog,cases,digest,tmp_path/"eval")

def test_fake_key(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY","sk-fake-replace-me")
    with pytest.raises(ValueError,match="real DEEPSEEK_API_KEY"):
        DeepSeek(Config())

def test_sdk_contract(monkeypatch):
    import openai
    monkeypatch.setenv("DEEPSEEK_API_KEY","sk-test-not-real")
    seen={}
    def create(**kwargs):
        seen.update(kwargs)
        msg=SimpleNamespace(content=None,tool_calls=[SimpleNamespace(id="native-id",function=SimpleNamespace(name="list_skills",arguments="{}"))])
        return SimpleNamespace(choices=[SimpleNamespace(message=msg,finish_reason="tool_calls")],model="deepseek-flash",usage=None,id="response-test")
    monkeypatch.setattr(openai,"OpenAI",lambda **kw: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    result=DeepSeek(Config()).generate([{"role":"user","content":"hi"}],[{"type":"function","function":{"name":"list_skills"}}])
    assert seen["model"]=="deepseek-flash"
    assert seen["extra_body"]=={"thinking":{"type":"disabled"}}
    assert result["message"]["tool_calls"][0]["id"]=="native-id"
