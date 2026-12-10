# 存储布局与恢复

选择/迁移 artifact root、初始化项目文件或恢复跨 session 状态时读取。这里只定义文件权威与布局，执行顺序见 [workflow.md](workflow.md)。

## 活跃导航规则

活跃导航只指向五个对象：

1. 当前任务规范 / 计划。
2. 当前 handoff（如处于 agent 交接状态）。
3. 最终 reviewer verdict（`approved` / `changes_requested` / `blocked`）。
4. 最终 receipt / closeout。
5. 项目已有的历史证据索引，按 profile 选择 Issue/PR 链接或 runtime 事件记录。

`current/*` 只是可选指针/恢复缓存，不是 active authority 本身。历史轮次记录、被取代的 packet/plan/review 版本、临时 scratch 与草稿不得留在活跃导航中：已入产品 Git 的一次性过程材料按退役规则从工作树移除，未入 Git 的私有或大体积材料转入私有存储并按 retention 管理。

## 工作树退役、压缩与归档

- **工作树退役（Git 历史即无损归档）**：产品仓库工作树（`HEAD`）只服务于当前理解与下一步决策，不应充当只增不减的静态档案馆。已关闭任务的逐轮 `worker-r*` / `reviewer-r*`、探索草稿、一次性渲染/实验产物与过时评审快照，在收口并经项目授权后通过正常提交从工作树移除。Git 历史本身即永久无损归档，可随时通过 commit SHA 或 `git log` 追溯；无需在工作树内维护 `archive/index.md`，也不为此重写已推送的共享历史。
- **`progress.md` 压缩**：当 `progress.md` 跨越阶段里程碑或篇幅明显淹没近期重点（例如超过约 200 行，仅作推荐触发信号而非硬性 lint 门禁）时，推荐将早期流水账折叠为 1 页里程碑总表并注明归档基线 commit SHA，正文只保留近期滚动记录与未清风险。
- **活文档防分裂**：定期核查并合并重叠的 `scope`、`architecture`、`roadmap`、`domain` 文档，坚持单源事实；已被代码实现或后续决策取代的旧快照及时退役，避免新会话误把旧快照当作现役权威。
- **私有/未入 Git 材料的保留与清理**：不进入产品 Git 的材料（原始 provider JSONL / session logs、本机备份、含环境或凭据上下文的回滚单与私有回执）仅保留不可重建且审计/恢复必需的最小集合；冗余或可再生成证据按 retention 规则定期清理。需要索引时，archive index 只记录保留证据的元数据和路径，不重复全文。新 session 不得把历史 JSONL 或旧 packet 当作当前决策权威。archive 不等于 deletion gate。

## Source Of Truth

`deployment_profile` 支持 `github-first`、`standalone`、`coordinate-managed`，旧配置缺省兼容 `standalone`。
产品 repo 保留精简的项目规范，包括长期 scope、架构/领域决策、`progress.md` 和已有 runbook。
任务过程材料可存放在项目选定的私有工件仓库，通过任务权威中的 locator 恢复。

