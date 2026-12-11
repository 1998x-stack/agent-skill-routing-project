"""Append-only SQLite content records and lifecycle events."""
import json
import sqlite3
from pathlib import Path

from skill_routing.diagnosis.bundle import require
from skill_routing.domain.store import canonical
from skill_routing.harness.snapshot import digest
from skill_routing.trajectory.recorder import redact

KINDS=("diagnosis","optimization")
OUTCOMES=("hypothesis_only","observed_gain","observed_no_gain","observed_regression","rejected_protection")
SCOPE_KEYS=("model_config","provider_protocol","baseline_catalog_hash","skill_file_hashes","business_tools","discovery_tools","system_template","identity_visibility","fixture_policy","seed_hash","clock")


def scope(snapshot):
    env=snapshot["environment"]
    return digest({k:env[k] for k in SCOPE_KEYS})


def validate_record(record):
    required={"kind","scope","conflict","skills","claim","intervention","outcome","source","counterexamples","supersedes"}
    require(set(record)==required and record["kind"] in KINDS and record["outcome"] in OUTCOMES,"invalid memory schema")
    require((record["kind"]=="diagnosis")== (record["outcome"]=="hypothesis_only"),"hypothesis/outcome mismatch")
    require(isinstance(record["skills"],list) and record["skills"]==sorted(set(record["skills"])) and record["skills"],"invalid skill scope")
    require(isinstance(record["conflict"],list) and len(record["conflict"])==3 and all(isinstance(x,str) and x for x in record["conflict"]),"invalid conflict")
    require(isinstance(record["claim"],str) and 0<len(record["claim"])<=1200 and isinstance(record["intervention"],str) and 0<len(record["intervention"])<=1200,"invalid memory text")
    require(isinstance(record["source"],dict) and record["source"].get("artifact_hash") and record["source"].get("evidence_hash"),"missing provenance")
    require(isinstance(record["counterexamples"],list) and all(isinstance(x,str) for x in record["counterexamples"]),"invalid counterexamples")
    require(isinstance(record["scope"],str) and len(record["scope"])==64,"invalid environment scope")
    require(record["supersedes"] is None or isinstance(record["supersedes"],str),"invalid supersession")
    require(redact(record)==record,"redaction failed")
    return record


class ExperienceStore:
    def __init__(self,path):
        path=Path(path)
        path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS experience(
            id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS lifecycle(
            seq INTEGER PRIMARY KEY, id TEXT NOT NULL REFERENCES experience(id),
            status TEXT NOT NULL CHECK(status IN ('pending','approved','revoked','superseded')),
            actor TEXT NOT NULL, reason TEXT NOT NULL);
        """)
    def close(self):
        self.db.close()

    def get(self,mid):
        row=self.db.execute("SELECT payload FROM experience WHERE id=?",(mid,)).fetchone()
        require(row is not None,"unknown memory ID")
        value=json.loads(row[0])
        require(digest(value)==mid,"memory content mismatch")
        validate_record(value)
        return value

    def status(self,mid):
        row=self.db.execute("SELECT status FROM lifecycle WHERE id=? ORDER BY seq DESC LIMIT 1",(mid,)).fetchone()
        require(row is not None,"missing lifecycle")
        return row[0]

    def insert(self,record):
        validate_record(record)
        mid=digest(record)
        with self.db:
            if self.db.execute("SELECT 1 FROM experience WHERE id=?",(mid,)).fetchone():
                require(self.get(mid)==record,"memory content mismatch")
                return mid
            old=record["supersedes"]
            if old:
                prev=self.get(old)
                require(self.status(old) in ("pending","approved"),"cannot supersede inactive memory")
                require(all(prev[k]==record[k] for k in ("kind","scope","conflict","skills")),"supersession scope mismatch")
            self.db.execute("INSERT INTO experience VALUES (?,?)",(mid,canonical(record)))
            self.db.execute("INSERT INTO lifecycle(id,status,actor,reason) VALUES (?,?,?,?)",(mid,"pending","import","requires human review"))
        return mid

    def decide(self,mid,status,actor,reason):
        require(status in ("approved","revoked") and actor.strip() and reason.strip(),"explicit reviewer and reason required")
        require(redact([actor,reason])==[actor,reason],"redaction failed")
        with self.db:
            record=self.get(mid)
            previous=self.status(mid)
            require((previous,status) in (("pending","approved"),("pending","revoked"),("approved","revoked")),"invalid lifecycle transition")
            if status=="approved" and record["supersedes"]:
                old=record["supersedes"]
                require(self.status(old) in ("pending","approved"),"superseded record inactive")
                self.db.execute("INSERT INTO lifecycle(id,status,actor,reason) VALUES (?,?,?,?)",(old,"superseded",actor,reason))
            self.db.execute("INSERT INTO lifecycle(id,status,actor,reason) VALUES (?,?,?,?)",(mid,status,actor,reason))

    def freeze(self):
        rows=[]
        # Single read transaction provides a stable lifecycle snapshot.
        with self.db:
            self.db.execute("BEGIN")
            for (mid,) in self.db.execute("SELECT id FROM experience ORDER BY id").fetchall():
                rows.append({"id":mid,"status":self.status(mid),"record":self.get(mid)})
        result={"schema_version":1,"rows":rows}
        result["memory_hash"]=digest(result)
        return result
