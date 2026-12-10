# Planning Files Template

这些模板是起点，不是固定框架。使用时保持精简，并根据项目实际情况调整。

## File Ownership

稳定产品规范是项目级 source of truth；task-scoped 文件属于唯一选定的 artifact root。如果
`planning-with-files` 同时启用，它只负责当前任务的战术计划；稳定结论和完成摘要要回写产品 repo，
过程全文不复制回去。

`deployment_profile` 支持 `github-first`、`standalone`、`coordinate-managed`，旧配置缺省兼容 `standalone`。
`github-first` 在 `AGENTS.md` 声明 GitHub Issues/PRs 为任务权威，保留精简的架构/领域地图和 `progress.md`。
high-risk 按需在任务级目录或私有位置保存独立方案、备份哈希、审查与回执。新项目无需创建
`harness-checklist.json`、`events.jsonl`、`current/*`、`harnessctl` 或四种 packet。若同时使用
`$MYHARNESS_ROOT`，`github-first` 下仅用于保存不宜入产品 Git 的私密、大体积或本机恢复材料（如含环境信息的回滚单、
原始 provider session logs、本机备份），不额外维护平行的 `current.md` / `tasks/` / `archive/index.md`。

以下结构是启用文件 runtime 后的 co-located layout 示例。Standalone / Coordinate-managed 的 split layout 把 task-scoped 过程材料（review、receipt、
bootstrap、handoff、archive）放到 `$MYHARNESS_ROOT/projects/<project_id>/`，产品 repo 只保留稳定规范
及当前工具真实消费的最小状态/locator。**active canonical plan 是否随之外置取决于形态**：
Standalone 可以把 active plan 一起放到 `$MYHARNESS_ROOT`；Coordinate-managed 的 active plan 仍留
产品 workspace（`plan_doc` 要求 workspace-relative），`$MYHARNESS_ROOT` 只存过程材料。

推荐补充的任务级结构：

```text
current/
  task_plan.md
  blocker.md
  review.md
harness-config.json
harness-state.json
events.jsonl
tasks/
  mvp-001/
    plan.md
```

其中：

- `tasks/<item-id>/plan.md` 是任务计划正文的规范落点
- `current/task_plan.md` 只保留当前激活计划的指针或摘要
- `harness-state.json` 是从长期文件派生出来的机器可读镜像，不是新的手写 source of truth
- `events.jsonl` 是 append-only 关键事件日志 / outbox candidate，供 coordinator 和 Discord/KOOK adapter 读取；当前脚本不提供发布确认或 retry
- `harness-config.json` 保存 repo-specific commands、lease TTL、branch namespace 和 event log 路径

## scope.md

```markdown
# Scope

## Goal

用 3-6 句话描述产品或工程目标。

## Non-Goals

- 当前明确不做的事情。
- 当前不依赖的系统。
- 不允许从外部项目复制的行为或实现细节。

## Constraints

- Runtime、language、deployment、budget、security 或 clean-room 约束。

## Source Of Truth

- Harness root:
- Tactical planning tool, if any:
- Files that should not be duplicated:

## MVP

- 能证明架构成立的最小 user-visible 或 developer-visible 能力集合。
```

## architecture.md

```markdown
# Architecture

## Modules

- `module-a`: 职责。
- `module-b`: 职责。

## Boundaries

- 每个模块可以 import 什么。
- 每个模块不应该知道什么。

## Execution Model

描述 request、job、run 或 event 的生命周期。

## Storage

描述需要持久化的实体，以及为什么需要。

## Extension Points

只列 MVP 需要，或下一步明确需要的 extension points。
```

## domain-model.md

```markdown
# Domain Model

## Entities

- `Entity`: 职责和核心字段。

## State Machines

- `Status`: 允许的值和状态流转。

## Interfaces

- `Gateway`: 它抽象什么，以及不应该泄漏什么。

## Open Questions

- 现在不应该猜、需要后续确认的决策。
```

## mvp-checklist.json

> **文件名权威规则（U1）**：使用文件账本的新项目采用 `harness-checklist.json`，`mvp-checklist.json`
> 作为 legacy 文件名继续完整可用。runtime 通过唯一 resolver 决定当前 checklist：
> 只有新名、只有旧名都正常读写；两者都没有或同时存在时 fail closed（doctor
> 只诊断 dual authority，不宣布哪份 active）。需要从旧名切换到新名时运行
> `harnessctl migrate-checklist`（只做同目录 rename，不改 bytes，不提交 Git）。
> 不要在普通 read/mutation 下手动二选一。

