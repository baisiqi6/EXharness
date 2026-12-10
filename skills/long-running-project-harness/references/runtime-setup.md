# 运行层设置

初始化、维护或退役可选 runtime harness 时读取。存储位置见 [storage-and-recovery.md](storage-and-recovery.md)，执行规则见 [workflow.md](workflow.md)。

## 协议层与运行层

`deployment_profile` 支持 `github-first`、`standalone`、`coordinate-managed`。配置缺失时，实例脚本按 `standalone` 兼容读取。
成熟 GitHub 项目可以在项目约定中声明 `github-first`，保留精简的 `AGENTS.md`、架构/领域地图、`progress.md`
和按风险需要的任务证据，以 GitHub Issues/PRs 管理任务。新项目可省略整个本地账本，包括 checklist、
`events.jsonl`、`current/*`、四种 packet 和 `harnessctl`。

- `standalone` 显式启用文件账本后，使用 `harness-checklist.json`（兼容 `mvp-checklist.json`）、
  `events.jsonl`、任务计划和四种 packet，并可用 `harnessctl` 刷新状态、校验和管理本地 lease。
- `coordinate-managed` 由 Coordinate DB 管理 assignment、lease 和 receipt，按受控流程保留它消费的文件与必要投影。

运行层的职责不是取代协议层，而是把协议层里已经落盘的事实，转换成新 session 可以稳定消费的入口。

## 从 Standalone 毕业或降级到 github-first

1. 核对本地 `doing` 和 active lease。切换前结清或与当前 owner 完成交接并释放活动租约，把未完事项登记到 GitHub Issues，
   保留原 ID、范围、负责人和计划或证据链接。
2. 经人类明确授权后更新项目 `AGENTS.md`，声明采用 `github-first`，以 GitHub Issues/PRs 为任务权威。
   写明新会话停止用 `harnessctl` 登记本地 item 或生成 packet，开工和收口从相应 Issue/PR 接续。
3. 如保留 `harness-config.json` 来声明 profile、配置验证命令或检查少量关键目录，将 `deployment_profile`
   改为 `"github-first"`。按需启用 `consistency` 时，以 `record.path` 绑定现有文档，替换旧的 `record.item` 绑定。
4. **退役前校验（删除旧文档、旧任务目录或旧脚本前必查）**：
   - **排查代码、报错文案与测试引用（完整路径 + 分段拼接路径）**：先用 `git grep` 排查源码、报错文案、样式注释、辅助脚本与测试是否硬编码引用待删路径；不要只搜完整路径（如 `docs/project-harness/tasks/`），还要同步排查 `path.join("docs", "project-harness", ...)` / `Path("docs") / "project-harness" / ...` 等**分段拼接路径**，防止误删仍在被生产代码或测试读取的 golden、manifest 或 fixture 资产。
   - **同步清理 CI 与自动化绑定**：排查 `.github/workflows/` 及本地脚本中绑定的旧 `harnessctl validate` / `doctor` / `session-init` 或旧账本测试步骤，随迁移一并移除或切换为项目现役检查。
5. **受控退役与全仓测试兜底**：再次确认无活跃 `doing` / active lease 且待删资产引用已清零后，按项目授权整套退役停更的 `harness-checklist.json`（含旧名 `mvp-checklist.json`）、`events.jsonl`、`current/*`、已完结的历史 `tasks/`、派生状态和旧账本脚本（保留仍在被代码消费或仍需审计/回滚的证据）。核对新会话入口与现有自动化都指向 GitHub；**清理后必须运行全仓测试**确认无断链或误删再提交，历史内容由 Git 历史自然保留。

## 运行层能力边界

当前脚本是 file-backed protocol runtime，不是 coordinator、runner 或可靠消息系统。

脚本能做：读取和校验 harness 文件；领取、续租、释放本地 owner/lease 护栏；生成 handoff/review/blocker/closeout packet；追加本地 `events.jsonl` 事件日志并打印可见 header；从 source-of-truth 文件派生 `harness-state.json`。

