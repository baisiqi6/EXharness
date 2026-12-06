# PR ↔ Issue 关联检查

多人维护同一 GitHub 仓库时，可以显式开启这项 lint，要求 PR 提供 `Closes #123` 或 `Refs org/repo#123` 一类引用。
检查默认关闭。个人项目即使使用多个 agent 或会话，也建议保持关闭。

## 两种启用方式

**已有 `harness-config.json` 的项目**在配置中加入以下字段，并使用 `--config harness-config.json`。脚本只校验
`pr_checks` 与 `pr_checks.issue_link`，保留 `harness-config.json` 中其他顶层字段。省略 `pr_checks`、
省略 `issue_link` 或设置 `enabled: false` 都会输出 `disabled`。显式指定的文件若缺失、不可读，或
`pr_checks` / `pr_checks.issue_link` 配置无效（包括未知键），检查会报错。

```json
{
  "pr_checks": {
    "issue_link": {
      "enabled": true,
      "mode": "block",
      "exempt_labels": [],
      "exempt_authors": [],
      "allow_draft_skip": true,
      "allow_title_ref": false,
      "allow_plain_ref": false
    }
  }
}
```

`issue_link` 只要求布尔字段 `enabled`，其余字段的默认值如上。豁免依次检查 draft、作者和标签，作者与标签忽略大小写。
默认扫描正文，接受关系关键词后的 `#123`、`org/repo#123` 或 `https://github.com/org/repo/issues/123`，
并跳过 HTML 注释、围栏代码和行内代码。`allow_title_ref` 将标题也纳入扫描，`allow_plain_ref` 允许省略关系关键词。

**轻量 `github-first` 项目**只需复制 `check_pr_issue_link.py` 并传 `--enabled`。可用 `--mode warn`、重复的
`--exempt-label` 或 `--exempt-author`、`--no-draft-skip`、`--allow-title-ref` 和 `--allow-plain-ref` 覆盖策略。
`--config` 与 `--enabled` 及这些策略参数互斥。

本地可传 `--pr-body` 或 `--pr-body-file` 干跑，也可以传 `--pr-title`、`--label`、`--author` 和 `--draft`。
显式提供 `--event-path` 时，本地参数覆盖对应事件字段。未指定事件文件也未提供本地正文或标题时，脚本读取
`GITHUB_EVENT_PATH`。

## GitHub Actions 样例

把脚本复制到 `scripts/check_pr_issue_link.py`，先让脚本和所用配置进入基线分支，再把以下内容保存为
`.github/workflows/pr-issue-link.yml`。使用配置文件时，将最后一行的 `--enabled` 替换为
`--config harness-config.json`，并按仓库布局调整相对路径。

```yaml
name: PR issue link

on:
  pull_request:
    types: [opened, reopened, synchronize, edited, ready_for_review, converted_to_draft, labeled, unlabeled]

permissions:
  contents: read

jobs:
  issue-link:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.base.sha }}
          persist-credentials: false
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: python scripts/check_pr_issue_link.py --enabled
```

使用 `pull_request` 触发时，从 `base.sha` 检出可防止 PR 篡改脚本或配置，但 PR 仍可能修改同分支的 workflow
定义；严格门禁需配合分支保护 / CODEOWNERS 审阅 `.github/workflows/` 变更（或使用受保护的仓库/组织级 workflow），
且不应直接改为 `pull_request_target` 去执行 PR 分支代码。

## 退出码与边界

| 退出码 | 状态 |
| --- | --- |
| `0` | `passed`（匹配）、`exempt`（豁免）、`disabled`（未启用）或 `warn`（未匹配但仅告警） |
| `1` | `failed`（阻断模式下未找到引用） |
| `2` | `error`（参数冲突，或配置、事件、本地输入缺失或无效） |

默认输出 text。使用 `--format json` 可读取状态、模式、匹配、豁免原因和错误码。
脚本只校验引用语法，使用 Python 标准库且只读，不调用 GitHub API 核验编号是否存在、处于 open 状态或指向 Issue 还是 PR。
语义查重仍按 [GitHub 协作协议](../subskills/github-collaboration/SKILL.md) 执行。