```json
{
  "project": "project-name",
  "harness_root": "docs/project-harness",
  "updated_at": "YYYY-MM-DDTHH:MM:SSZ",
  "items": [
    {
      "id": "mvp-001",
      "title": "Define core domain model",
      "status": "todo",
      "priority": "p0",
      "owner": null,
      "selected_in_session": null,
      "updated_at": "YYYY-MM-DDTHH:MM:SSZ",
      "dependencies": [],
      "blocked_by": [],
      "blocked_reason": null,
      "acceptance": "Core entities and states are documented and reflected in code types.",
      "verification": "Typecheck passes and domain-model.md matches exported types.",
      "handoff": "Start by comparing the documented model to exported core types.",
      "workflow": {
        "status": "todo",
        "updated_at": "YYYY-MM-DDTHH:MM:SSZ"
      },
      "lease": null,
      "artifacts": {},
      "review": {
        "decision": null
      }
    }
  ]
}
```

允许的 `status`：

- `todo`
- `doing`
- `done`
- `blocked`

`priority` 约定：

- `p0`: MVP 必需。
- `p1`: 重要的下一阶段切片。
- `p2`: 以后有用，但当前不阻塞。

`owner` 约定：

- 开始一个 item 前先设置 `owner`。
- 将 `selected_in_session` 设置为短标识，例如 `codex-2026-05-06-core-types`。
- item 有变化时更新 `updated_at`。
- 只有完成、handoff、decline、阻塞、或主动释放任务时，才清空 `owner`。
- `workflow`、`lease`、`artifacts`、`review` 是兼容扩展字段；老 harness 可以没有这些字段。
- `workflow.status` 记录细粒度阶段：`assigned`、`running`、`handoff_requested`、`blocked`、`unblocked`、`closeout_requested`、`review_approved`、`changes_requested`、`closed` 等。
- `workflow.mode`（`ordinary` / `high-risk`，缺失默认 `high-risk`）是 item 的协议档位；mode-only shape 只允许 `todo + {mode}`，变更只能通过 `update-item --mode`（升级或未开始 legacy 分类；拒绝降级/no-op/done）。
- `lease` 用于避免多 agent 同时抢同一 item；过期后可以被接管，强制接管必须写 reason 并追加 event。
- `workflow.branch` 是当前 item 的工作分支；`artifacts.branch` 保持同值；`artifacts.pr` 是后续交付链接。

校验 checklist：

```bash
# 跨项目直接引用（不需要实例化脚本；legacy 名 mvp-checklist.json 也接受）
python3 "$CLAUDE_SKILL_DIR/scripts/validate-checklist.py" "$PROJECT_HARNESS_ROOT/harness-checklist.json"

# 实例化后使用本地脚本（不传路径时走 resolver）
python3 scripts/harness/validate_checklist.py "$PROJECT_HARNESS_ROOT/harness-checklist.json"
scripts/harness/harnessctl validate
```

### 重要节点登记（add-item / update-item）

Standalone operator 使用 `harnessctl` 新增或调整重要节点。

```bash
# 新增 todo 节点（初始状态固定 todo，priority 默认 p1；--mode 在开工前显式分类）
scripts/harness/harnessctl add-item mvp-004 \
  --title "Implement node handlers" \
  --acceptance "Node handlers pass the configured test suite." \
  --priority p1 \
  --dependency mvp-002 \
  --handoff "Next session starts from current/task_plan.md." \
  --mode ordinary

# 更新已存在节点的允许字段（title/acceptance/priority/plan/verification/handoff/依赖/mode）
scripts/harness/harnessctl update-item mvp-004 \
  --acceptance "Updated acceptance text." \
  --add-dependency mvp-003
```

规则：

- `add-item` 只创建 `todo` 节点；不创建 plan 文件、不自动 start、不写 lease/review/workflow 占位对象。
- `add-item --mode ordinary|high-risk` 写入 mode-only workflow（`{"mode": ...}`）；不传时保持 legacy 无 workflow shape，effective mode 为 high-risk。
- `update-item --mode` 是唯一 `workflow.mode` transition：允许 explicit `ordinary` → `high-risk`、legacy → `high-risk`、未开始的 legacy（coarse `todo`，workflow status 缺失或 `todo`）→ `ordinary`；拒绝 `high-risk` → `ordinary` 降级、已开始的 legacy → `ordinary`、相同 mode no-op 与 `done` item。拒绝时 checklist bytes 不变。
- 只有提供 `--plan` 时才写 plan locator；同一节点不要同时维护 `plan_path` 与 `artifacts.plan` 两个不同值。
- `--plan` 指向的文件必须已存在；Standalone 允许 operator 明确选择 external absolute plan locator
  （这是 operator 选择，不是 containment 安全保证）。
