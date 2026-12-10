---
name: long-running-project-harness
description: Use when the user asks to use EXharness, requests a long-running project harness, persistent project plans, cross-session recovery, multi-agent handoffs, or clean-room project discipline, or continues a project already using this protocol. Ordinary coding tasks alone do not trigger project harness initialization.
---

# Long-Running Project Harness（EXharness）

让项目在跨 session、跨 agent 工作中可恢复、可审阅、可交接。本入口只保留跨场景约束和路由；
细节在实际操作前按需读取，不一次性加载所有模块。
用户说“使用 EXharness”时从本入口开始，按当前任务需要选择后续模块。

## 适用范围

用户要求长期 harness、持久计划、跨会话/多 agent 交接、clean-room 重建，或继续已有 harness 时使用。
简短解释、单文件小改动、普通多步骤任务不因此强制建立 harness。

## 核心边界

- 一个任务只有一个 canonical plan；`current/*` 是指针/恢复缓存，`harness-state.json` 是派生镜像。
- `deployment_profile` 有三个平级选项：`github-first` 以 GitHub Issues/PRs 为任务权威，
  `standalone` 显式启用本地文件账本，`coordinate-managed` 由 Coordinate DB 持有 assignment/lease/receipt 权威。
  本地 checklist、聊天记录和 assignee 都不能单独证明跨 clone 没人施工。
- Operator、Worker、Reviewer 的职责和权限分开；同仓库的另一位 Operator 是平级维护者，
  只有明确的有界委派才建立上下级关系。详见 [执行与角色协作](references/workflow.md)。
- 只使用 `ordinary` / `high-risk` 两种风险模式；模式、运行方式、协作方式分别判断。
- 测试通过、审查通过、用户授权、合并、部署和平台验收是不同事实，不相互替代。
- 不覆盖其他 writer 的修改或 active lease；每个并行 writer 使用独立 branch/worktree。
  仓库级工作区边界（canonical checkout、清理/备份授权、发布 SHA 核对）见配套 skill
  `git-workspace-governance`（可选；未安装时按本 skill 的 branch/worktree 边界执行）。
- 产品代码、CLI/schema 与 runbook 是实例事实；本 skill 维护可泛化协议，不复制运行时手册，
  不增加 Issue tracker、分布式锁或第二套运行账本。用户当前明确要求优先，既有有界授权持续有效。

## 开始任务：先判断三个维度