**active canonical plan 的位置按部署形态区分（不要混淆 policy 与 capability）**：
- **`github-first`** 以 GitHub Issues/PRs 保存任务状态和公开协作事实。需要独立计划、备份哈希、审查或执行回执时，
  公开内容直接挂在 Issue/PR 或按需留存于产品仓库（完结后可随任务退役），仅不宜入产品 Git 的私密/大体积恢复材料放进
  `$MYHARNESS_ROOT` 并在 Issue/PR 标注 locator。新项目无需创建 `harness-checklist.json`、
  `events.jsonl`、`current/*`、`harnessctl` 或四种 packet。需要显式声明 profile、保存验证命令或对少量核心目录
  启用基于 `record.path` 的 `consistency` 时才添加 `harness-config.json`。
  已有本地账本可按[从 Standalone 毕业或降级到 github-first](runtime-setup.md#从-standalone-毕业或降级到-github-first)退役。
- **Coordinate-managed**：
  - Coordinate DB 持有 assignment、lease 和 receipt 权威，产品 repo 保留其实际消费的最小 checklist/locator。
  - **operator policy（本项目采用）**：active canonical plan 留在产品 workspace 内。Coordinate 的
    split-operation `plan_doc` 要求 POSIX workspace-relative、可 hash（见 coordinate-operator skill）。
    外部 task artifact repo 只存该 task 的**过程材料**，不存 active plan 正文，不形成第二份 canonical。
  - **runtime capability（技术事实，非本项目 policy）**：Coordinate 的 minimal file harness
    （`workspace init-harness --mode minimal --root`，默认 mode）技术上**支持 external absolute root**
    （`init_file_harness` 直接 mkdir、不做 containment 拒绝）。本项目选择不利用该 capability 外置 active
    plan；若未来要用，须先完成 `artifact_root` 完整 contract design 并明确边界。不要把"本项目 policy"
    误写成"Coordinate 不支持 external root"。
- **Standalone** 显式启用本地账本时，将 checklist、lease 和事件保存在本地文件。active canonical plan 可以放在选定的 task artifact root
  （co-located 或独立私有 repo）；一个任务只选一个 canonical root。

任务级状态（当前 slice 的 step-by-step plan、临时 findings、当天 tactical progress）放在该形态对应的
active plan 位置。产品 repo 与外部 artifact repo 不得同时维护同一份 active plan 正文。

任务完成后，把稳定结果摘要写回 `progress.md`，在项目选定的任务权威中收口。详细执行轨迹留在任务材料中。
已启用 runtime 的机器可读状态由相应工具派生。

Coordinate-managed 的 fallback/export 是过程证据与恢复材料，应引用原 task/assignment
的权威 locator，并在现有 handoff 中保存 [恢复交接](workflow.md#managed-completion-and-fallback-recovery)。
文件中的 fallback 状态不承担 managed completion authority。completion receipt、targeted
reconcile 与 audit 的证据按既定 task-scoped 布局保留，各自记录覆盖范围；恢复时读取
Coordinate 权威状态核验，不维护第二份运行账本。

已启用文件 runtime 时使用以下文件分工。

- `harness-checklist.json`（新默认；legacy 名 `mvp-checklist.json` 兼容）: coarse status、priority、owner、lease、workflow、acceptance、verification、artifact path、review decision。
- `tasks/<item-id>/plan.md`: 默认布局中单个 item 的 canonical plan。
- `progress.md`: 人类可读进展、验证摘要、风险、handoff。
- `events.jsonl`: Standalone 的关键动作日志；Coordinate-managed 中只作 fallback/export。
- `harness-state.json`: 从上述文件派生的机器可读镜像，不手写维护。

state 的 `source.checklist_path` / `checklist_sha256` 只证明实际读取的 checklist 字节，
`source.coordinate_ledger_included=false` 明确其未读取 Coordinate ledger，不能作为最新
assignment/event/反馈的证明。恢复时结合 `execution` 的当前租约状态、历史执行人来源，
以及 `coordination` 的解除阻塞人读取；未知责任 Operator 应回到已有 canonical plan/packet
核对，不增加另一份责任账本。

### 从任务节点接续

先读项目协作约定，再从任务节点找到登记的计划和工件位置。已有任务沿用原 locator，即使它指向旧目录。若正文找不到或两个 locator 冲突，沿原任务索引和交接记录核对；确认前暂停写计划。新任务需要持久计划时，先按本项目的布局选定位置。

需要拆步骤、做设计或评审时，先用项目自己的规范、工具及本 skill 的模板完成工作；已安装的外部工程方法也可提供模板和步骤，写入和恢复沿用本项目的记录位置。步骤和下一步直接写入同一份计划。设计决定、验证结果、审查和交接沿用项目选定的文件，由节点或计划链接到已有材料，使接手者从节点就能查到已完成什么、依据在哪里、接下来做什么。

轻量任务沿用项目的轻量流程。是否建档取决于任务的协作和恢复需要，与工具调用次数无关。

### Storage layout

默认 co-located layout 把稳定规范和 task files 放在同一个 repo harness root。若用户有专用私有
harness artifact repo（`$MYHARNESS_ROOT`），其职责按 `deployment_profile` 区分：

- **`github-first` 边界**：任务状态、计划摘要、审查与公开收口事实已由 GitHub Issues / PRs 与产品仓库
  Git 历史承载。`$MYHARNESS_ROOT/projects/<project_id>/` **仅承载不宜进入产品 Git 仓库的私密、大体积或本机恢复材料**
  （例如含环境/凭据上下文的发布回滚清单、原始大体积 provider session logs、本机备份归档及必要的私有
  high-risk 回执）。在 `github-first` 下**不再鼓励**于 `$MYHARNESS_ROOT` 维护平行的 `current.md`、
  `tasks/` 或 `archive/index.md` 第二套任务目录，避免跨库漂移与手工同步成本。

```text
$MYHARNESS_ROOT/
  projects/<project_id>/
    project.md                 # 可选：repo identity 与私密/恢复边界，不复制产品规范
    recovery/                  # 含环境信息的发布回滚单、本机备份归档、私有 high-risk 回执
    logs/                      # 原始大体积 provider session logs / 临时诊断快照（按 retention 定期清理）
```

- **Standalone / Coordinate-managed 的 split layout**：需要把 task-scoped 过程材料外置到私有工件库时使用：

```text
product-repo/
  docs/project-harness/        # 稳定规范、公开 runbook、必要兼容状态/locator

$MYHARNESS_ROOT/
  projects/<project_id>/
    project.md                 # repo identity 与边界，不复制产品规范
    current.md                 # 当前任务指针
    tasks/<task_id>/           # task-scoped 过程材料（bootstrap/review/handoff/receipt/archive）；
                               #   Standalone 形态下也放 active canonical plan；
                               #   Coordinate-managed 形态下 active plan 留 workspace，此处只放过程材料
    archive/index.md           # 历史 locator，不复制 raw logs
```

`$MYHARNESS_ROOT` 应通过配置或环境变量发现，不在通用 skill 中硬编码个人绝对路径。该仓库默认
private；raw provider JSONL、session logs、DB backup、大型输出和 secret 不进入普通 Git history。
`$MYHARNESS_ROOT` 内的过程日志、临时快照与过期备份应设定清晰的 retention（例如发布稳定并度过回滚窗口后清理可再生成快照，仅保留仍需审计或恢复的最小集合；删除前核对无未完结回滚依赖）。
旧产品 commit 中的历史材料不会因迁移自动消失，默认不为此重写历史。

### Shared artifact repository Git isolation

一个私有 artifact repository 可以承载多个项目，但每个项目必须拥有稳定且互不重叠的
`projects/<project_id>/` 子树。项目任务提交只 stage/commit 自己的子树；提交前检查 staged path，
发现其他项目路径就 fail closed。根目录 README、policy 或索引属于共享维护面，使用单独的
repository-maintenance commit，不夹在某个项目任务提交中。

目录隔离不等于 Git 并发隔离：同一 worktree 的多个 writer 仍共享 index 与 `HEAD`。只有一个
writer 时使用 path-scoped commit 即可；多个项目同时写入时，为每个项目/session 使用独立 branch
和 worktree。不要为没有并发 writer 的场景新增锁服务，也不要在各项目子目录嵌套独立 `.git`。

## 标准 Harness 文件

创建文件前，先检查产品 repo 是否已有稳定文档约定，并检查是否配置独立 task artifact repo。
稳定产品规范优先复用 repo 内已有 `docs/`、`plans/`、`specs/` 或 `adr/`；task-scoped 材料写入
唯一选定的 artifact root。没有 split-storage 决策时继续使用 co-located layout，不自行创建第二套。

以下是启用 Standalone 文件账本后的 co-located layout 示例。`github-first` 使用上面的轻量布局。

```text
docs/project-harness/
  scope.md
  architecture.md
  domain-model.md
  harness-checklist.json
  progress.md
  runbook.md
  harness-config.json
  harness-state.json
  events.jsonl
  current/
    task_plan.md
    handoff-packet.md
    blocker.md
    review.md
    review-packet.md
    blocker-packet.md
    closeout-packet.md
  tasks/
    mvp-001/
      plan.md
```

这些文件要保持精简。`harness-state.json` 推荐由脚本生成，不建议手写维护。`events.jsonl` 只追加关键事件，事件应引用 artifact path，不把长计划或长审查全文复制进去。

Standalone / Coordinate-managed 的 split layout 中不要机械复制上述整棵目录：repo-local 只留稳定规范和现有 runtime consumer 必需
文件；task-scoped 过程材料（review、receipt、bootstrap、handoff、archive）与 task-scoped `current/`
进入外部 artifact root。**active canonical plan 是否随之外置取决于形态**：Standalone 可以把
`tasks/<id>/plan.md` 一起外置；Coordinate-managed 的 active plan 仍留产品 workspace（`plan_doc`
要求 workspace-relative），外部 root 只存过程材料。切换前先审计脚本、checklist、handoff renderer
与 coordinator 是否要求 workspace-relative path。

## 任务级材料

`github-first` 的公开 high-risk 方案与审查结论优先挂在 Issue/PR，仅将含环境/凭据上下文或大体积私有回执留在
私有恢复位置（如 `$MYHARNESS_ROOT/projects/<project_id>/recovery/`）并在 Issue/PR 标注 locator；以下布局用于已启用 runtime 的恢复与 packet 工作流。

```text
current/
  task_plan.md
  handoff-packet.md
  blocker.md
  review.md
  review-packet.md
  blocker-packet.md
  closeout-packet.md
tasks/
  mvp-001/
    plan.md
```

- `tasks/<item-id>/plan.md`: 默认布局中的任务计划正文。
- `current/task_plan.md`: 当前激活任务计划的指针或摘要，不再作为唯一正文文件。
- `current/handoff-packet.md`: 转交给另一个 agent 的最小上下文。
- `current/blocker.md`: 当前卡住的问题、已尝试方案和暂停理由。
- `current/review.md`: 当前计划或阶段结果的边界审查结论。
- `current/*-packet.md`: 可选的恢复缓存。生成 packet 时，Standalone 将摘要追加到
  本地事件日志；Coordinate-managed 写入 Coordinate DB 的权威事件，本地日志只作
  fallback/export。

active canonical plan 的写位置按部署形态区分：
- **`github-first`** 从 Issue/PR 定位需要的任务计划，沿用项目已有的 task-scoped 存储位置。
- **Standalone**：无 locator 时，`start` 使用 `<harness-root>/tasks/<item-id>/plan.md`。选用外部工件库时，先在选定位置创建正文，再用 `--plan` 登记该文件。
- **Coordinate-managed**：active plan 正文留在产品 workspace 内（split-operation `plan_doc` 要求
  workspace-relative）；`<artifact-root>/tasks/<item-id>/` 只放该 task 的过程材料，不放 active plan 正文。
`<artifact-root>/current/task_plan.md` 只负责告诉下一个 session“现在正在执行哪一个计划文件”，是指针/恢复缓存。
split layout 尚未被当前 coordinator 原生支持时，保留 repo-local 兼容 locator，不制造两份 plan 正文。

模板见 [task-plan-template.md](task-plan-template.md)、[blocker-template.md](blocker-template.md)、[review-template.md](review-template.md)。使用 review 模板前先读
[reviewer-strategy.md](reviewer-strategy.md)；模板只是输出结构，不是机械 checklist。
