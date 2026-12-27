# EXharness

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

一组面向长期工程项目和多 agent 协作的 agent skill。本仓库是一个 skill 集合（monorepo），包含四个互相独立、各有所长的 skill。

> **在本仓库工作的 agent 先读 [`AGENTS.md`](AGENTS.md)**：仓库级准则、工作区治理入口、写 skill 的硬性约定、测试与发布流程。修改该文件需要人类授权。

长期项目最常见的失败不是写不出代码，而是**方向感丢失**：换一个 session 就忘了上次做到哪、为什么这么决定、还差什么。本仓库的 skill 围绕这个问题——让项目状态落盘、可恢复、可审计，并让多个 agent 能实际协作推进。

## 术语：harness 的两层

社区里 "harness" 一词目前被两种不同的东西共用。主流语境说 "harness"（包括各家自称的 "coding agent harness"）几乎都指前者；**本仓库取后者**。

- **运行时 harness（agent harness）——负责「模型能做什么」。** 它就是通称的 agent 本体：给 bash、edit 等工具，让模型拥有几乎无所不能的原生执行能力；再给 MCP、插件等外部接入，生怕模型的手触及不到任何一个地方。沙箱等安全围栏也会配备，但同样服务于这个「全面」前提。Claude Code、Codex、ZCode、DeepSeek Harness 等均属此层。
- **治理 harness（protocol harness）——负责「该怎么做」。** 包裹运行时的约束系统：校验、门禁、账本、不变量、fail-closed。它不扩大模型的能力，只判定行为的合法与完备。本仓库（EXharness）、ProjectWiki 的 checker、CI ruleset 等属此层。

判别一个组件在哪层：它给模型新能力，还是给行为设关卡？模型在它里面跑，还是 agent 在它下面被审？两层可以嵌套组合（T3 Code 的口号 "a harness for your AI harnesses" 说的正是这种嵌套）。

**与沙箱层的边界**：沙箱治理与逃逸对抗是另一个深刻且持久的问题域，管的是「模型被物理关在哪里、关不关得住」。治理 harness 不涉及也不与之耦合——即使没有任何沙箱，校验、门禁与账本依然成立；沙箱的存在与否，也不改变治理层对「该怎么做」的判定。

## 包含的 skill

### `long-running-project-harness` — 长期项目协作协议

当用户正在启动或继续一个需要跨 session、跨 agent 保持方向感的长期工程项目时使用这个 skill。它首先是一个项目级协作协议：让项目可以被恢复、审阅、实现、验证和交接；在需要时，也可以为实例仓库补上一层很薄的 runtime harness，让 session 开头变得确定、让状态可以被机器读取。

核心原则很简单：**对话上下文是临时内存，项目文件是长期记忆**。重要决策、已接受范围、明确不做的范围、实现进展和验证结果，都应该落到仓库里的项目文件中，而不是只留在某个还活着的 session 里。

按任务权威选择三个平级的 `deployment_profile`。

- **`github-first`** 是成熟 GitHub 项目的轻量档。Issues/PRs 承载任务权威，仓库维护精简的 `AGENTS.md`、
  架构/领域地图和 `progress.md`。无需初始化本地 checklist、`events.jsonl`、`current/*`、`harnessctl`
  或四种 packet。可按需启用 `consistency` 和 PR 检查，两者默认关闭。
- **`standalone`** 适用于无 GitHub、纯离线长项目或希望显式启用文件账本的早期项目。通过 `harnessctl`
  管理 `harness-checklist.json`（兼容 `mvp-checklist.json`）、本地 owner/lease、事件和 handoff/review/blocker/closeout packet。
  旧脚本配置缺省兼容此 profile。
- **`coordinate-managed`** 由 Coordinate DB 持有 assignment、lease 和 receipt 权威，按受控流程推进。

