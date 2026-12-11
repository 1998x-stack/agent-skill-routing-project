# Interview guide / 面试复习

Reference material is the previously generated 12-page Chinese PDF, Agent_Skill_Routing_面试技术讲解手册.pdf (636167 bytes; SHA-256 f9cb0643277000b381ac9af34d8c8051ecaafd6726452700c3d7b58b3dacb703). Intended repository path: docs/assets/agent-skill-routing-interview.pdf. **PDF upload pending** at design baseline; this Markdown is not a substitute for the binary. If the file is added, verify its hash and update README and this status.

## Seven-stage narrative

1. 问题发现：两个 Skill 都能查数据，但最终交付物不同。路由应区分交付目的、任务阶段、必要输入和职责。
2. 评测建设：真实模型和多轮 Agent Loop 不变，冻结前置工具返回，首次 Skill 激活即停，避免业务副作用。
3. 错误归因：观察错例、提出竞争假设、关联描述/工具证据，明确修改方向；不声称知道模型内部真实原因。
4. 定向改写：只修改已授权 Description，程序校验实际 Diff 和长度，语义审校防止虚构能力。
5. 回归验证：先目标与保护例，再配对整体回归；三次多数计分，报告单次稳定性、覆盖率和基础设施错误。
6. 候选搜索：保留安全互补候选，合并必须重新测试；理论并集不是实际得分。
7. 经验沉淀：分开归因与修改经验，按冲突结构检索，带反例和适用范围；当前环境重新验证，独立留出及 E2E 验收。

## Spoken overview

“我研究的是 Agent Skill 路由优化。随着 Skill 增加，共享操作会让能力边界模糊。我希望把人工改 description 变成可以验证的工程闭环：先搭建真实业务沙箱与模型调用，再截断首路由降低反馈成本；用错例提出归因假设，按交付目的定向改写，经过能力证据审校和保护例回归；最后用互补候选与经验检索减少重复探索。”

Use past tense only for stages actually implemented and tested by you; otherwise say research/design/plan. The paper's 91.18% is not your own measured result. Discuss actual commit IDs, traces, measured denominators, model versions, negative results and personal contributions after implementation.

## Key questions

- Why first-route rather than classification? Real multi-turn discovery and native tool calls.
- How avoid evaluation gaming? Frozen environment, isolated labels, infra taxonomy, independent holdout.
- Why description not policy? Description guides selection; execution enforces authorization independently.
- How know cause? Hypothesis and controlled intervention, not internal reasoning.
- How prove memory helps? Matched off/on ablation, same budget, measured attempts and unseen performance.
- Why no guaranteed score? Stochastic models, finite development samples, candidate selection bias.
