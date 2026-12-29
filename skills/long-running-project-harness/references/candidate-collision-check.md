# 社区贡献候选：语义碰撞检查

在从外部仓库选择独立贡献候选（包括 dogfood 修复）时读取本指南。目标是判断当前是否还有
独立交付空间；能复现问题、没有精确引用 Issue 的 PR，都不能单独证明没有重复工作。
用户已指定协作既有 PR 时，检查用于划分剩余范围，不要求把已有工作重新判成“无人施工”。
普通本地修改、无 GitHub 的项目不触发本流程。

这是 Operator 的准入规则与证据格式，不是 runtime 的自动 gate。EXharness 维护协议，执行
Operator 维护任务内证据；GitHub 和当前源码提供事实。不要为这些结论增加 checklist 状态、
Coordinate/MultiNexus schema 或第二套 Issue registry。

## 何时检查

在 shortlist 入选、创建实现工作树前、push/PR 前刷新。每阶段留下 UTC 时间与结论；连续阶段
没有新操作时可引用同一轮有效证据并说明理由，不必复制记录。实现前先做有时间盒的碰撞检查，
通常 15–20 分钟；超时、搜索失败或关键覆盖未完成时记 `incomplete`，换候选或上报缺口，
不能因预算耗尽而判定可开工。允许为定位 owner 做必要的只读分析，不提前投入完整实现与审查。

恢复旧任务、候选范围变化或相关 PR 出现新提交时，刷新受影响的证据。发布前必须重新读取
远端状态；已有授权不会因检查而失效，但已有检查也不代替 push/PR 的授权。

## 如何判断是否有重复工作

1. 外部社区选仓/开工前先用 `gh api repos/<owner>/<repo> --jq '{has_pull_requests, has_issues, pull_request_creation_policy}'`
   核对仓级创建权限，`interactionAbility` 为 `null` 时无法检出此类锁；若 `has_pull_requests` 为 `false` 或
   `pull_request_creation_policy` 返回 `collaborators_only`，
   将外部贡献候选记为外部受限并换候选，停止后续碰撞排查与建树。
   同步核对当前作者的 open PR 数量与仓库并发限额（部分活跃仓仅允许无写权限作者同时保留 2–3 个 open PR），
   GitHub REST API 不返回每贡献者的 open PR 数量上限，部分仓库对首次外部贡献者仅允许同时保留 1 个 open PR。
   首次向陌生外部仓库贡献时，在首个 PR 合入前默认单发（`WIP=1`），避免多路并行导致分支积压在 fork 队列。
   若仓库强制要求 GitHub ProjectV2 看板列，先用 `gh auth status` 核对 `read:project` scope，
   缺失时立即上报需执行 `gh auth refresh -s read:project`，避免凭 labels 猜测看板状态。
   定义用户症状、预期行为、配置/函数/错误文案关键词和可能的 owner 文件。先确认目标分支
   当前源码是否仍有缺陷，记录 base commit；不能仅凭旧 Issue 描述或主分支仍保留旧代码行认定缺陷仍存在。
   对超过 2–3 年、零互动、零 PR 的陈年候选，在 `shortlist` 判定 `eligible_for_implementation` 前
   至少做一次轻量实编或实跑复现，排除已被现代编译器、语言标准或运行时升级自然消解的现象。
   外部社区选型前顺手核对上游 `CONTRIBUTING` 的 AI 辅助政策、是否禁止未参与讨论直接空降 PR，以及同一作者
   连发多个 PR 的社区节奏约束。选仓/开工前检查目标仓 `.github/workflows/` 是否有自动审核或自动关闭
   外部 PR 的准入工作流（如 `agentscan-action`）；同时查看仓库 labels（如 `agentscan:*`）与近期 PR 评论，
   核对 GitHub App 自动审核/关单，以及含 `pull_request_target` 和 `pull-requests: write` 的防垃圾工作流
   是否按近期跨仓 PR 数量或未合入关闭率自动关单贴标。存在时先向人工说明准入政策与风险，遵守上游规则并由人工决定
   是否参与，不自动重试或代为申诉。对近 24–72 小时内刚被仓库工作流关闭且作者正沟通重开的 Issue，
   标注近期冲突风险。只读调查含 `rust-toolchain.toml` 的 Rust 仓库时，避免在仓库内
   运行 `rustup` 或 `cargo` 触发固定工具链下载。在仓库外用 `rustup toolchain list` 查看已安装版本。
   只读调查 Go 仓库时显式设置 `GOTOOLCHAIN=local`，避免静默下载工具链。若 `go.mod` 要求更高版本，
   优先检查 `$GOMODCACHE/golang.org/toolchain*` 是否已有本地工具链缓存；大型 Go 仓在无网沙盒缺少
   `GOMODCACHE` 依赖缓存时，可在只读选型阶段先精确核验源码，进入隔离 worktree 预热依赖后再执行首步复现测试。
   选型优先关注维护者已确认（triaged）或改动聚焦、收益清晰的真实缺陷，避开刚提交、未经确认却需
   为边缘场景大改核心热路径的候选。
