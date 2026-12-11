"""Thread-safe call cap and observed resource dispatch thresholds."""
from dataclasses import dataclass
from math import isfinite
from threading import Lock
from time import monotonic


class BudgetStop(RuntimeError):
    pass


@dataclass(frozen=True)
class Limits:
    calls: int=30000
    candidates: int=8
    tokens: int=2000000
    seconds: float=1800
    cost_usd: float=20
    input_per_million: float=0.2
    output_per_million: float=0.8

    def __post_init__(self):
        if any(type(x) is not int or x<=0 for x in (self.calls,self.candidates,self.tokens)):
            raise ValueError("positive integer budgets required")
        if any(not isfinite(x) or x<=0 for x in (self.seconds,self.cost_usd,self.input_per_million,self.output_per_million)):
            raise ValueError("positive finite resource thresholds required")


class Meter:
    def __init__(self,limits):
        self.limits=limits
        self.lock=Lock()
        self.started=monotonic()
        self.calls=0
        self.prompt=0
        self.completion=0
        self.unknown_usage=0
        self.stop_reason=None

    def cost(self):
        return (self.prompt*self.limits.input_per_million+self.completion*self.limits.output_per_million)/1e6

    def reason(self,required=1):
        if self.unknown_usage:
            return "unknown_usage"
        if self.calls+required>self.limits.calls:
            return "call_budget"
        if self.prompt+self.completion>=self.limits.tokens:
            return "token_threshold"
        if self.cost()>=self.limits.cost_usd:
            return "estimated_cost_threshold"
        if monotonic()-self.started>=self.limits.seconds:
            return "wall_dispatch_deadline"
        return None

    def can_start(self,required=1):
        with self.lock:
            return self.reason(required) is None

    def begin(self):
        with self.lock:
            reason=self.reason()
            if reason:
                self.stop_reason=reason
                raise BudgetStop(reason)
            self.calls+=1

    def end(self,usage):
        with self.lock:
            if not isinstance(usage,dict) or any(type(usage.get(k)) is not int or usage[k]<0 for k in ("prompt_tokens","completion_tokens")):
                self.unknown_usage+=1
                return
            self.prompt+=usage["prompt_tokens"]
            self.completion+=usage["completion_tokens"]

    def record(self):
        with self.lock:
            return {"calls_attempted":self.calls,"prompt_tokens":self.prompt,"completion_tokens":self.completion,
                    "unknown_usage_calls":self.unknown_usage,"estimated_usd":self.cost(),
                    "wall_seconds":round(monotonic()-self.started,3),
                    "stop_reason":self.stop_reason or self.reason()}


class Metered:
    kind="live"
    def __init__(self,provider,meter):
        if provider.kind!="live":
            raise ValueError("live provider required")
        self.provider=provider
        self.meter=meter

    def generate(self,messages,tools):
        self.meter.begin()
        try:
            result=self.provider.generate(messages,tools)
        except Exception:  # noqa: BLE001 - charge failed provider attempt
            self.meter.end(None)
            raise
        self.meter.end(result.get("usage"))
        return result

    def close(self):
        close=getattr(self.provider,"close",None)
        if close:
            close()
