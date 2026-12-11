"""CLI: offline catalog and seed; explicit opt-in for DeepSeek calls."""
import argparse
import json
import sys
import uuid
from pathlib import Path

from skill_routing.domain.store import Store
from skill_routing.evaluation.baseline import baseline, load_cases
from skill_routing.registry.catalog import Catalog
from skill_routing.runtime.agent import run_agent
from skill_routing.runtime.provider import Config, DeepSeek
from skill_routing.trajectory.recorder import Recorder


def main(argv=None):
    p=argparse.ArgumentParser(prog="routing")
    p.add_argument("--skills",default="skills")
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("validate-catalog")
    seed=sub.add_parser("seed")
    seed.add_argument("--db",default="artifacts/demo.sqlite")
    run=sub.add_parser("run")
    run.add_argument("--query",required=True)
    run.add_argument("--identity",choices=("viewer","operator"),default="viewer")
    run.add_argument("--db",default=":memory:")
    run.add_argument("--approve",type=Path,help="Trusted local JSON array of exact tool approvals")
    run.add_argument("--output",default="artifacts/runs")
    run.add_argument("--live",action="store_true",required=True)
    tick=sub.add_parser("tick")
    tick.add_argument("--db",required=True)
    tick.add_argument("--now",required=True)
    ev=sub.add_parser("eval")
    ev.add_argument("--dataset",default="datasets/development/cases.jsonl")
    ev.add_argument("--repeat",type=int,default=1)
    ev.add_argument("--limit",type=int)
    ev.add_argument("--max-calls",type=int,default=100)
    ev.add_argument("--output",default=None)
    ev.add_argument("--live",action="store_true",required=True)
    args=p.parse_args(argv)
    try:
        if args.command in ("seed","tick"):
            path=Path(args.db)
            if args.command=="tick" and not path.is_file():
                raise ValueError("existing database required")
            path.parent.mkdir(parents=True,exist_ok=True)
            store=Store(path)
            try:
                if args.command=="seed":
                    store.seed()
                    result={"db":str(path),"orders":store.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]}
                else:
                    result=store.tick(args.now)
            finally:
                store.close()
        else:
            catalog=Catalog(args.skills)
            if args.command=="validate-catalog":
                result={"skills":[catalog.read(n) for n in catalog.names()],"catalog_hash":catalog.fingerprint()}
            else:
                config=Config.from_env()
                provider=DeepSeek(config)
                if args.command=="run":
                    approvals=json.loads(args.approve.read_text()) if args.approve else []
                    if not isinstance(approvals,list):
                        raise ValueError("approval file must be JSON array")
                    if args.db!=":memory:":
                        Path(args.db).parent.mkdir(parents=True,exist_ok=True)
                    store=Store(args.db)
                    try:
                        store.seed()
                        result=run_agent(provider,config,catalog,store,[{"role":"user","content":args.query}],
                                         Recorder(args.output),args.identity,approvals)
                    finally:
                        store.close()
                else:
                    cases,digest=load_cases(args.dataset)
                    if args.limit is not None:
                        if args.limit<=0:
                            raise ValueError("positive limit required")
                        cases=cases[:args.limit]
                    result=baseline(provider,config,catalog,cases,digest,args.output or "artifacts/baseline-"+uuid.uuid4().hex,
                                    args.repeat,args.max_calls)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 2 if isinstance(result,dict) and (result.get("status") in ("INFRA_ERROR","BUDGET_LIMIT","partial","INVALID_ARGUMENTS","STEP_LIMIT","INCOMPLETE_RESPONSE")) else 0
    except Exception as exc:  # noqa: BLE001 - CLI boundary, fail closed
        # Configuration errors are printed, provider failures are captured in run traces.
        print(f"{type(exc).__name__}: {exc}" if isinstance(exc,ValueError) else type(exc).__name__,file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
