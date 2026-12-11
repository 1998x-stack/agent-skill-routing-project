"""Real DeepSeek OpenAI-compatible API adapter, non-thinking only."""
import os
from dataclasses import dataclass
from math import isfinite

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    model: str = "deepseek-flash"
    base_url: str = "https://api.deepseek.com"
    timeout: float = 60
    max_tokens: int = 2048
    max_steps: int = 16
    max_calls: int = 100

    def __post_init__(self):
        if not self.model.strip() or not isfinite(self.timeout) or self.timeout<=0:
            raise ValueError("nonempty model and finite positive timeout required")
        if any(type(n) is not int or n<=0 for n in (self.max_tokens,self.max_steps,self.max_calls)):
            raise ValueError("positive integer budgets required")

    @classmethod
    def from_env(cls):
        load_dotenv()
        cfg=cls(os.getenv("DEEPSEEK_MODEL","deepseek-flash"),os.getenv("DEEPSEEK_BASE_URL","https://api.deepseek.com"),
                float(os.getenv("DEEPSEEK_TIMEOUT_SECONDS","60")),int(os.getenv("DEEPSEEK_MAX_TOKENS","2048")),
                int(os.getenv("ROUTING_MAX_STEPS","16")),int(os.getenv("ROUTING_MAX_CALLS","100")))
        return cfg

class DeepSeek:
    kind="live"
    def __init__(self,config):
        from openai import OpenAI
        key=os.getenv("DEEPSEEK_API_KEY","")
        if not key or key.startswith("sk-fake") or "replace-me" in key:
            raise ValueError("Set a real DEEPSEEK_API_KEY in .env; fake key is not usable.")
        if config.base_url.rstrip("/")!="https://api.deepseek.com":
            raise ValueError("Only official DeepSeek endpoint is allowed in Phase 01.")
        self.config=config
        self.client=OpenAI(api_key=key,base_url=config.base_url,timeout=config.timeout,max_retries=0)

    def close(self):
        self.client.close()

    def generate(self,messages,tools):
        params={"model":self.config.model,"messages":messages,"max_tokens":self.config.max_tokens,
                "extra_body":{"thinking":{"type":"disabled"}},"stream":False}
        if tools:
            params.update(tools=tools,tool_choice="auto")
        response=self.client.chat.completions.create(**params)
        choice=response.choices[0]
        msg=choice.message
        if getattr(msg,"reasoning_content",None):
            raise RuntimeError("unexpected thinking response: non-thinking adapter required")
        result={"role":"assistant","content":msg.content}
        if msg.tool_calls:
            result["tool_calls"]=[{"id":c.id,"type":"function","function":{"name":c.function.name,"arguments":c.function.arguments}} for c in msg.tool_calls]
        return {"message":result,"finish_reason":choice.finish_reason,"model":response.model,
                "usage":response.usage.model_dump() if response.usage else None,"response_id":response.id}
