---
name: long-running-project-harness-github-collaboration
description: Apply the EXharness GitHub collaboration profile before implementation and during PR delivery, especially when peer Operators share a repository across hosts. Covers semantic overlap, cooperative claims, shared-account identity, and GitHub versus runtime authority; does not require Coordinate or add a task tracker.
---

# GitHub 协作 profile

本模块定义 EXharness GitHub 协作的前置检查和认领规则，供父入口、session prompt 和开工模板引用。

## 适用条件与轻量例外

项目明确采用 GitHub Issue/PR 作为工作协调入口时适用，尤其是多个平级 Operator 或宿主机
共同维护同一仓库。风险模式仍单独选择：ordinary 不免除适用的 GitHub 协作检查，GitHub
协作也不自动升级 high-risk。普通单 Operator、单 session、无需协作或恢复的小任务不因此
强制建 Issue/checklist；无 GitHub 的 Standalone 项目继续使用自己选定的稳定任务 ID。

已分配的 Worker 不重复创建 Issue 或冒充另一位 Operator 认领；它应核对任务包中的 Issue、
负责 Operator、分支/基线、范围和当前远端冲突。证据缺失/漂移时请派发 Operator 补齐，完成
之前只做不改变产品的分析。另一宿主机的 Operator 是平级维护者，不因共享账号成为本会话的 Worker。

## 开工前置检查

在产品代码编辑、派发实现 Worker 或进入实现工作树开工前完成以下检查。只读调查和准备计划
可以先做。恢复任务时核对现有认领，不重复登记。

1. **识别重叠。**读取相关 Issue、评论/认领和 PR，按用户问题、症状/配置/函数关键词及修改
   范围搜索；不能只搜 Issue 编号。对相关命中核对当前 head、具体行为与 owner 范围。
   外部社区独立候选再按 [候选准入指南](../../references/candidate-collision-check.md) 留下
   shortlist、实现前、发布前三阶段证据。内部已有任务的协作也必须做语义查重，但不机械套用
   全仓候选筛选仪式。
2. **选择工作归属。**先核验对应 Issue 仍为 open，再复用；若已关闭，检查关闭理由、关联
   合并和当前问题是否仍存在，由负责 Operator 决定授权重开或登记有明确差异的新问题，不能
   根据旧本地 todo 直接认领/继续实现。已修复则停止原修复计划。有 active PR/人工认领时
   先协作，或明确不重叠的独立范围。没有对应项时，在已有授权内创建 Issue。当地 checklist 显示 todo、无 assignee
   或无关联标签均不能单独证明无人施工；owner/范围冲突未解决前不重复实现。
3. **登记并读回认领。**自维护仓按项目约定公开登记 Operator、范围、基线/分支与验收标准，再读回确认。
   **自维护多宿主机共享仓**须在公开 Issue 留认领评论供平级维护者协调。
   共享账号时用已确认的逻辑 host、agent、角色标识区分认领，保护私有 hostname、IP 和 session。
   已有有效认领直接复用。缺少公开写入权限或授权时，准备认领内容并报告缺口。
   **第三方外部开源社区仓**优先遵守上游 `CONTRIBUTING`。限制评论噪声或 AI 参与时，不主动发认领评论
   （如 `I'd like to work on this`），在本地任务工件留存碰撞检查结果。维护者要求认领或确需设计对齐时，再按上游流程沟通。
4. **进入隔离实现。**使用该 writer 的 branch/worktree；将 Issue 与唯一 task plan 关联。
   目标仓库的 `AGENTS.md` / `CONTRIBUTING.md` 优先于 EXharness 默认约定，包括分支命名
   （如禁止斜杠或 `codex/`、`fix/` 前缀）、PR 标题或模板、人工撰写 PR 正文及 AI 披露要求。
   已获授权且需要创建 fork 时，非交互 shell 使用 `gh repo fork <owner>/<repo> --default-branch-only --clone=false`，
   省略 `--clone=false` 可能因向 `/dev/tty` 询问是否克隆而挂起。
   首次向第三方外部开源社区仓贡献时，在首个 PR 合入前默认单发（`WIP=1`），GitHub API 不暴露
   仓级每贡献者 open PR 上限；待首单合入后再评估并行。
   若启用 checklist，单仓库 Issue `#123` 对应稳定 ID `issue-123`，多仓库由项目明确 namespace。
   普通任务不会仅因存在 Issue 就必须创建 checklist 或 lease。
