# Safe Repository Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 删除项目中明确可再生且不影响三模式运行的本地产物，并验证完整测试和模式分派保持正常。

**Architecture:** 先用 Git 跟踪状态和绝对路径边界校验建立删除白名单，再仅删除白名单内的忽略文件。删除后通过完整 pytest、入口对象身份断言和目录复盘形成闭环。

**Tech Stack:** PowerShell 7、Git、Python 3.11、Conda `puzzle-repro`、pytest

## Global Constraints

- 只删除已被 Git 忽略、能够自动重建且不影响当前三模式运行的本地产物。
- 保留 `.worktrees/`、`a4_corners.json`、`output/`、源码、测试、竞赛资料和编辑器配置。
- 模式 1/2 必须继续调用 `矩形框界定版.pick_liu_nitian.main`。
- 模式 3 必须继续调用 `poker_puzzle.question3.main`。
- 不连接摄像头或实体串口。

---

### Task 1: 受控删除可再生产物

**Files:**
- Delete: `tmp/`
- Delete: `camera_diagnostics/`
- Delete: `.pytest_cache/`
- Delete: `.pytest-merge-tmp/`
- Delete: all `__pycache__/` directories under the repository
- Delete: `debug.log`
- Delete: `tmp_camera_format_probe.py`
- Preserve: `.worktrees/`
- Preserve: `a4_corners.json`
- Preserve: `output/`

**Interfaces:**
- Consumes: Git 忽略规则和仓库绝对根路径。
- Produces: 不包含上述可再生产物、但保留所有运行所需文件的工作区。

- [x] **Step 1: 记录清理前大小**

Run:

```powershell
Get-ChildItem tmp,camera_diagnostics -Recurse -File -Force -ErrorAction SilentlyContinue |
    Measure-Object Length -Sum
```

Expected: 输出待清理临时文件的总字节数。

- [x] **Step 2: 验证目标未被 Git 跟踪**

Run:

```powershell
$tracked = git ls-files
$tracked | Where-Object {
    $_ -eq 'debug.log' -or
    $_ -eq 'tmp_camera_format_probe.py' -or
    $_ -match '(^|/)(__pycache__|\.pytest_cache|\.pytest-merge-tmp|tmp|camera_diagnostics)(/|$)'
}
```

Expected: 无输出。

- [x] **Step 3: 解析并验证删除目标**

在 PowerShell 中把每个存在的目标解析为绝对路径，并确认每个路径均以
`D:\Documents\code\python\2026-EI\` 开头；递归发现的目录名称只能是
`__pycache__`。若任一目标越界，立即停止且不删除。

- [x] **Step 4: 删除白名单目标**

使用同一个 PowerShell 进程中的 `Remove-Item -LiteralPath` 删除已验证的文件；
目录使用 `-Recurse -Force`。不得使用通配符作为最终删除目标，不得删除
`.worktrees`、`a4_corners.json` 或 `output`。

- [x] **Step 5: 确认白名单目标已清空**

Run:

```powershell
git status --ignored --short
```

Expected: 不再出现本任务删除的目标；仍可出现 `.worktrees/`、`a4_corners.json`、
`.idea/` 和 `.vscode/`。

### Task 2: 验证主链路与仓库状态

**Files:**
- Test: `puzzle_sim/tests/`
- Inspect: `puzzle_sim/modes.py`
- Inspect: `矩形框界定版/pick_liu_nitian.py`
- Inspect: `poker_puzzle/question3.py`

**Interfaces:**
- Consumes: Task 1 清理后的工作区。
- Produces: 测试结果、入口身份断言和释放空间统计。

- [x] **Step 1: 运行完整测试**

Run:

```powershell
conda run -n puzzle-repro python -m pytest puzzle_sim\tests -q
```

Expected: pytest 全部通过。

- [x] **Step 2: 验证三模式默认入口**

Run:

```powershell
conda run -n puzzle-repro python -c "from puzzle_sim import modes; from 矩形框界定版 import pick_liu_nitian; from poker_puzzle import question3; assert modes.run_full_camera_mode.__kwdefaults__['session_fn'] is pick_liu_nitian.main; assert modes.run_poker_camera_mode.__kwdefaults__['session_fn'] is question3.main; assert modes.dispatch_mode.__kwdefaults__['full_session_fn'] is pick_liu_nitian.main; assert modes.dispatch_mode.__kwdefaults__['poker_session_fn'] is question3.main; print('mode routes OK')"
```

Expected: `mode routes OK`。

- [x] **Step 3: 检查 Git 状态**

Run:

```powershell
git status --short
```

Expected: 只显示本实施计划文件；被删除目标均为忽略文件，因此不产生删除记录。

- [x] **Step 4: 报告清理结果**

重新统计仓库目录大小，以清理前后字节数之差报告释放空间；同时列出明确保留的
`.worktrees/`、`a4_corners.json` 和 `output/`，避免把“未删除”误报为遗漏。

- [ ] **Step 5: 提交实施计划**

```powershell
git add docs/superpowers/plans/2026-07-30-safe-repository-cleanup.md
git commit -m "docs: plan safe repository cleanup"
```
