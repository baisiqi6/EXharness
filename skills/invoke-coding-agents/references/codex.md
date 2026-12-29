# Codex CLI

## 实时核验

```bash
which -a codex
command -v codex
codex --version
codex exec --help
```

同一宿主机可能并存多个 `codex`（例如 `PATH` 安装版与桌面应用内置新版）；版本号不一致时显式指定目标 binary 绝对路径。Codex 可以使用 `--skip-git-repo-check` 在非 Git 目录运行；代码任务仍优先在 Git repo/worktree 中执行，以便检查变更。

新版 CLI（如 0.180+）已将 `-c/--config` 标为 deprecated；若帮助显示支持专用 flag（如 `--effort <LEVEL>`、`--sandbox`、`--no-subagents`、`--no-read-memories`、`--ignore-user-config`），优先使用专用 flag 避免弃用告警。
大型仓库的 `AGENTS.md` 超过默认 32KB 预算时，显式传入 `-c project_doc_max_bytes=65536`
（或合适上限），避免后半段规范被静默截断。

## 只读 reviewer

```bash
codex exec \
  --cd '<project-dir>' \
  --sandbox read-only \
  --json \
  --model '<current-model>' \
  '独立审查当前变更；不得修改文件。按严重度输出 findings 和最终 verdict。'
```

只读审查认证、权限或路径策略变更时，用「路径规范化」「规则匹配一致性」等中性工程术语准确描述审查范围，以减少上游安全分类误报。

## 可写 worker

```bash
codex exec \
  --cd '<worktree-dir>' \
  --sandbox workspace-write \
  --json \
  --model '<current-model>' \
  '请直接读取并修改 <file-allowlist> 内的文件，完成后运行 <test-command>。执行 task 文件中的有界实现；不得 commit、push、merge、deploy。'
```

- `codex exec` 使用 `--ignore-user-config` 时，显式传入 `-c approval_policy="never"`，避免非交互审批警告。
- 任务描述使用清晰、中性的工程术语（如「配置解析」「参数边界检查」「状态机回退」），位置参数 prompt
  首句以显式工具动作起手（直接读取并修改允许文件、运行验收命令），给出文件白名单与验收命令；可在当前
  CLI 支持时配合 `--reasoning-summary auto` 降低偶发 0-token 空退概率。可用 `-o <last.txt>` 保存最终输出。
- worker 在数秒内空退（`exit 0`、`reasoning_output_tokens=0`、工作树零 diff）时，记录现象并暂停派单，
  由用户明确授权后续方案或指定替代 worker 通道，不得静默切换。
- **宿主机重启或断连后防双写。** 即使宿主机或运行时提示后台任务已停止，重启可写 worker 前仍用
  `ps` / `pgrep` 核对进程及其工作目录，确认没有残留外部 CLI 仍在写同一 worktree。每次重试用新的
  JSONL 文件名，例如 `worker-attempt2.jsonl`。

避免使用 `--dangerously-bypass-approvals-and-sandbox`；只有外部已经提供等强隔离并明确授权时才可考虑。`workspace-write` 也不等于获得 Git remote 或生产 authority。

`--sandbox workspace-write` 默认禁止监听本地端口（如 `127.0.0.1` HTTP 服务或拉起真机浏览器集成测试）以及写入工作树之外的 `$HOME` 缓存目录。凡验收涉及本地端口监听、浏览器实测或 `$HOME` 缓存写入的任务，派单契约应提前拆成「Worker 只跑纯单测/静态检查，Operator 在宿主机执行真机集成验收」，避免 Worker 反复撞 `EPERM` 后触发停止条件。

Go 仓库可在宿主机预热 `go mod download` 后，派单时显式传入 `GOCACHE=/tmp/<task>-gocache`，
避开 `$HOME` 缓存目录写权限限制。`.NET`/MSBuild 等依赖本地 IPC/socket 的测试（如报 `MSB1025`）
同样拆分验收，Worker 专注改码与静态检查，Operator 在宿主机跑测试。

## Session 与输出

`--json` 把事件作为 JSONL 输出；provider-native session 通常保存在：

```text
~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl
```

恢复前查看当前 CLI 帮助：

```bash
codex exec resume --help
```

`codex exec resume` 不接受 `--cd` 参数，恢复会话前先 `cd '<worktree-dir>'`，避免触发
`Not inside a trusted directory`。然后使用显式 session ID，避免 `--last` 在多个项目并行时续接到错误任务。

部分版本的 `codex exec resume` 未提供 `--sandbox`。用 `--ignore-user-config` 恢复可写 worker 时，显式传入
`-c sandbox_mode="workspace-write" -c approval_policy="never"`，避免会话静默落回只读，或因交互审批策略被拒绝。

Codex CLI 的 `model_context_window` 是客户端预算，不能单独证明服务端模型具有相同上下文容量。模型和上下文判断应以当前 model catalog/service 事实为准。