5. **交付并刷新。**向外部或公开仓库 `commit`/`push` 前，先核对 `git config user.name` /
   `user.email` 与目标 GitHub 账号一致（例如与 `gh api user` 或 `<id>+<login>@users.noreply.github.com`
   对齐），避免把本机占位身份（如 `operator@local`）写进公开历史。发版频繁的仓库在 `git rebase`
   后，即使 Git 报零冲突，推送前也应通过 `git diff <base> -- CHANGELOG.md`（或同类汇总文件）
   复核条目落点，防止三方合并静默滑落到已发布版本节。push/PR 前刷新相关工作状态，创建关联 PR
   并按项目约定使用 `Closes #123` 等关系。review、CI、冲突和合并门槛由 PR/项目流程承载。
   向外部仓库创建 PR 后短延时（约 15–30 秒）只读回读 PR 的 state、labels 与新评论，核对 CLA、
   模板门禁或准入工作流等自动检查的即时反馈，避免误标为正常审查中。
   首次外部贡献者的 GitHub Actions 若需维护者审批，回读出现 `statusCheckRollup: []` 且 `state: OPEN`、
   无异常标签或自动关单评论属正常等待态。
   Mac/Windows 等平台的验收分别留证，一端通过不冒充另一端通过；认领、push、merge、发布权限
   不互相推导。

认领内容与公开交付遵循 [GitHub agent provenance](../github-agent-provenance/SKILL.md)。
provenance 仅说明实际来源，不产生 mutation authority。详细 plan/review/raw evidence 保留在
任务证据中；Issue 只留可供其他维护者协调的摘要与 locator。

## GitHub 与运行方式的组合

GitHub Issue 保存需求、repo-scoped identity 和 cooperative claim，PR 保存代码、CI 与 review。
它们不提供数据库级 hard lock；认领后仍需处理并发和新的远端变化。

只有多人维护同一仓库时才按需启用默认关闭的 [PR ↔ Issue 关联检查](../../references/pr-issue-link-check.md)。
该 lint 仅检查引用语法，不增加 GitHub API 调用、registry 或锁。

- **`github-first`** 以 Issues/PRs 为任务权威，ordinary 和 high-risk 均在此协调。high-risk 保留任务级独立方案、
  备份哈希、审查与执行回执。新项目无需创建本地 `harness-checklist.json`、`events.jsonl`、`current/*`、`harnessctl`
  或四种 packet。`harness-config.json` 可省略，仅在声明 profile、配置验证命令或按需对少量核心目录运行
  `consistency` 时加入。漂移检查与 PR 检查默认关闭。已有文件账本见
  [从 Standalone 毕业或降级到 github-first](../../references/runtime-setup.md#从-standalone-毕业或降级到-github-first)。
- **Standalone**：需要 item 时使用 `harnessctl add-item` / `update-item`，已有 runtime 的
  accept/start/lease/closeout 仍按 [workflow](../../references/workflow.md) 执行。
- **Coordinate-managed**：GitHub 认领与 runtime assignment 各自满足；使用 Coordinate 的
  lifecycle/combined-create/mirror 入口，不裸改 checklist/DB，不用 GitHub assignee 绕过 lease
  或 receipt。实际操作按已安装的 `coordinate-operator` 对应模块；模块不可用时报告缺口，
  不退回未经授权的 Standalone mutation。

三种 `deployment_profile` 平级，配置缺省时实例脚本兼容 `standalone`。GitHub 协作规则也适用于
使用文件 runtime 或 Coordinate runtime 的 GitHub 项目。

使用文件账本时，分支中的 checklist 是 merge candidate，main 上的 checklist 是已接受的 canonical snapshot。
其他 clone 的工作状态以远端 Issue/PR 与相应 runtime authority 核验，不把本地副本当全局锁。

合并时，两个不同 Issue 的节点可以共存；Git 无文本冲突也仍需 validator 检查 duplicate ID。
同一 ID 的 title、acceptance 或计划语义不同则停止合并，由 reviewer 对照 Issue 核对；不能
静默覆盖、重编号或创建第二份 checklist。本模块不向 runtime 增加 GitHub API、registry 或锁。