脚本不能做：跨主机强一致锁或原子化多 clone 写入；Discord/KOOK 发布确认 / 失败补发 / 消息 id 绑定 / 可靠 outbox retry；GitHub branch protection / PR 创建 / CI 监听 / merge policy；远程 runner 调度 / job retry / 超时恢复 / agent 进程管理。

如果项目需要这些能力，使用 Coordinate-managed 部署形态；不要把职责塞进 skill 脚本。

## 协议与 runtime 实现

本 skill 维护的是**协议**：谁负责什么、任务怎么流转、状态怎么落盘、交接怎么留痕。协议本身不规定 runtime 面怎么推进任务——那是 agent 执行层的事，由用户根据场景自选。常见的 runtime 实现从轻到重：

- **当前 agent 自身的 subagent**（最轻量）：很多 agent client 自带 subagent/agent team 能力。如果任务只用当前这一种 agent 就能完成、不需要跨 agent 生态，直接用 agent 自身的 subagent 推进即可，不需要任何外部 skill 或服务。本 harness 只负责把项目状态、任务分工和交接记录落盘。
- **`invoke-coding-agents` skill**（结合其他 agent 的强项）：当任务需要调用当前 agent 之外的 coding agent（Claude Code / Qoder / OMP / Codex 等），用它把外部 agent 进程拉起来、监督和验收。它和本 skill 是平级的独立 skill，只在需要跨 agent 协作时配合使用。
- **多 agent 编排 workflow 引擎**：用声明式 workflow 编排多个 agent_call 节点（如 Composia 这类项目，把多 agent 协作变成可审计、可恢复的 workflow）。
- **Coordinate 控制面**：需要 durable job、event、lease、receipt 和恢复，但任务由当前 agent、
  Operator 或已有 runner 主动执行时使用。
- **Coordinate + MultiNexus executor 层**：需要自动调用 vendor agent CLI、恢复 provider session
  或跨宿主机执行时，增加 `agentd/adapters`；不要求启用消息平台。
- **完整 MultiNexus bridge**（最重）：只有需要 Discord/KOOK、多 Bot 和可见协作时才启用。

**关键**：本 skill 不绑定任何一种 runtime 实现。用户可以只用最轻的 subagent，也可以组合多种。选择依据是任务复杂度、是否跨 agent 生态、是否跨主机——而不是本 skill 的要求。本 skill 的职责始终只是：让协议事实落盘、可恢复、可审计。

## 机器可读状态

使用 checklist runtime 且需要频繁切 session / agent 时，可以在 harness root 下生成 `harness-state.json`。它是协议层的派生镜像。推荐至少包含 `project`、`harness_root`、`generated_at`、`current_status`、`current_item`、`checklist_summary`、`paths`、`commands`、`workflow_summary`、`recent_events`、`open_risks`。

模板见 [harness-state-template.json](harness-state-template.json)。推荐由 repo-local 脚本刷新，session 开头先刷新一次，把它当作“给新 agent 的最快入口”，而不是唯一入口。

## Harness Config

实例 runtime 可通过 `harness-config.json` 保存项目配置。`github-first` 可省略该文件，在显式声明 profile、保存验证命令
或按需对少量核心目录运行 `consistency` 时才使用。漂移检查与 PR 检查默认关闭。配置字段包括：

- `deployment_profile` 选择 `github-first`、`standalone` 或 `coordinate-managed`，脚本缺省兼容 `standalone`。
- `commands`: `typecheck`、`test`、`build` 或其他验证命令；不存在时脚本可尝试从 `package.json` 推断。
- `runtime.session_init_commands`: session-init 默认运行哪些 command key。
- `runtime.lease_ttl_minutes`: owner lease 默认过期时间。
- `git.base_branch`: 多主机协作的默认 base branch。
- `git.branch_namespace`: agent 分支命名模板，例如 `agent/{owner}/{item_id}`。
- `message_bus.event_log`: 本地 `events.jsonl` 路径。Standalone 下它不是可靠 bus outbox；Coordinate-managed 下它只能是 fallback/export。

