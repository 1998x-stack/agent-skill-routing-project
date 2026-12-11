"""Structured observable trace; omit provider reasoning and redact API key."""
import json
import os
import time
import uuid
from hashlib import sha256
from pathlib import Path


def redact(value):
    key=os.getenv("DEEPSEEK_API_KEY","")
    if isinstance(value,dict):
        return {k:redact(v) for k,v in value.items() if k not in ("reasoning_content","api_key","authorization")}
    if isinstance(value,list):
        return [redact(v) for v in value]
    if isinstance(value,str) and key:
        return value.replace(key,"[REDACTED]")
    return value

class Recorder:
    def __init__(self,root=None):
        self.run_id=uuid.uuid4().hex
        self.root=Path(root)/self.run_id if root is not None else None
        self.events=[]
        self.started=time.monotonic()
        if self.root:
            self.root.mkdir(parents=True,exist_ok=False)

    def record(self,event,**payload):
        row=redact({"schema_version":1,"run_id":self.run_id,"seq":len(self.events),"event":event,
                    "elapsed_ms":round((time.monotonic()-self.started)*1000),**payload})
        self.events.append(row)
        if self.root:
            with (self.root/"trace.jsonl").open("a",encoding="utf-8") as file:
                file.write(json.dumps(row,ensure_ascii=False)+"\n")

    def finish(self,manifest):
        data=redact({"schema_version":1,"run_id":self.run_id,**manifest})
        if self.root:
            path=self.root/"trace.jsonl"
            data["trace_sha256"]=sha256(path.read_bytes()).hexdigest()
            (self.root/"manifest.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        return data
