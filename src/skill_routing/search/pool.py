"""Immutable content-addressed DAG and deterministic per-instance frontier."""
from dataclasses import dataclass

from skill_routing.diagnosis.bundle import require
from skill_routing.evaluation.regression import pair_reports
from skill_routing.harness.snapshot import digest


@dataclass(frozen=True)
class Node:
    candidate_hash: str
    parents: tuple
    metadata: tuple
    correct: frozenset
    safe: bool
    status: str
    evidence_ref: str
    cost_calls: int

    def text(self):
        return dict(self.metadata)

    def record(self):
        return {"candidate_hash":self.candidate_hash,"parents":list(self.parents),"metadata":self.text(),
                "correct_cases":sorted(self.correct),"safe":self.safe,"status":self.status,
                "evidence_ref":self.evidence_ref,"cost_calls":self.cost_calls}


class Pool:
    def __init__(self,cases,environment_hash):
        self.cases=frozenset(c["case_id"] for c in cases)
        self.environment_hash=environment_hash
        self.nodes={}
        self.root=None

    def add(self,metadata,parents,report,*,safe,status,evidence_ref,cost_calls):
        h=digest(metadata)
        require(h not in self.nodes,"duplicate candidate content")
        require(report["candidate_hash"]==h and report["environment_hash"]==self.environment_hash,"node evidence mismatch")
        rows=report["metrics"]["per_case"]
        require(len(rows)==len(self.cases) and {r["case_id"] for r in rows}==self.cases,"node case scope mismatch")
        require(not safe or all(r["complete"] for r in rows),"incomplete node cannot be safe")
        require(len(set(parents))==len(parents) and all(x in self.nodes for x in parents),"unknown or duplicate parents")
        if not self.nodes:
            require(not parents,"root cannot have parents")
            self.root=h
        else:
            require(bool(parents),"nonroot needs parents")
            require(all(self.nodes[x].safe or x==self.root for x in parents),"unsafe parent")
        node=Node(h,tuple(parents),tuple(sorted(metadata.items())),frozenset(r["case_id"] for r in rows if r["correct"] is True),
                  safe,status,evidence_ref,cost_calls)
        self.nodes[h]=node
        return node

    def frontier(self):
        nodes=[n for n in self.nodes.values() if n.safe]
        # Identical coverage retains cheapest then lexical hash; strict superset dominates.
        unique={}
        for n in sorted(nodes,key=lambda x:(x.cost_calls,x.candidate_hash)):
            unique.setdefault(n.correct,n)
        return sorted([n for n in unique.values() if not any(n.correct<m.correct for m in unique.values())],
                      key=lambda n:(-len(n.correct),n.cost_calls,n.candidate_hash))

    def champion(self):
        root=self.nodes[self.root]
        eligible=[n for n in self.nodes.values() if n.safe and n.status=="champion_eligible" and len(n.correct)>len(root.correct)]
        return min(eligible,key=lambda n:(-len(n.correct),n.cost_calls,n.candidate_hash),default=root)

    def union(self):
        return frozenset().union(*(n.correct for n in self.frontier()))

    def choose_mutation(self,strategy,attempted):
        require(strategy in ("greedy","complementary"),"unknown strategy")
        champ=self.champion()
        nodes=[champ] if strategy=="greedy" else self.frontier()+[champ]
        unique={n.candidate_hash:n for n in nodes}
        choices=[n for n in unique.values() if n.candidate_hash not in attempted and n.correct!=self.cases]
        # Complementary parents prioritize coverage beyond the champion.
        return min(choices,key=lambda n:(-len(n.correct-champ.correct),-len(n.correct),n.candidate_hash),default=None)

    def choose_merge(self,attempted):
        root=self.nodes[self.root]
        nodes=self.frontier()
        choices=[]
        for i,a in enumerate(nodes):
            for b in nodes[i+1:]:
                key=tuple(sorted((a.candidate_hash,b.candidate_hash)))
                if key in attempted or not a.correct-b.correct or not b.correct-a.correct:
                    continue
                merged=merge_metadata(root.text(),a.text(),b.text())
                if merged is None or digest(merged) in self.nodes or digest(merged) in key:
                    continue
                choices.append((len(a.correct|b.correct),key,merged))
        return min(choices,key=lambda x:(-x[0],x[1]),default=None)


def merge_metadata(base,a,b):
    require(set(base)==set(a)==set(b),"merge catalog mismatch")
    result={}
    for s,v in base.items():
        if a[s]!=v and b[s]!=v and a[s]!=b[s]:
            return None
        result[s]=a[s] if a[s]!=v else b[s]
    return result


def assess(root_report,report,cases,parent_reports=()):
    targets=[c["case_id"] for c in cases]
    pair=pair_reports(root_report,report,cases,targets)
    if not pair["complete"]:
        return False,"blocked_incomplete",pair
    if pair["critical_failures"] or pair["protected_regressions"]:
        return False,"rejected_protection",pair
    for parent in parent_reports:
        if parent["candidate_hash"]==root_report["candidate_hash"]:
            continue
        comparison=pair_reports(parent,report,cases,targets)
        if not comparison["complete"] or comparison["critical_failures"] or comparison["protected_regressions"]:
            return False,"rejected_parent_protection",pair
    return True,"champion_eligible" if pair["majority_delta"]>0 else "safe_nonchampion",pair
