"""Immutable baseline snapshot, metadata fixtures and description overlays."""
import json
import platform
import sqlite3
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from skill_routing.domain.store import NOW, Store, canonical
from skill_routing.registry.catalog import search_metadata
from skill_routing.runtime.agent import SYSTEM
from skill_routing.runtime.tools import DISCOVERY, SKILL_TOOLS, Dispatcher, definitions

SCHEMA=1
PACKAGES=("openai","jsonschema","PyYAML","python-dotenv","tzdata","httpx","pydantic")

def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()

def execution_hash(snapshot):
    """Bind all environment fields except dataset selection; no code/SDK drift."""
    return digest({k:v for k,v in snapshot["environment"].items() if k not in ("dataset_hash","selection_hash","case_ids")})


def code_hash():
    root=Path(__file__).resolve().parents[1]
    return digest({str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest()
                   for p in sorted(root.rglob("*.py"))})

def create_snapshot(catalog, config, cases, dataset_hash, repeat=3):
    if repeat<1 or not cases:
        raise ValueError("nonempty cases and positive repeat required")
    for m in catalog.skills.values():
        if sha256(m.path.read_bytes()).hexdigest()!=m.digest:
            raise ValueError("catalog changed since loading")
    store=Store()
    try:
        store.seed()
        seed_hash=digest(list(store.db.iterdump()))
    finally:
        store.close()
    environment={
        "schema_version":SCHEMA,"clock":NOW,"system_template":SYSTEM,
        "runtime_hash":code_hash(),"python":platform.python_version(),"sqlite":sqlite3.sqlite_version,
        "packages":{name:version(name) for name in PACKAGES},
        "model_config":asdict(config),"provider_protocol":{"thinking":"disabled","stream":False,"max_retries":0,"tool_choice":"auto"},
        "baseline_catalog_hash":catalog.fingerprint(),
        "skill_metadata":[catalog.read(n) for n in catalog.names()],
        "skill_file_hashes":{n:catalog.skills[n].digest for n in catalog.names()},
        "identity_visibility":{i:Dispatcher(catalog,None,i).permitted() for i in ("viewer","operator")},
        "discovery_tools":definitions(DISCOVERY),
        "business_tools":{n:definitions(v) for n,v in SKILL_TOOLS.items()},
        "fixture_policy":"casefold whitespace-token substring search, descending score/name; deterministic empty match",
        "seed_hash":seed_hash,"dataset_hash":dataset_hash,"selection_hash":digest(cases),
        "case_ids":[c["case_id"] for c in cases],"repeat":repeat}
    return {"environment":environment,"environment_hash":digest(environment)}

def save_snapshot(path,snapshot):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as handle:
        json.dump(snapshot,handle,ensure_ascii=False,indent=2)
        handle.write("\n")

def load_snapshot(path):
    result=json.loads(Path(path).read_text(encoding="utf-8"))
    if result.get("environment",{}).get("schema_version")!=SCHEMA or result.get("environment_hash")!=digest(result["environment"]):
        raise ValueError("snapshot integrity or schema mismatch")
    return result

def verify_snapshot(snapshot,catalog,config,cases,dataset_hash,repeat):
    current=create_snapshot(catalog,config,cases,dataset_hash,repeat)
    if current!=snapshot:
        changed=sorted(k for k,v in current["environment"].items() if snapshot["environment"].get(k)!=v)
        raise ValueError("frozen environment drift: "+", ".join(changed))
    return current

class FrozenCatalog:
    """Discovery from captured metadata only; body access delegated in full mode."""
    def __init__(self,snapshot,base_catalog,overlay=None):
        env=snapshot["environment"]
        if snapshot["environment_hash"]!=digest(env) or base_catalog.fingerprint()!=env["baseline_catalog_hash"]:
            raise ValueError("catalog/snapshot mismatch")
        if env["skill_metadata"]!=[base_catalog.read(n) for n in base_catalog.names()]:
            raise ValueError("snapshot baseline metadata mismatch")
        self.base=base_catalog
        self._metadata={m["name"]:m["description"] for m in env["skill_metadata"]}
        overlay={} if overlay is None else overlay
        if not isinstance(overlay,dict):
            raise ValueError("overlay must be an object of skill name to description")
        for name,description in overlay.items():
            if name not in self._metadata or not isinstance(description,str) or not description.strip() or description.strip()!=description or len(description)>600 or any(ord(c)<32 or ord(c)==127 for c in description):
                raise ValueError("invalid description overlay")
            self._metadata[name]=description
        self.candidate_hash=digest(self._metadata)
        self.environment_hash=snapshot["environment_hash"]

    def names(self):
        return list(self._metadata)

    def read(self,name):
        return {"name":name,"description":self._metadata[name]}

    def search(self,query):
        return search_metadata([self.read(n) for n in self.names()],query)

    def fingerprint(self):
        return self.candidate_hash

    def activate(self,name):
        return self.base.activate(name)