读取当前项目规范、请求范围和必要的 Git/harness 状态，再按下列条件选择路径。使用工程方法前，先按[从任务节点接续](references/storage-and-recovery.md#从任务节点接续)定位任务记录。
不要因为普通任务可直接实现，就跳过适用的协作前置检查。

| 维度 | 判断与动作 |
| --- | --- |
| 风险模式 | 可逆、低风险任务用 ordinary。生产/部署/删除/迁移、身份权限与 secret、持久 authority、租约并发、崩溃恢复或跨主机真实副作用用 high-risk；详见 [workflow](references/workflow.md)。普通多人协作本身不升级风险。 |
| 运行方式 | 成熟 GitHub 项目默认推荐 `github-first`，以 Issues/PRs 管理任务，仓库保留精简的 `AGENTS.md`、架构/领域地图和 `progress.md`。无 GitHub、纯离线长项目或早期 Greenfield 可选 `standalone`，启用本地 checklist、`events.jsonl`、packets 和 `harnessctl`。`coordinate-managed` 保留 Coordinate DB 的 assignment/lease/receipt 权威。旧配置缺省兼容 `standalone`，见 [运行方式边界](references/workflow.md#运行方式边界)。 |
| 协作方式 | 项目采用 GitHub 协作 profile 时，**在实现前**读取并执行 [GitHub 协作子 skill](subskills/github-collaboration/SKILL.md)。多个维护者/宿主机共用该仓库时尤其不能省略；具体适用条件、查重/认领步骤和 Worker 例外只在那里定义。 |

`github-first` 按需留存任务级计划、备份哈希和执行回执，不创建或维护 `harness-checklist.json`、
`events.jsonl`、`current/*`、`harnessctl` 或 handoff/review/blocker/closeout packet。
`consistency` 漂移检查和 PR 检查默认关闭，由项目按需启用。

若项目协作约定不明确且存在平级维护者，先只读核对远端相关工作和项目规范，确认协作范围后再实施；
不要从“本地没有 doing item”推导共享仓库无人负责。普通单 Operator、单 session、无协作/恢复需求的
小任务继续走轻量路径，不强制创建 Issue、checklist 或 runtime。

## 按需加载

只加载当前动作需要的模块，跨领域任务按执行顺序逐个读取。

| 当前动作 | 读取 |
| --- | --- |
| GitHub 多维护者/多宿主机开工、查重、认领、PR 交付 | [GitHub 协作](subskills/github-collaboration/SKILL.md) |
| 多人维护仓库按需启用 PR ↔ Issue 关联检查 | [PR 关联检查](references/pr-issue-link-check.md) |
| 模式选择、角色/委派、任务开始/恢复/阻塞/收口 | [workflow](references/workflow.md) |
| 存储布局、canonical plan locator、跨 session 恢复、退役与压缩 | [storage-and-recovery](references/storage-and-recovery.md) |
| 初始化或维护可选 runtime、session-init、脚本实例化 | [runtime-setup](references/runtime-setup.md) |
| 已初始化的 Standalone 项目停用本地账本 | [从 Standalone 毕业或降级到 github-first](references/runtime-setup.md#从-standalone-毕业或降级到-github-first) |
| 源码与正式记录漂移、提交/CI 门禁、旧项基线与对账 | [consistency](references/consistency.md)；项目明确采用后启用 |
| 登记 checklist、改 mode、理解校验/兼容行为 | [checklist-contract](references/checklist-contract.md) |
| 已启用 runtime，需生成或审查 packet、写 verdict 或关闭 item | [events-and-packets](references/events-and-packets.md) |
| 产品方向、部署边界或新风险类别变化 | [scope-review](references/scope-review.md) |
| 选择审查上下文与审查方法 | [reviewer-strategy](references/reviewer-strategy.md) |
| 外部产品启发下的 clean-room 约束 | [clean-room-rules](references/clean-room-rules.md) |

模板在确定对应流程后再读：[项目文件](references/planning-files-template.md)、
[任务计划](references/task-plan-template.md)、[review](references/review-template.md)、
[blocker](references/blocker-template.md)。初始化/使用 runtime 的 session 可采用
[coding prompt](references/prompts/coding-prompt.md)；它不是所有 ordinary 任务的默认仪式。

## 最小执行闭环

1. 确认当前范围、三个维度和已有授权，先完成适用的 GitHub 协作前置检查。
2. 读取唯一当前计划和必要证据；由持有 authority 的 Operator 安排工作，Worker 核对分配范围。
3. 在自己的隔离范围内实现，运行与改动相称的验证，按需独立审查。
4. 保存实际结果、剩余问题和下一步；启用 runtime 时按对应 lifecycle 收口，遵守 packet/freshness 约束。

ordinary 可以只保留任务说明、实现、验证和必要审查；不强制 item、lease、packet、events 或 session-init。
所有 profile 的 high-risk 任务都要有独立方案、备份与回滚路径、独立审查、有界用户授权、
可核验的执行回执，并分别记录验证、审查、授权、合并、部署与平台验收。`github-first` 用任务级最小留证满足这些要求。
启用 runtime 时另按对应契约执行生命周期、审查新鲜度及恢复要求。缺少模式的 legacy item 由 runtime 按 high-risk 处理。

范围扩大、owner 冲突、authority 不足或事实无法核验时，先记录具体缺口与可继续的独立工作；
不要静默接手、把未执行的检查写成通过，或为跨过阻塞而修改规则。

## 可选集成（非依赖）

| 能力 | 示例（如已安装） | 未安装时 |
| --- | --- | --- |
| 设计、任务拆解、调试与审查 | `coding-orchestrator`、`brainstorming`、`writing-plans`、`planning-with-files` | 使用项目规范、现有工具与本 skill 的计划和审查模板 |
| 外部 agent 进程与 session 管理 | `invoke-coding-agents` | 使用项目已有执行入口 |
| Coordinate 操作 | `coordinate-operator` | 使用项目已授权的 managed 入口，缺少入口时报告阻塞 |

GitHub 发布时按协作子 skill 的 provenance 路由声明真实来源；不把 provenance 当授权。

结束时简要报告变更、验证、当前状态与下一步。详细轨迹留在任务证据中，不塞回父 skill。
