# 安全仓库清理设计

## 目标

只删除能够自动重建、已被 Git 忽略且不影响当前三模式运行的本地产物，
同时保持模式 1/2、模式 3、统一规划与串口调用链不变。

## 删除范围

- 根目录及子目录中的 `__pycache__/`；
- `.pytest_cache/` 和 `.pytest-merge-tmp/`；
- `tmp/` 中的测试、报告渲染和 PDF 解包临时产物；
- `camera_diagnostics/` 中的摄像头诊断截图；
- `debug.log`；
- `tmp_camera_format_probe.py`。

这些目标均处于 Git 忽略范围，且不作为程序导入模块、测试源文件或竞赛原始资料。

## 明确保留

- `.worktrees/`：包含 `fix/windows-camera-msmf` 独立工作树和分支；
- `a4_corners.json`：当前机器的摄像头标定数据，删除会影响现场启动体验；
- `output/`：包含 Git 已跟踪的示例输出及当前规划；
- `docs/E题/`、项目文档、源代码和测试；
- `.idea/`、`.vscode/`：虽被忽略，但本次不主动移除用户编辑器配置；
- `pick.py`、`serial_sender_node.py`、`inspect_outputs.py` 等历史或辅助脚本：
  它们仍被 README 或文档引用，不属于“明确安全删除”范围。

## 防复发

`.gitignore` 当前包含两套重复规则。清理时将合并重复段落，保留其规则并确保覆盖：

- Python 与 pytest 缓存；
- 临时目录和日志；
- 摄像头诊断与本机标定；
- IDE 文件；
- 隔离工作树。

规则合并不得扩大到 `output/`、源代码或竞赛资料。

## 安全与验证

删除前再次解析所有目标的绝对路径，确认其位于仓库根目录内，并确认没有目标被
Git 跟踪。删除后执行：

1. `git status --short`，核对只出现预期的 `.gitignore` 和设计/计划变更；
2. 在 Conda 环境 `puzzle-repro` 中运行完整 pytest；
3. 运行入口导入检查，确认模式 1/2 仍指向
   `矩形框界定版.pick_liu_nitian.main`，模式 3 仍指向
   `poker_puzzle.question3.main`；
4. 重新统计目录大小并报告释放空间。

本次不连接摄像头或实体串口，硬件端到端验证不属于安全文件清理的必要范围。