2. 同时检查精确 Issue 引用与语义标题/正文。用症状、配置名、函数名、错误文案分别搜索，
   不把多个词拼成一次零结果查询就结束。GitHub GraphQL `issues(labels: [...])` 为 OR 语义，且不少高价值
   缺陷未打 `bug` 标签，不能仅靠 `label:bug` 过滤。对有 300 至 1,500+ 个 open PR 的高活跃仓库，Operator 可先
   拉取 open PR 索引，或用 GitHub GraphQL 批量查询候选 Issue 的 `CROSS_REFERENCED_EVENT`，
   节省 REST Search 的每分钟 30 次认证请求配额。批量查询控制单页规模（如 `issues(first: 30)`
   搭配 `timelineItems(first: 20)`），终选候选再单独拉取
   `timelineItems(first: 100, itemTypes: [CROSS_REFERENCED_EVENT])`，避免 GraphQL Resource limits 导致节点为 `null`。
   查询 `CrossReferencedEvent.source` 时同时查询 `repository { nameWithOwner }`，
   过滤来自外部 fork 或其他仓库的误报引用。先开 PR 后开 Issue 时 `CROSS_REFERENCED_EVENT` 会漏检，
   因此核实并淘汰已有 PR 覆盖的候选后，仍须对剩余候选执行多关键词的全状态语义深查并查看相关 PR diff。覆盖
   open、closed-unmerged 和相关 recently merged PR（记录最近合并的时间范围及理由，不能把
   Issue 创建时间当作最早搜索边界），同时补查三项低成本盲区：① 用
   `git ls-remote --heads <remote>` 按 Issue 编号或关键词快扫远端分支，排查维护者或自动化
   bot 已推送修复提交但尚未开 PR 的分支；② 核对 Issue 正文与评论中是否已附带作者或他人的
   fork compare / branch 链接；③ 近期评论有明确认领留言但未附链接时，核查评论者名下是否存在同名 fork
   及近期推送分支。`shortlist` 与 `pre-implementation` 均须读完候选 Issue 的完整正文与评论，不能只看
   `comments` 或 `timelineItems` 数量。在每作者 1-PR 限额仓库，即使零评论、零关联，正文末尾也可能有
   内嵌 diff（如 `--- a/`）、`can open a PR after #<n>` 或 `tested patch` 等排队声明，亦可能存在因限额
   临时关闭待重开的让位 PR；发现此类信号须核实是否已有作者占位。
3. 查看相关命中的说明、讨论、changed files 与当前 head。对 owner 重叠项比较具体行为和
   修复范围；相同文件不等于重复，不同 Issue 也可能修同一问题。只有需要证明两份源码等同
   时才比较 exact blob；文件无 diff 不能代替所有相关行为的分析。
4. 区分已有主修复、已合并修复与剩余缺口。closed-unmerged PR 是历史尝试线索，不自动
   占有该问题，但**必须查看其 review 讨论与关闭原因**。若由 `automated-pr-cleanup` 等过期清理
   bot 关闭，先查最近 7 天的评论是否有作者请求重开或报告 rebase，再判断工作是否已放弃。
   维护者明确暂不修复，或因无人值守 AI 政策关闭且核心设计追问尚未解答时，换候选或先对齐维护者。
   recently merged PR 需要核对当前源码是否已修复。PR 冲突、CI 失败、无近期
   更新也不自动释放协作范围。残余问题应有独立的用户可见差异和源码证据。
   核心维护者批量自指派积压 Issue 时，结合 `ASSIGNED_EVENT` 距今时长与该维护者当前的 open PR 列表，
   判断是实际在途施工还是待办占位，在候选报告中明确标出证据和判断供决策，避免仅凭自指派淘汰或忽略候选。
   判断核心维护者身份时，私有组织成员的 `author_association` 可能显示为 `CONTRIBUTOR`，应结合近期约
   20 条已合并 PR 的 `merged_by` 交叉核对。
   同步抽查 3–5 个近期 `closed-unmerged` PR，核对上游对非 assignee 提交 PR 的实际处理（温和提醒或直接关闭），
   在准入结论中区分「可直提 PR」与「需先按上游规则留言请求改派」。
