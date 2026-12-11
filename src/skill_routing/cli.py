"""CLI: offline catalog and seed; explicit opt-in for DeepSeek calls."""
import argparse
import json
import sys
import uuid
from pathlib import Path

from skill_routing.acceptance.pipeline import accept, finalize, rollback_drill
from skill_routing.acceptance.seal import seal_candidate
from skill_routing.diagnosis.pipeline import diagnose
from skill_routing.domain.store import Store
from skill_routing.evaluation.baseline import baseline, load_cases
from skill_routing.evaluation.regression_pipeline import ablate, regress
from skill_routing.evaluation.replay import compare_modes, run_frozen
from skill_routing.experiment import run_experiment
from skill_routing.harness.preflight import preflight
from skill_routing.harness.snapshot import (
    create_snapshot,
    load_snapshot,
    save_snapshot,
    verify_snapshot,
)
from skill_routing.memory.experiment import compare_memory
from skill_routing.memory.ingest import import_experience
from skill_routing.memory.store import ExperienceStore
from skill_routing.optimizer.pipeline import rewrite
from skill_routing.registry.catalog import Catalog
from skill_routing.runtime.agent import run_agent
from skill_routing.runtime.provider import Config, DeepSeek
from skill_routing.search.budget import Limits
from skill_routing.search.pipeline import search
from skill_routing.trajectory.recorder import Recorder, redact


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
    for command in ("freeze","preflight","replay"):
        cmd=sub.add_parser(command)
        cmd.add_argument("--dataset",default="datasets/development/cases.jsonl")
        cmd.add_argument("--repeat",type=int,default=3)
        cmd.add_argument("--limit",type=int)
        cmd.add_argument("--snapshot",required=True)
        if command!="freeze":
            cmd.add_argument("--overlay",type=Path)
        if command=="replay":
            cmd.add_argument("--mode",choices=("full","first-route"),default="first-route")
            cmd.add_argument("--concurrency",type=int,default=8)
            cmd.add_argument("--max-calls",type=int,default=2000)
            cmd.add_argument("--output",required=True)
            cmd.add_argument("--live",action="store_true",required=True)
    compare=sub.add_parser("compare-modes")
    compare.add_argument("--full",type=Path,required=True)
    compare.add_argument("--replay",type=Path,required=True)
    compare.add_argument("--output",type=Path,required=True)
    diagnosis=sub.add_parser("diagnose")
    diagnosis.add_argument("--run-dir",type=Path,required=True)
    diagnosis.add_argument("--dataset",default="datasets/development/cases.jsonl")
    diagnosis.add_argument("--output",type=Path,required=True)
    diagnosis.add_argument("--max-clusters",type=int,default=8)
    diagnosis.add_argument("--max-misses",type=int,default=3)
    diagnosis.add_argument("--max-controls",type=int,default=2)
    diagnosis.add_argument("--live",action="store_true",help="Use DeepSeek to propose hypotheses; default evidence-only")
    rewrite_cmd=sub.add_parser("rewrite")
    rewrite_cmd.add_argument("--run-dir",type=Path,required=True)
    rewrite_cmd.add_argument("--diagnosis-dir",type=Path,required=True)
    rewrite_cmd.add_argument("--dataset",default="datasets/development/cases.jsonl")
    rewrite_cmd.add_argument("--output",type=Path,required=True)
    rewrite_cmd.add_argument("--max-candidates",type=int,default=8)
    rewrite_cmd.add_argument("--live",action="store_true",help="Generate and separately review candidates; default plan only")
    for command in ("regress","ablate"):
        cmd=sub.add_parser(command)
        cmd.add_argument("--run-dir",type=Path,required=True)
        cmd.add_argument("--diagnosis-dir",type=Path,required=True)
        cmd.add_argument("--rewrite-dir",type=Path,required=True)
        cmd.add_argument("--dataset",default="datasets/development/cases.jsonl")
        cmd.add_argument("--output",type=Path,required=True)
        cmd.add_argument("--concurrency",type=int,default=8)
        cmd.add_argument("--max-calls",type=int,default=20000 if command=="regress" else 10000)
        cmd.add_argument("--live",action="store_true",help="Run actual DeepSeek calls; default plan only")
        if command=="regress":
            cmd.add_argument("--max-candidates",type=int,default=8)
        else:
            cmd.add_argument("--joint-arm",required=True)
    search_cmd=sub.add_parser("search")
    search_cmd.add_argument("--run-dir",type=Path,required=True)
    search_cmd.add_argument("--diagnosis-dir",type=Path,required=True)
    search_cmd.add_argument("--rewrite-dir",type=Path,required=True)
    search_cmd.add_argument("--regression-dir",type=Path,required=True)
    search_cmd.add_argument("--dataset",default="datasets/development/cases.jsonl")
    search_cmd.add_argument("--validation-dataset",default="datasets/validation/cases.jsonl")
    search_cmd.add_argument("--output",type=Path,required=True)
    search_cmd.add_argument("--max-candidates",type=int,default=8)
    search_cmd.add_argument("--max-calls",type=int,default=30000)
    search_cmd.add_argument("--max-tokens",type=int,default=2000000)
    search_cmd.add_argument("--max-seconds",type=float,default=1800)
    search_cmd.add_argument("--max-cost-usd",type=float,default=20)
    search_cmd.add_argument("--input-per-million",type=float)
    search_cmd.add_argument("--output-per-million",type=float)
    search_cmd.add_argument("--concurrency",type=int,default=4)
    search_cmd.add_argument("--live",action="store_true",help="Run both strategies; price estimates required")
    for command in ("memory-import","memory-compare","seal-candidate"):
        cmd=sub.add_parser(command)
        for flag in ("run-dir","diagnosis-dir","rewrite-dir","regression-dir"):
            cmd.add_argument("--"+flag,type=Path,required=True)
        cmd.add_argument("--dataset",default="datasets/development/cases.jsonl")
        if command!="memory-import":
            cmd.add_argument("--validation-dataset",default="datasets/validation/cases.jsonl")
            cmd.add_argument("--output",type=Path,required=True)
        if command=="seal-candidate":
            cmd.add_argument("--search-arm",type=Path,required=True)
            cmd.add_argument("--holdout-manifest-sha256",required=True)
        else:
            cmd.add_argument("--memory-db",type=Path,required=True)
        if command=="memory-compare":
            cmd.add_argument("--live",action="store_true")
    for command in ("memory-list","memory-decide"):
        cmd=sub.add_parser(command)
        cmd.add_argument("--memory-db",type=Path,required=True)
        if command=="memory-decide":
            cmd.add_argument("--id",required=True)
            cmd.add_argument("--status",choices=("approved","revoked"),required=True)
            cmd.add_argument("--actor",required=True)
            cmd.add_argument("--reason",required=True)
    acceptance=sub.add_parser("accept-holdout")
    acceptance.add_argument("--seal",type=Path,required=True)
    acceptance.add_argument("--manifest",type=Path,required=True)
    acceptance.add_argument("--holdout",type=Path,required=True)
    acceptance.add_argument("--dataset",default="datasets/development/cases.jsonl")
    acceptance.add_argument("--validation-dataset",default="datasets/validation/cases.jsonl")
    acceptance.add_argument("--ledger",type=Path,required=True)
    acceptance.add_argument("--output",type=Path,required=True)
    acceptance.add_argument("--live",action="store_true")
    for cmd in (acceptance,sub.choices["memory-compare"]):
        cmd.add_argument("--max-calls",type=int,default=30000)
        cmd.add_argument("--max-candidates",type=int,default=8)
        cmd.add_argument("--max-tokens",type=int,default=2000000)
        cmd.add_argument("--max-seconds",type=float,default=1800)
        cmd.add_argument("--max-cost-usd",type=float,default=20)
        cmd.add_argument("--input-per-million",type=float)
        cmd.add_argument("--output-per-million",type=float)
        cmd.add_argument("--concurrency",type=int,default=4)
    finish=sub.add_parser("finalize")
    finish.add_argument("--acceptance-dir",type=Path,required=True)
    finish.add_argument("--review",type=Path,required=True)
    finish.add_argument("--output",type=Path,required=True)
    finish.add_argument("--manifest",type=Path,required=True)
    finish.add_argument("--holdout",type=Path,required=True)
    finish.add_argument("--dataset",default="datasets/development/cases.jsonl")
    finish.add_argument("--validation-dataset",default="datasets/validation/cases.jsonl")
    rollback=sub.add_parser("rollback-drill")
    rollback.add_argument("--release",type=Path,required=True)
    rollback.add_argument("--output",type=Path,required=True)
    experiment=sub.add_parser("experiment")
    experiment.add_argument("--config",type=Path,required=True)
    experiment.add_argument("--output",type=Path,required=True)
    experiment.add_argument("--live",action="store_true")
    args=p.parse_args(argv)
    try:
        if args.command=="experiment":
            result=run_experiment(args.config,args.output,live=args.live)
        elif args.command in ("memory-list","memory-decide"):
            memory=ExperienceStore(args.memory_db)
            try:
                if args.command=="memory-decide":
                    memory.decide(args.id,args.status,args.actor,args.reason)
                result=memory.freeze()
            finally:
                memory.close()
        elif args.command=="finalize":
            result=finalize(args.acceptance_dir,args.review,args.output,manifest_path=args.manifest,holdout_path=args.holdout,
                            development=args.dataset,validation=args.validation_dataset,catalog=Catalog(args.skills))
        elif args.command=="rollback-drill":
            result=rollback_drill(args.release,args.output)
        elif args.command=="compare-modes":
            result=compare_modes(json.loads(args.full.read_text(encoding="utf-8")),json.loads(args.replay.read_text(encoding="utf-8")))
            args.output.parent.mkdir(parents=True,exist_ok=True)
            with args.output.open("x",encoding="utf-8") as handle:
                json.dump(result,handle,ensure_ascii=False,indent=2)
        elif args.command in ("seed","tick"):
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
            elif args.command in ("memory-import","memory-compare","seal-candidate","accept-holdout"):
                if args.command=="seal-candidate":
                    result=seal_candidate(args.run_dir,args.diagnosis_dir,args.rewrite_dir,args.regression_dir,
                                          args.search_arm,args.dataset,args.validation_dataset,catalog,args.holdout_manifest_sha256,args.output)
                elif args.command=="memory-import":
                    memory=ExperienceStore(args.memory_db)
                    try:
                        result=import_experience(memory,args.run_dir,args.diagnosis_dir,args.rewrite_dir,args.regression_dir,args.dataset,catalog)
                    finally:
                        memory.close()
                else:
                    config=Config.from_env()
                    if args.live and (args.input_per_million is None or args.output_per_million is None):
                        raise ValueError("provide input/output price estimates for live evaluation")
                    limits=Limits(args.max_calls,args.max_candidates,args.max_tokens,args.max_seconds,args.max_cost_usd,
                                  args.input_per_million if args.input_per_million is not None else 0.2,
                                  args.output_per_million if args.output_per_million is not None else 0.8)
                    factory=(lambda:DeepSeek(config)) if args.live else None
                    if args.command=="accept-holdout":
                        result=accept(args.seal,args.manifest,args.holdout,args.dataset,args.validation_dataset,
                                      catalog,config,args.ledger,args.output,factory=factory,limits=limits,concurrency=args.concurrency)
                    else:
                        memory=ExperienceStore(args.memory_db)
                        try:
                            result=compare_memory(args.run_dir,args.diagnosis_dir,args.rewrite_dir,args.regression_dir,args.dataset,
                                                  args.validation_dataset,catalog,config,args.output,memory=memory,limits=limits,
                                                  factory=factory,concurrency=args.concurrency)
                        finally:
                            memory.close()
            elif args.command=="search":
                config=Config.from_env()
                if args.live and (args.input_per_million is None or args.output_per_million is None):
                    raise ValueError("provide input/output price estimates per million tokens for live search")
                limits=Limits(args.max_calls,args.max_candidates,args.max_tokens,args.max_seconds,args.max_cost_usd,
                              args.input_per_million if args.input_per_million is not None else 0.2,
                              args.output_per_million if args.output_per_million is not None else 0.8)
                result=search(args.run_dir,args.diagnosis_dir,args.rewrite_dir,args.regression_dir,args.dataset,
                              args.validation_dataset,catalog,config,args.output,limits=limits,concurrency=args.concurrency,
                              factory=(lambda:DeepSeek(config)) if args.live else None)
            elif args.command in ("regress","ablate"):
                config=Config.from_env()
                factory=(lambda:DeepSeek(config)) if args.live else None
                options={"provider_factory":factory,"concurrency":args.concurrency,"max_calls":args.max_calls}
                if args.command=="regress":
                    result=regress(args.run_dir,args.diagnosis_dir,args.rewrite_dir,args.dataset,catalog,config,args.output,
                                   max_candidates=args.max_candidates,**options)
                else:
                    result=ablate(args.run_dir,args.diagnosis_dir,args.rewrite_dir,args.dataset,catalog,config,args.output,
                                  joint_arm=args.joint_arm,**options)
            elif args.command=="rewrite":
                provider=DeepSeek(Config.from_env()) if args.live else None
                try:
                    result=rewrite(args.run_dir,args.diagnosis_dir,args.dataset,catalog,args.output,
                                   provider=provider,max_candidates=args.max_candidates)
                finally:
                    if provider is not None:
                        provider.close()
            elif args.command=="diagnose":
                provider=DeepSeek(Config.from_env()) if args.live else None
                try:
                    result=diagnose(args.run_dir,args.dataset,catalog,args.output,provider=provider,
                                    max_clusters=args.max_clusters,max_misses=args.max_misses,max_controls=args.max_controls)
                finally:
                    if provider is not None:
                        provider.close()
            elif args.command in ("freeze","preflight","replay"):
                config=Config.from_env()
                cases,digest=load_cases(args.dataset)
                if args.limit is not None:
                    if args.limit<=0:
                        raise ValueError("positive limit required")
                    cases=cases[:args.limit]
                if args.command=="freeze":
                    result=create_snapshot(catalog,config,cases,digest,args.repeat)
                    check=preflight(result,catalog,cases)
                    if check["status"]!="passed":
                        raise ValueError("preflight failed: "+str(check["problems"]))
                    save_snapshot(args.snapshot,result)
                    result={"status":"frozen","environment_hash":result["environment_hash"],"preflight":check,"snapshot":args.snapshot}
                else:
                    snapshot=load_snapshot(args.snapshot)
                    verify_snapshot(snapshot,catalog,config,cases,digest,args.repeat)
                    overlay=json.loads(args.overlay.read_text(encoding="utf-8")) if args.overlay else None
                    if args.command=="preflight":
                        result=preflight(snapshot,catalog,cases,overlay)
                    else:
                        result=run_frozen(lambda:DeepSeek(config),config,catalog,snapshot,cases,digest,args.output,
                                          repeat=args.repeat,concurrency=args.concurrency,max_calls=args.max_calls,mode=args.mode,overlay=overlay)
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
        return 2 if isinstance(result,dict) and (result.get("status") in ("INFRA_ERROR","BUDGET_LIMIT","partial","failed","INVALID_ARGUMENTS","STEP_LIMIT","INCOMPLETE_RESPONSE","projection_rejected","projection_review_failed","rejected_or_blocked","rejected_answer_review","blocked")) else 0
    except Exception as exc:  # noqa: BLE001 - CLI boundary, fail closed
        # Configuration errors are printed, provider failures are captured in run traces.
        # Never echo arbitrary SDK/validation text containing the configured key.
        print(redact(f"{type(exc).__name__}: {exc}") if isinstance(exc,ValueError) else type(exc).__name__,file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
