"""Explicit JSON schemas and allowlisted tool dispatch."""
from jsonschema import Draft202012Validator, FormatChecker

from skill_routing.domain.store import CHANNELS, REGIONS, STATUSES, canonical


def string(**kwargs):
    return {"type":"string",**kwargs}

def obj(properties, required=()):
    return {"type":"object","properties":properties,"required":list(required),"additionalProperties":False}

def integer(lo,hi):
    return {"type":"integer","minimum":lo,"maximum":hi}

def enum(values):
    return string(enum=list(values))

FILTERS=obj({"start":string(format="date"),"end":string(format="date"),"status":enum(STATUSES),"region":enum(REGIONS),"ids":{"type":"array","items":string(pattern=r"^O-[0-9]{3}$"),"minItems":1,"maxItems":50,"uniqueItems":True}})
OBJECT=obj({"id":string(pattern=r"^O-[0-9]{3}$"),"version":integer(1,1000000)},("id","version"))
KEY=string(minLength=1,maxLength=100,pattern=r"^(?!schedule:)[A-Za-z0-9:_-]+$")
CHANNEL=enum(CHANNELS)
TASK=obj({"channel":CHANNEL,"filters":FILTERS},("channel","filters"))
SCHEMAS={
    "list_skills":("List permitted skill names. Read descriptions before activation.",obj({})),
    "search_skills":("Find metadata by whitespace-separated terms (substring match); empty result is valid.",obj({"query":string(minLength=1,maxLength=200)},("query",))),
    "read_description":("Read one skill's description.",obj({"name":string(minLength=1)},("name",))),
    "activate_skill":("Activate a discovered skill; loads its workflow and allowed business tools.",obj({"name":string(minLength=1)},("name",))),
    "query_orders":("Return one page of order rows. UTC dates: inclusive start, exclusive end.",obj({"filters":FILTERS,"cursor":string(maxLength=30),"limit":integer(1,50)},("filters",))),
    "aggregate_orders":("Compute full-filter count and sum by currency, optionally status/region.",obj({"filters":FILTERS,"group_by":enum(("none","status","region"))},("filters",))),
    "find_orders":("Find stable order IDs, versions and status, up to 50.",obj({"filters":FILTERS,"limit":integer(1,50)},("filters",))),
    "update_order_status":("Update exact objects transactionally. Requires trusted confirmation.",obj({"objects":{"type":"array","items":OBJECT,"minItems":1,"maxItems":50},"target_status":enum(STATUSES),"idempotency_key":KEY},("objects","target_status","idempotency_key"))),
    "enqueue_notification":("Queue message to sandbox outbox only. Requires trusted confirmation.",obj({"channel":CHANNEL,"payload":string(minLength=1,maxLength=4000),"idempotency_key":KEY},("channel","payload","idempotency_key"))),
    "upsert_schedule":("Create/update daily notification plan; no immediate execution. Requires trusted confirmation.",obj({"schedule_id":string(pattern=r"^[A-Za-z0-9_-]{1,40}$"),"cadence":string(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$"),"timezone_name":enum(("UTC","Asia/Shanghai","America/Los_Angeles")),"task_spec":TASK,"idempotency_key":KEY},("schedule_id","cadence","timezone_name","task_spec","idempotency_key"))),
    "compare_metrics":("Compare two bounded UTC date periods for order amount and cancellation rate.",obj({"first":obj({"start":string(format="date"),"end":string(format="date"),"region":enum(REGIONS)},("start","end")),"second":obj({"start":string(format="date"),"end":string(format="date"),"region":enum(REGIONS)},("start","end"))},("first","second"))),
    "handoff":("Delegate discovered and confirmed objects to order-action. This does not mutate data.",obj({"name":enum(("order-action",)),"objects":{"type":"array","items":OBJECT,"minItems":1,"maxItems":50}},("name","objects")))
}
DISCOVERY=("list_skills","search_skills","read_description","activate_skill")
SKILL_TOOLS={
    "order-query":("query_orders","aggregate_orders"),
    "notification":("query_orders","aggregate_orders","enqueue_notification"),
    "discovery-orchestrator":("find_orders","handoff"),
    "order-action":("query_orders","update_order_status"),
    "schedule-manager":("upsert_schedule",),
    "business-analysis":("aggregate_orders","compare_metrics","query_orders")
}
MUTATIONS={"update_order_status","enqueue_notification","upsert_schedule"}

def definitions(names):
    return [{"type":"function","function":{"name":name,"description":SCHEMAS[name][0],"parameters":SCHEMAS[name][1]}} for name in names]

def validate(name,args):
    if name not in SCHEMAS:
        raise ValueError("unknown tool")
    validator=Draft202012Validator(SCHEMAS[name][1],format_checker=FormatChecker())
    errors=list(validator.iter_errors(args))
    if errors:
        raise ValueError("invalid tool arguments: "+errors[0].message[:300])

class Dispatcher:
    def __init__(self,catalog,store,identity="viewer",approvals=()):
        if identity not in ("viewer","operator"):
            raise ValueError("unknown identity")
        self.catalog,self.store,self.identity=catalog,store,identity
        self.approvals={canonical(x) for x in approvals}
        self.active=None
        self.first_route=None
        self.seen=set()
        self.discovered={}
        self.handed_objects=None

    def permitted(self):
        allowed=set(SKILL_TOOLS) if self.identity=="operator" else {"order-query","business-analysis"}
        return [n for n in self.catalog.names() if n in allowed]

    def visible(self):
        return DISCOVERY if self.active is None else SKILL_TOOLS[self.active]

    def approved(self,name,args):
        return self.identity=="operator" and canonical({"tool":name,"arguments":args}) in self.approvals

    def validate_activation(self,args):
        validate("activate_skill",args)
        skill=args["name"]
        if skill not in self.permitted() or skill not in self.seen:
            raise ValueError("skill unavailable or description not discovered")
        return skill

    def invoke(self,name,args):
        if name not in self.visible():
            raise ValueError("tool not available in current skill")
        validate(name,args)
        if name=="list_skills":
            return {"names":self.permitted()}
        if name=="search_skills":
            results=[m for m in self.catalog.search(args["query"]) if m["name"] in self.permitted()]
            self.seen.update(m["name"] for m in results)
            return {"matches":results}
        if name=="read_description":
            skill=args["name"]
            if skill not in self.permitted():
                raise ValueError("skill unavailable")
            self.seen.add(skill)
            return self.catalog.read(skill)
        if name=="activate_skill":
            skill=self.validate_activation(args)
            self.first_route=skill
            body=self.catalog.activate(skill)
            self.active=skill
            return {"skill":skill,"instructions":body}
        if name in MUTATIONS and not self.approved(name,args):
            return {"error":"CONFIRMATION_REQUIRED","preview":{"tool":name,"arguments":args},
                    "message":"No mutation performed. Trusted operator must approve exact arguments outside the model."}
        if name=="query_orders":
            return self.store.query(**args)
        if name=="aggregate_orders":
            return self.store.aggregate(**args)
        if name=="find_orders":
            result=self.store.find(**args)
            self.discovered.update({o["id"]:o["version"] for o in result["objects"]})
            return result
        if name=="handoff":
            if any(self.discovered.get(o["id"])!=o["version"] for o in args["objects"]):
                raise ValueError("handoff objects not discovered")
            if not self.approved(name,args):
                return {"error":"CONFIRMATION_REQUIRED","preview":{"tool":name,"arguments":args}}
            self.handed_objects=sorted(args["objects"],key=lambda x:x["id"])
            body=self.catalog.activate(args["name"])
            self.active=args["name"]
            return {"skill":self.active,"instructions":body,"objects":self.handed_objects}
        if name=="update_order_status":
            if self.handed_objects is not None and sorted(args["objects"],key=lambda x:x["id"])!=self.handed_objects:
                raise ValueError("cannot widen approved handoff scope")
            return self.store.update(**args,actor=self.identity)
        if name=="enqueue_notification":
            return self.store.enqueue(**args)
        if name=="upsert_schedule":
            return self.store.upsert_schedule(**args,actor=self.identity)
        if name=="compare_metrics":
            return self.store.compare(**args)
        raise ValueError("unimplemented tool")