三个 profile 均按风险选择执行要求。高风险任务保存独立方案、备份与回滚路径、独立审查、有界用户授权和可核验回执，
并分别记录测试、审查、授权、合并、部署与平台验收。`github-first` 从 Issue/PR 关联这些任务级证据。已有文件账本的项目可按
[从 Standalone 毕业或降级到 github-first](skills/long-running-project-harness/references/runtime-setup.md#从-standalone-毕业或降级到-github-first)切换。

这个 skill 借鉴的是"持久化文件、checklist、progress log、git checkpoint、deterministic session init"这类通用 harness 方法，而不是任何外部框架的代码、prompt、文件结构或命名约定。

它是**协议优先**：先保证文件语义正确，再用薄脚本减少机械工作。它不是自动代理框架，不替你做产品决策；真正的自动协调、跨主机运行状态和可靠消息投递放到独立的 runtime 层（见下文「四个 skill 的关系」中列出的 runtime 实现选项）。

### `invoke-coding-agents` — agent 调用与监督方法

教 agent 如何用 stdio 调起、监督、恢复和验收本地外部 coding agent CLI（Claude Code、Qoder、ZCode、Grok Build、OMP、OpenCode、Codex、Antigravity CLI (`agy`) 等）。

核心能力：

- **结构化调用**：固定 cwd、权限 allowlist、session 定位、超时、验收——不是发一句自然语言就等结果。
- **provider 路由**：每个 agent CLI 一份 reference，实时核验 binary/model，不硬编码历史路由。
- **监督与验收**：worker 自述、测试通过、reviewer verdict、operator acceptance 是不同证据，不混为一谈。

### `git-workspace-governance` — 仓库级工作区治理

当多个 session / agent 共用同一个仓库，或本地主 checkout 脏了、停在旧分支、落后远程主线，
需要判断 canonical checkout、任务 worktree 与发布快照的边界，或在清理前决定备份什么、
发布前核对实际发布的 SHA 时使用。

核心能力：

- **位置模型**：canonical checkout 只保持集成分支；任务在独立 worktree；发布用 tag 或固定 SHA 快照。
- **主线纪律**：集成主线只经审查合入；任务从最新远程集成分支的精确 ref 建支；共享已推历史不改写。
- **事实来源**：远程 ref > canonical 磁盘内容 > 本地缓存；“这是主线代码 / 已合入 / 可清理”都先只读核对。
- **清理与备份**：先备份后删除，只保不可再生的最小集合；备份不授权清理，清理逐项确认。
- **发布核对**：合并、部署、业务验收分离；发布前读回四个 SHA。
- **只读体检脚本**：`references/scripts/check_workspace_state.py`，不 fetch、不修复，报告主 checkout 漂移与全部 worktree 状态。
- **项目接入建议**：建议把规范入口写进项目 `AGENTS.md` 或等价 instructions 文件，减少跨 session/换模型后的遗忘；
  **修改 `AGENTS.md` 必须由人类授权**，agent 只给草案，详见 skill 内的 `project-onboarding` 参考。

本 skill 自包含、可单独安装；对其它 skill 只做“可选集成”提示，不要求、不检查、也不调用它们。

### `coding-orchestrator` — 工程方法选择与规范协调

需要选择工程方法、接入个人或第三方规范，或处理工作流冲突时使用。明确的小任务直接完成，
只加载当前动作需要的规范。通过简短接入说明记录来源、版本、入口和原生产物，支持用户选择
不同工程方法；不要求安装其它 skill，也不绑定长期项目协议。

Karpathy 指南与设计模式是可选的专项能力。四项版、七项扩展版按来源和版本区分，不强制
加载或同时安装。第三方入口和验证边界见[来源说明](skills/coding-orchestrator/references/upstream-conventions.md)。
旧 `programming-principles` 的重复路由由本 skill 统一承接；已有用户按[迁移说明](skills/coding-orchestrator/references/migration.md)核对引用和安装归属后迁移。

## 四个 skill 的关系

它们**互相独立，各满足不同需求**，不是依赖关系：

- `invoke-coding-agents` 满足独立需求："调某个 agent 干件事"——不需要项目 harness 协议。
- `git-workspace-governance` 维护的是**工作区边界**（谁在哪写、主线怎么改、清理/备份/发布怎么授权），不规定任务协议，也不负责调起 agent。
- `coding-orchestrator` 维护的是**方法选择与规范协调**，可以单独用于普通工程任务，不要求建立 harness、调用外部 agent 或安装任何特定规范包。
- `long-running-project-harness` 维护的是**协议**（谁负责什么、任务怎么流转、状态怎么落盘、交接怎么留痕），**不规定 runtime 面怎么推进任务**。推进任务时用哪种 runtime 实现，由用户根据场景自选。

`long-running-project-harness` 常见的 runtime 实现从轻到重：

- **当前 agent 自身的 subagent**（最轻量）：如果任务只用当前这一种 agent 就能完成、不跨 agent 生态，直接用 agent 自带的 subagent 能力推进，不需要任何外部 skill 或服务。harness 只负责把状态和交接记录落盘。
- **`invoke-coding-agents` skill**：当任务需要调用当前 agent 之外的 coding agent（Claude Code / Qoder / ZCode / OMP / Codex / `agy` 等），用它把外部 agent 拉起来、监督和验收。
- **多 agent 编排 workflow 引擎**：用声明式 workflow 编排多个 agent_call 节点，把多 agent 协作变成可审计、可恢复的 workflow（如 Composia 这类项目）。
- **Coordinate 控制面**：需要 durable job、事件、lease、审查记录和恢复，但由当前 agent、Operator
  或已有 runner 主动执行任务时使用。
- **Coordinate + MultiNexus executor 层**：需要自动调用 vendor agent CLI、恢复 provider session
  或跨宿主机执行时，增加 MultiNexus 的 `agentd + adapters`；不要求启用 Discord/KOOK。
- **完整协作层**（最重）：需要 Discord/KOOK、多 Bot 和可见的多 agent 协作时，再启用
  MultiNexus bridge。

**关键**：harness 不绑定任何一种 runtime 实现。可以只用最轻的 subagent，也可以组合多种。各自独立安装、独立使用。

## 如何选择最小组合

| 需求 | 最小组合 |
|---|---|
| 成熟 GitHub 项目，用 Issues/PRs 管理任务并按风险留证 | `long-running-project-harness` 的 `github-first` |
| 无 GitHub、纯离线或早期项目，需要本地任务账本和跨会话恢复 | `long-running-project-harness` 的 `standalone` |
| 当前 agent 直接开发，只需要持久计划、审查和测试纪律 | `long-running-project-harness` 的最小协议 |
| 选择工程方法、按需接入个人规范或处理多个规范的实际冲突 | `coding-orchestrator` |
| 需要 durable job、任务状态、事件、审查记录和可恢复流程 | EXharness + Coordinate |
| 需要系统自动调用 agent CLI、恢复 provider session 或跨宿主机执行 | EXharness + Coordinate + MultiNexus `agentd/adapters` |
| 需要 Discord/KOOK、多 Bot 和多 agent 可见协作 | 三者完整部署 |
| 多个 session / agent 共用一个仓库，需要判断主 checkout、worktree、清理与发布边界 | `git-workspace-governance` |
| 接手仓库先做只读工作区盘点 | `git-workspace-governance`（自带体检脚本） |

选择原则是“只安装解决当前问题的最小层级”。Coordinate 提供确定性控制面，但不会因为安装完成就
自动获得 Claude Code、Qoder、Grok 等 vendor runtime 的原生 session 控制；这部分由当前 agent、
已有 runner，或 MultiNexus executor 层承担。MultiNexus 也不等于 Discord：bridge 是可选 transport，
`agentd/adapters` 才是托管执行层。

## 快速开始

**前置**：Git、Bash、Python 3.12+。不需要 `pip install`、编译或后台服务。

本仓库是 skill 集合，clone 后需要把要用的 skill 放进你的 agent client 能发现的 skill root：

```bash
# 1. clone
git clone https://github.com/baisiqi6/EXharness.git

# 2. 把要用的 skill 目录放进 skill root
#    (具体位置因 client 而异,以你的 client 文档为准)
cp -R EXharness/skills/long-running-project-harness ~/.agents/skills/
cp -R EXharness/skills/invoke-coding-agents        ~/.agents/skills/
cp -R EXharness/skills/git-workspace-governance    ~/.agents/skills/
cp -R EXharness/skills/coding-orchestrator        ~/.agents/skills/

# 3. 重启 session,确认 client 能读到对应 skill 的 SKILL.md
#    四个 skill 均可单独安装；跨 skill 的提及只是可选集成，不构成依赖。
```

安装 `long-running-project-harness` 后，可以直接告诉 agent“使用 EXharness 接续这个任务”。
编码、测试和审查沿用项目已有规范与工具；文中列举的外部工程方法 skill 供已安装的用户按需选用。

### 已有安装的升级与核对

四个 skill **独立安装、独立更新**。新增或更新一个 skill，不代表其它 skill 已更新；管理器显示的
“已最新”也只覆盖它确认的单项来源/ref，不代表当前会话已加载新版。

升级前先只读核对客户端实际发现的 `<skill-root>/<skill-name>`，解析符号链接的最终目标，
区分仓库 HEAD、发布副本与安装入口。按来源的固定 `<release-ref>` 或内容比对确认版本；
内容比对应覆盖整个 skill 目录（含 references、scripts），不能只看目录名、SKILL.md 名称或
一次安装成功。如果客户端没有提供当前会话的加载来源，保留“尚未确认生效”的结论。

- **手动复制或链接安装**：先检查本地差异并保留本地修改，再从选定的固定 ref 按原安装方式
  更新所需的单个 skill。首次安装的 `cp -R` 示例不应直接用作已有目录的覆盖升级命令。
- **管理器托管安装**：通过所属管理器的受控更新入口选择该 skill 和来源/ref，读回更新及部署
  结果；不要直接覆盖库目录或手改部署链接。

若存在多个同名入口，先核对各自来源和差异，再按客户端文档确认实际发现规则；不同客户端
不保证相同的路径优先级。更新后按客户端要求重新加载或开启新 session，再确认生效的入口
及来源；仅看到相同的 skill 名称不能证明新版已生效。

此处更新的是 skill 本身；已有项目中已生成的 harness 文件与 runtime 脚本需要另行核对、
按项目流程迁移，不会随 skill 升级自动改写。

装好 `long-running-project-harness` 后，在你的项目里告诉 agent「用 long-running-project-harness 给这个项目建 harness」，它会按协议创建标准文件：

```text
docs/project-harness/
  scope.md              # 长期目标 + 不做的事
  architecture.md       # 架构边界
  domain-model.md       # 关键决策
  harness-checklist.json  # 机器可读任务状态(todo/doing/done/blocked)；legacy 名 mvp-checklist.json 兼容
  progress.md           # 人类可读进展
  runbook.md            # 操作手册
  events.jsonl          # append-only 关键事件日志
  current/              # 当前任务指针 + handoff/review/blocker packet
  tasks/<item-id>/plan.md   # 默认的任务计划位置
```

之后每次开新 session，agent 会先读这些文件恢复上下文，而不是从零开始。

## GitHub 团队协作与按需读取

[主 skill](skills/long-running-project-harness/SKILL.md) 先判断风险模式、运行方式和协作方式，
再加载当前动作需要的模块。采用 GitHub 协作的项目，在实现前执行
[GitHub 协作 profile](skills/long-running-project-harness/subskills/github-collaboration/SKILL.md)
的语义查重、工作归属和认领核验；共享账号下要能区分平级 Operator。session prompt 与任务模板
都回到该唯一规范，避免仅有本地 checklist 而没有跨 clone 可见的工作状态。

多人维护仓库可显式启用 [PR ↔ Issue 关联 lint](skills/long-running-project-harness/references/pr-issue-link-check.md)，
用独立的只读脚本检查引用语法。检查默认关闭，文档提供可复制的 GitHub Actions 样例。

ordinary/high-risk、Standalone/Coordinate-managed、是否采用 GitHub 协作分别判断。普通单
Operator、单 session、无协作或恢复需求的小任务保留轻量路径；GitHub 认领不取代 runtime
assignment/lease/receipt。一端平台验收不替代另一端。

按需入口：

- [执行与角色](skills/long-running-project-harness/references/workflow.md)
- [存储与恢复](skills/long-running-project-harness/references/storage-and-recovery.md)，包括[使用工程方法时如何从任务节点接续](skills/long-running-project-harness/references/storage-and-recovery.md#从任务节点接续)。
- [可选运行层设置](skills/long-running-project-harness/references/runtime-setup.md)
- [Checklist 契约](skills/long-running-project-harness/references/checklist-contract.md)
- [事件与 packet 新鲜度](skills/long-running-project-harness/references/events-and-packets.md)
- [范围复核](skills/long-running-project-harness/references/scope-review.md)

外部社区选题还使用 [候选碰撞检查](skills/long-running-project-harness/references/candidate-collision-check.md)。
这些是 Operator 协议；runtime 不自动判断语义重复，不增加 Issue registry 或分布式锁。

## 和 Coordinate / MultiNexus 的关系

`long-running-project-harness` **可以直接给 agent 在项目里实例化**，不依赖任何外部服务就能用——纯文件协议 + 薄脚本。

上一节列出的 managed runtime 由独立的 **Coordinate**（确定性协调内核）和
**MultiNexus**（agent 执行织物）组合提供。两者可以一起形成跨宿主机、可靠的多 agent runtime；
也可以只使用 Coordinate 管理 durable state，由用户现有 agent/runner 负责执行；或只启用
MultiNexus 的 executor 层而不启用 Discord/KOOK bridge。

关键解耦原则：skill 与这两层**通过协议组合，不共享内部代码或数据库**——skill 维护稳定的文件
协议，managed runtime 消费这个协议。中小项目只用 skill（配合 subagent 或
invoke-coding-agents）就够；只有出现 durable control-plane、托管 executor、跨主机或可见消息总线
需求时，才逐层增加 Coordinate 和 MultiNexus。

## Runtime Engineering

这个项目从两个月前的一个私人仓库开始迭代，直到现在开源。随着完善，它在实现 harness 的过程中自发地触及了后来开源社区兴起的 loop engineering 和 dynamic graph——但这两者不是重点。真正重要的是 **runtime engineering**：如何在长程任务中保持方向不偏离，始终像一个成熟的人类工程团队那样持续推进项目。这既是 harness 的精髓，也是对 harness 的深度挖掘。

## Clean-Room

如果项目受外部产品启发，保持独立设计：可以用通用的产品目标和架构权衡，但不复制外部源码、API 形状、prompt、文档或测试。详细规则见 `skills/long-running-project-harness/references/clean-room-rules.md`。

## 验证

`test_pr_issue_link.py` 覆盖 PR 关联 lint 的开关、配置和事件错误、引用匹配、豁免及输出。
Linux、macOS 与 Windows CI 均运行该测试。

### 源码与工程记录一致性

`long-running-project-harness` 提供同一内核的 `drift`、`remind`、`baseline`、`reconcile` 四入口。
项目在既有 `harness-config.json` 声明源码到正式记录的覆盖关系及累计阈值后，可像 lint 一样在
提交与 required CI 阻断确定违规；必要输入缺失时报 incomplete。旧 `validate` 保持兼容，
不会自动为已有项目启用门禁。采用、受信 CI、外置计划和有界写回见
[一致性检查说明](skills/long-running-project-harness/references/consistency.md)。

新增纯 Python 一致性测试包含 Git index、显式 CI 快照、欠账、基线、对账及交接；Linux、macOS 与
Windows CI 均运行。macOS 用 Python 3.14 复用完整 runtime、治理、包装与 shell 检查。
GitHub required check 的配置由项目维护者显式启用，测试矩阵通过不代表
业务项目已安装 hook 或完成采用。

`long-running-project-harness` 的运行层测试（只依赖 Python 标准库）：

这些测试也覆盖主 skill 的 EXharness 触发描述、登记计划的读取、旧路径兼容和缺失计划的处理。
`github-first` 覆盖无 checklist 的 `session-init`、以 `record.path` 运行 `drift`/`remind`，以及对 checklist
登记与迁移、本地 handoff packet 和 `reconcile --item` 的拒绝。

```bash
cd skills/long-running-project-harness
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s references/tests -p 'test_*.py'
bash -n references/scripts/harnessctl
```

`validate-checklist.py` 可跨项目直接引用，校验 checklist（`harness-checklist.json` 或 legacy
`mvp-checklist.json`）的结构和语义；顶层脚本是 thin wrapper，唯一 semantic implementation 在
`references/scripts/validate_checklist.py`：

```bash
python3 skills/long-running-project-harness/scripts/validate-checklist.py path/to/checklist.json
```

实例化后的 `harnessctl` 提供受控 checklist mutation（不手改 JSON）：

```bash
harnessctl add-item <id> --title "..." --acceptance "..." [--priority p1] [--plan PATH] [--dependency ID]...
harnessctl update-item <id> [--title ...] [--acceptance ...] [--verification ...] [--add-dependency ...]
harnessctl migrate-checklist   # legacy 名 -> 新名，同目录 rename，不改 bytes
```

规则：checklist 只有唯一 resolver（new-only / legacy-only 都完整可用；none / both fail closed，doctor
只诊断 dual authority）；每个 mutation 都 validate-before/after 并 atomic 写入；`coordinate-managed`
部署下裸 add/update fail closed；`github-first` 停用本地 checklist 变更与生命周期/packet 命令；Standalone 允许 operator 明确选择的 external absolute plan locator
（operator 选择，不是 containment 安全保证）。

实例 runtime 的 `harnessctl validate` 还会 warning-only 检查当前恢复边界：`doing` item
必须能解析到可读 canonical plan，active review/closeout phase 必须有可读的绑定 packet。
关闭后的 `current/*` cache 与历史 events 不扫描；这些 warning 不改变 validate 的退出码，
`review-result` / `mark-done` 的 hard gate 仍独立 fail closed。

`git-workspace-governance` 的只读体检脚本与自包含测试（只依赖 Python 标准库）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s skills/git-workspace-governance/references/scripts/tests -p 'test_*.py'
python3 skills/git-workspace-governance/references/scripts/check_workspace_state.py --repo . --json
```

测试同时验证：skill 目录被单独复制后所有相对链接仍可解析、脚本可运行、不包含机器特定绝对路径、不引用其它 skill 的路径。

`invoke-coding-agents` 的自包含包装测试只依赖 Python 标准库。它验证单目录复制后的内部链接和参考文档可达性，
同时检查入口与 Agent 元数据以及文档中是否含有机器特定绝对路径。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s skills/invoke-coding-agents/references/tests -p 'test_*.py'
```

`coding-orchestrator` 的包装测试验证独立复制、入口元数据、内部相对链接与可达参考，不以静态
检查代替 Agent 行为或第三方工作流的真实兼容验收：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s skills/coding-orchestrator/references/tests -p 'test_*.py'
```

Linux Python 3.12–3.14、macOS Python 3.14 与 Windows CI 均运行这组检查。新增规范接入时，还需按声明的任务范围
保存实际行为证据；只核对官方文档的接入说明不能标为工程工作流已验收。

`references/scripts/` 是生成项目实例 runtime 的**模板**（含 `{{占位符}}`），不是安装器。

## 许可证

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)。