- `update-item` 不能修改 `status`、`owner`、`selected_in_session`、`lease`、`workflow.status`、`review.decision`；
  这些走 lifecycle 命令。未触碰字段与未知兼容字段原样保留。
- `deployment_profile=coordinate-managed` 下裸 add/update fail closed，走 Coordinate 入口；
  `migrate-checklist` 需要显式 `--ack-managed-profile`（只是防误操作确认，不是 authority token）。

### GitHub-backed 团队协作

以 GitHub 协调工作的项目，初始化时在项目 runbook 的开工入口链接
[GitHub 协作子 skill](../subskills/github-collaboration/SKILL.md)，并使用该模块的唯一前置检查。
实例化模板时改为目标环境可解析的 skill 路径或项目规范 locator；不要将包内相对链接照搬到项目。
已有 Issue/PR 的复用、共享账号认领、平级 Operator 和 managed authority 都由该模块定义。
不因普通单 session 工作而强制创建 Issue/item。

通过适用的前置检查后，`github-first` 直接从 Issue/PR 接续。启用 checklist 的 Standalone 项目可登记 `issue-123`，
Coordinate-managed 使用其 lifecycle 入口。保留项目已有 branch namespace 和唯一 canonical plan。

## progress.md

当 `progress.md` 跨阶段里程碑或篇幅明显淹没近期重点（例如约 > 200 行）时，可将早期流水账折叠进下方的
`Milestones (Compacted)` 总表并注明归档基线 commit SHA，只保留近期滚动记录（详见
[storage-and-recovery.md](storage-and-recovery.md)）。

```markdown
# Progress

Harness root:

## Current Status

简短描述项目当前状态。

## Source Of Truth

- Project scope:
- Task authority (GitHub Issues/PRs or checklist):
- Tactical plan, if active:

## Milestones (Compacted, optional)

> Earlier detailed logs archived in Git history before commit `<sha>`.

| Milestone | Scope / Outcome | Baseline Ref |
| --- | --- | --- |
| M1 | 简述阶段目标与落地结果 | `<commit-sha / PR>` |

## Session Log

### YYYY-MM-DD

- Changed:
- Verified:
- Authority / Issue / Checklist:
- Handoff:
- Notes:

## Blockers

- None.
```

## harness-config.json

`github-first` 可省略此文件。需要显式声明 profile、配置验证命令或对少量核心目录按需运行
`consistency` 时，使用 `"deployment_profile": "github-first"`，coverage 以 `record.path` 引用现有文档。
下例用于 Standalone 文件 runtime。

```json
{
  "deployment_profile": "standalone",
  "commands": {
    "typecheck": "python -m mypy src",
    "test": "python -m pytest",
    "build": null
  },
  "runtime": {
    "session_init_commands": ["typecheck", "test"],
    "lease_ttl_minutes": 120
  },
  "git": {
    "base_branch": "main",
    "branch_namespace": "agent/{owner}/{item_id}"
  },
  "message_bus": {
    "event_log": "docs/project-harness/events.jsonl",
    "visible_bus": "discord-or-kook"
  }
}
```

如果没有 `harness-config.json`，脚本会尝试从 `package.json` 推断 `typecheck`、`test`、`build`。不要在模板里硬编码 `pnpm`，除非实例项目确实使用它。

实例脚本对缺省 `deployment_profile` 按 `standalone` 兼容处理。

- `github-first` 通过 GitHub Issues/PRs 管理任务，停用本地 checklist 登记、迁移与生命周期/packet 写入命令。
- `standalone`：裸 `add-item` / `update-item` 可用。
- `coordinate-managed`：裸 add/update fail closed（指向 Coordinate 入口）；
  lifecycle 命令仍可被 Coordinate 的 HarnessAdapter 受控调用；`migrate-checklist` 需要显式 `--ack-managed-profile`。

## runbook.md

```markdown
# Runbook

## Setup

安装依赖和初始化环境的命令。

## Develop

启动本地服务或开发模式的命令。

## Test

验证当前 MVP 的命令。

## Session Init

初始化本段时明确风险模式、deployment profile、协作规范 locator 与 writer worktree。
先执行适用的协作前置检查。`github-first` 从 Issue/PR 接续并运行项目已有验证命令，
Coordinate-managed 使用其 bootstrap/lifecycle 入口。以下为 Standalone runtime 示例。

```bash
scripts/harness/harnessctl state
scripts/harness/harnessctl session-init
```

说明它会刷新哪些文件、跑哪些最小检查。

## Debug

日志、trace、run records 或调试入口的位置。
```