模板见 [harness-config-template.json](harness-config-template.json)。不要在通用模板里硬编码 `pnpm`。

[PR ↔ Issue 关联检查](pr-issue-link-check.md) 的 `check_pr_issue_link.py` 是可独立运行的可选脚本，
只使用 Python 标准库，无需 `harnessctl` 或本地 checklist。

## 确定性 Session Init

启用 Standalone 文件 runtime 后，可使用以下统一入口。

```bash
scripts/harness/harnessctl session-init
```

它推荐至少做：确认当前工作目录和 harness root；刷新 `harness-state.json`；读取当前 checklist、`progress.md`、`current/task_plan.md` 的最小摘要；执行 checklist 校验；运行 `harness-config.json` 中配置的最小回归检查；如果发现环境已坏，优先暴露这个事实，而不是直接开始新功能。

`github-first` 新项目直接使用现有测试入口。若过渡期已有更新后的 `session-init` 脚本且配置显式选择了
`github-first`，该命令显示 GitHub 任务权威，执行只读 worktree 发现和配置中选中的回归命令，跳过 checklist 读取、校验与状态刷新。

session-init 还会做一次只读的 `git worktree list --porcelain -z` 发现（issue #12）：当 current item 有 `workflow.branch` 时，从 Git 已有事实中定位该 branch 的活跃 worktree —— 唯一可用匹配输出 `Active item worktree: <path>`（非当前 worktree 时附 switch recommendation）；0 匹配或多匹配输出明确 WARNING，绝不猜测路径、绝不创建/切换 worktree；prunable 或 path 已不存在的 entry 永远不会被称为 active，locked entry 会标注但仍可定位。Git 不可用（非 Git 项目、git 缺失、非零退出或发现异常）时保持原有行为，发现结果只作为 ephemeral 诊断输出，不写入 state，也不改变 session-init 的失败语义。

注意：这是 runtime harness，不是 orchestration system；作用是让新 session 有确定性开头，不是自动替用户做所有决策。脚本可以提供本地 lease 护栏，但跨主机的全局互斥仍应由 coordinator 或 Git/GitHub workflow 执行。

## 运行层脚本模板

当用户需要为实例仓库补运行层时，可以从 skill 的脚本模板生成实例脚本。模板在 [references/scripts/](scripts/) 下，采用完形填空式设计：固定逻辑写死，项目特定部分用 `{{占位符}}` 标记。

核心占位符：`{{HARNESS_ROOT}}`、`{{PROJECT_ROOT_DEPTH}}`、`{{SCRIPTS_DIR}}`、`{{PROJECT_NAME}}`。

源码与正式记录一致性检查可按需启用，见 [consistency](consistency.md)。`github-first` 的 `drift` 和 `remind`
可使用 `record.path` 独立运行。基于本地 item 的 `reconcile --item` 与 handoff packet 在此 profile 下停用。
四个入口共用 `consistency_cli.py`、`consistency_core.py`、`consistency_snapshot.py`；
`consistency_handoff.py` 接入现有交接生命周期。实例化或升级时将这些文件与原 runtime 一起核对，
不要只复制新 `harnessctl`。旧项目不会因 skill 升级自动安装 hook 或启用 coverage。

实例化文件 runtime 时，先确定 harness root 和脚本放置深度。复制模板并替换占位符，按项目需要填写 `harness-config-template.json`，再运行 `validate_checklist.py` 校验账本。

可用模板：`harnessctl`、`harness_common.py`、`build_harness_state.py`、`session_init.py`、`activate_item.py`、`workflow_transition.py`、`sync_current_from_item.py`、`checklist_items.py`、`prepare_handoff_packet.py`、`prepare_review_packet.py`、`prepare_blocker_packet.py`、`prepare_closeout_packet.py`、`validate_checklist.py`。

`validate_checklist.py` 完全通用，同时存在于 skill 目录 `scripts/validate-checklist.py` 与模板目录 `references/scripts/validate_checklist.py`。

```bash
python3 "$CLAUDE_SKILL_DIR/scripts/validate-checklist.py" path/to/checklist.json
```
