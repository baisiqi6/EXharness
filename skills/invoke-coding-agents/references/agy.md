# Antigravity CLI (`agy`)

## 实时核验

```bash
command -v agy
agy --version
agy models
agy --help
```

使用实际解析出的 `agy` binary 与当前账号可见的 `agy models` 列表，不沿用历史模型别名或旧环境假设。

## 无头只读 reviewer

```bash
cd '<repo-dir>' && \
agy \
  --model '<model>' \
  --mode plan \
  --sandbox \
  --add-dir '<extra-dir>' \
  --output-format stream-json \
  --print-timeout 300s \
  -p '<review-prompt>' \
  > '<task-log>.jsonl'
```

关键约束：

- **`-p` / `--print` 必须放在命令末尾紧跟 prompt**：避免后续 flag 被吞入或误解析；跨目录只读文件通过可重复的 `--add-dir <dir>` 显式挂接，需要指定推理档位时附加 `--effort <LEVEL>`。
- **禁止在 `--mode plan` 下同时传入 `--disable-slash-commands`**：同传会输出 `warning: --mode plan has no effect while slash command expansion is disabled.`，导致 `--mode plan` 静默失效。
- **无头模式必须显式禁调终端 / Bash**：headless `--mode plan --sandbox` 无法弹窗确认权限；模型一旦尝试调用终端或 Bash 工具，进程可能直接结束（退出码仍可能为 `0`），输出空 `response` 并返回 `denied_actions: [{"action":"command","display_name":"Bash"}]`。只读审查 Prompt 必须在已授权的 reviewer 范围内显式声明覆盖目标仓库 `AGENTS.md` 中的命令、构建或测试条款，仅使用文件读取工具（如 `read_file`）、严禁调用终端 / Bash、派生子代理（如 `invoke_subagent`）及定时器/调度工具（如 `schedule`），避免仓内执行指令带偏审查或长定时器撞上 `--print-timeout`。
- **验收不能只看退出码**：解析结果时同时确认 `response` 非空且 `denied_actions` 为空，并核对工作树零修改。
- **大变更输入瘦身**：大 PR / 大仓库送审前优先过滤纯测试 diff、聚焦核心生产文件，默认留足 `--print-timeout 300s`。

## 可观测性与身份核验

无头调用优先使用 `--output-format stream-json`，**避免使用 `--output-format json` 盲等**：

- `--output-format json` 在整轮完成前全程 0 字节缓冲，大文件深度推理时极易误判卡死。
- `--output-format stream-json` 实时逐行输出结构化事件：
  - 首行 `{"event":"init","conversation_id":"...","init":{"model":"...","cwd":"..."}}`：同时提供可定位的 `conversation_id` 与实际生效的 `model` / `cwd` 身份证据；
  - 过程 `step_update`：实时反映 `read_file` 等工具调用耗时与 `usage` 进展；
  - 末行 `result`：包含最终 `response` 与 `denied_actions`。

## 超时续跑与 Session 恢复

长上下文或大文件推理触发 `--print-timeout` 时，进程会返回退出码 `3`（`DEADLINE_EXCEEDED`）。不要从头重跑：直接从 `stream-json` 首行 `init` 事件的顶层 `conversation_id` 提取会话 ID，使用 `--resume`（`--conversation` / `-r` 的别名）无损续跑并复用前序上下文与 prompt cache：

```bash
cd '<repo-dir>' && \
agy \
  --resume '<conversation-id>' \
  --model '<model>' \
  --mode plan \
  --sandbox \
  --output-format stream-json \
  --print-timeout 300s \
  -p '请直接基于已读取的上下文继续输出最终评审结论，严禁调用终端或 Bash。' \
  > '<task-log>-resume.jsonl'
```

续跑后同样按 `stream-json` 末行检查 `response` 非空且 `denied_actions` 为空，并独立核对目标仓库零修改。

## 可写 worker 与权限边界

- 常规只读审查坚持 `--mode plan --sandbox`；不要为绕过工具拒权而把只读 reviewer 改成可写权限。
- `--dangerously-skip-permissions` 仅限已获授权且具备外部隔离的专用 worktree，不代表获得 Git remote、合并、部署或生产 mutation authority。
- 仅使用 `stream-json` 事件、文件产物、Git 状态与独立测试作为监督和验收证据，不索取或转述 private chain-of-thought。
