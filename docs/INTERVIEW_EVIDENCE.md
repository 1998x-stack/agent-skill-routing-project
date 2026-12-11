# 面试证据索引 / Interview evidence

## 90 秒口述

我搭建的是一个可验证的 Agent Skill 路由优化实验工程，核心问题是多个 Skill 共享操作但承担不同业务职责，单纯看关键词容易选错。首先实现六个可执行 Skill 和 SQLite 业务沙箱，真实模型通过原生 Tool Calling 进行多轮发现与激活。为了降低优化反馈成本，我复用同一个 Agent Loop，在首次有效激活之前截断业务执行，并冻结前置工具和元数据。随后把真实错例按交付目的、对象状态、任务阶段和分析范围分簇，生成带证据的竞争性假设，单独提出修改方向，再生成精确 Description Patch，机械校验和语义审校后进行目标、保护例和全量配对回归。多轮优化使用逐请求覆盖的互补候选池；候选合并必须重新审校、实测。最后将归因和优化经验分开存储，只在优化器检索中使用，并通过独立 Holdout 与完整业务执行控制最终验收。目前七阶段工程与离线测试已完成，真实 API 实验和独立人工审核仍未执行，我不会把原文的准确率作为自己的结果。

## 可核验工程证据

| 阶段 | GitHub Actions | 实际工程测试数 / 每版本 | 面试展示重点 |
|---|---|---:|---|
| 01 | [48737641283](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48737641283) | 17 | 原生 tool loop、授权、SQLite |
| 02 | Phase 02 文档中的 CI 链接 | 34 | prefix parity、first-route 截断 |
| 03 | Phase 03 文档中的 CI 链接 | 49 | 证据引用、竞争假设 |
| 04 | [48743606832](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48743606832) | 75 | 600 字符、精确 patch、语义审校 |
| 05 | [48746049384](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48746049384) | 94 | 保护例、配对、2x2 因子 |
| 06 | [48755687977](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48755687977) | 109 | Pareto-inspired coverage、DAG |
| 07 | [48757240094](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48757240094) | 124 | 生命周期、独立验收 |
| Audit | [48762299485](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48762299485) | 133 | 重放验收、依赖锁定、反篡改 |

## 实测后补充的证据表（目前不得填造数值）

- baseline: snapshot hash, model response identifier, actual cases/repeats, complete coverage, single-run/majority accuracy, usage.
- diagnosis: real miss run IDs, exact competing evidence and counterexample, distinguish hypothesis from demonstrated effect.
- rewrite: reviewed candidate hash, exact before/after, diff and changed character count.
- regression: target/critical/full outcomes, repair and regression counts, ablation effects, incomplete pairs.
- search: same limits, actual spend, coverage frontier and fresh merged score; never report union as real accuracy.
- memory: OFF/ON exposure, attempts to improvement, actual cost and validation outcomes.
- holdout: predeclared manifest hash, independence attestation, full successful/failed state assertions and answer review.

## 关键技术决策与追问

1. 为什么不做单轮分类？发现 Skill 和读取描述是多轮真实交互，必须保留模型和原生工具协议。
2. 为什么不直接优化系统提示词？候选实验只改变描述值，其他变量被冻结，执行权限由独立工具层决定。
3. 为什么使用精确配对？区分修复与退化，并保护高风险业务；三次多数并不代表统计显著性。
4. 为什么保留低总分候选？逐请求覆盖集合不同；互补价值不等于合并有效。
5. 为什么不用记忆直接路由？历史经验可能过期、错误或含不可信指令；只作为优化器建议并重新核验。
6. 为什么最终还要执行完整 Agent？首路由只验证入口，不能证明工具操作、业务状态和答案正确。审计增加了使用记录响应离线重放真实业务逻辑的独立检查。

原面试 PDF 已在本地重新核验 SHA-256：f9cb0643277000b381ac9af34d8c8051ecaafd6726452700c3d7b58b3dacb703。目标路径 docs/assets/agent-skill-routing-interview.pdf；当前二进制未上传。不得伪造原文的 31/34 或自己的生产成绩。