5. 检查工具有效性。记录原始查询、repo/state/time 过滤、分页/截断和错误。依赖零结果前，
   用已知存在且应匹配的 PR 做正例校验；找不到正例或查询路径漏检时换用可靠路径（例如直接
   GitHub Search API）并重查。正例能命中只证明该查询路径可用，不证明语义搜索已穷尽。

搜索结果只用于发现候选，必须打开相关 PR 核对。未分配、没有人工留言、缺少关联标签以及
精确编号搜索为空，都不得单独作为“无人施工”的证据。执行 Operator 给出有范围限定的判断，
不能把“本轮未发现重复”写成全局不存在重复的保证。

## 准入结论

以下值只写入候选证据，不写入 checklist 的 `status` 或 `workflow.status`。

| 结论 | 适用情况与下一步 |
| --- | --- |
| `eligible_for_implementation` | 检查完整、当前缺陷仍在，未发现实质重复工作；记录搜索范围与判断理由，再按既有任务授权进入实现。 |
| `blocked_by_existing_pr` | 活跃 PR、未开 PR 的远端修复分支或正文/评论已附带的现成 fork 分支已覆盖拟交付范围；换候选或联系现有作者协作。 |
| `residual_value_only` | 已有主修复，但有明确剩余缺口；限定补充范围，优先交给已有作者吸收，不自动授权另开 PR。 |
| `already_fixed` | 当前源码已消除拟修问题；停止原实现计划。 |
| `incomplete` | 查询可靠性、覆盖或源码判断不足；列出缺口与下一动作，暂不进入独立实现/发布。 |

不要把早期错误的准入结论改写成当时已完成检查。追加更正、当前结论及证据，保留原始
选型和审查记录。后来找到残余价值不能反向证明最初的独立候选选择正确。

## 任务内证据模板

在现有 task artifact root 使用 `tasks/<item-id>/candidate-collision-check.md`，从唯一 canonical
plan 链接它。无 checklist 的 ordinary 任务可放在已有任务证据目录，不因此强制创建 item。
模板是可复制的字段约定，不创建新的计划权威或任务状态账本。每次刷新追加一个阶段记录。

在 `shortlist` 阶段批量评估多个候选时，**无需为每个快速淘汰项重复展开完整模板**：淘汰候选可汇总为一张紧凑审计表（`Issue | 排除理由 | 一手证据（PR/分支/链接） | 结论`），仅对入选或待定候选展开下方完整字段模板。

```markdown
# Candidate collision check

- Repository / Issue:
- 拟修用户行为与预期结果:
- 症状、配置、函数、错误文案关键词:
- 可能的 owner paths:
- 执行 Operator:

## 检查记录

- 阶段：shortlist / pre-implementation / pre-publication
- Checked at（UTC，YYYY-MM-DDTHH:MM:SSZ）:
- 目标分支 / base commit:
- 搜索覆盖：open / closed-unmerged / recently merged（日期范围与理由）、远端未开 PR 分支（`ls-remote`）、正文/评论 fork 链接与近期认领者 fork:
- 查询证据：每项记录工具、完整查询及过滤、分页/截断、错误、结果链接:
- 已知正例：预期可命中的 PR、查询与实际结果；失败时的替代路径与复查:
- 相关 PR：URL、状态、head、owner overlap、实际行为覆盖或排除理由:
- 当前源码：缺陷仍在 / 已修复 / 无法判断；源码 locator 与依据（陈年候选含实测复现结果）:
- 复用先前证据（如有）：记录位置、未变范围和仍适用的理由:
- 未完成项 / 不确定性:
- 结论：eligible_for_implementation / blocked_by_existing_pr /
  residual_value_only / already_fixed / incomplete
- 结论理由、可交付范围、下一动作与 owner:
```

后续如增加只读采集器，只校验查询执行、分页和证据字段完整性；语义结论仍由 Operator
负责。空结果、字段齐全或源码 blob 相等都不自动产生 `eligible_for_implementation`。
