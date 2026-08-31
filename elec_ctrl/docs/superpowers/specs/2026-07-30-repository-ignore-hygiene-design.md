# 仓库忽略与已跟踪产物清理设计

## 目标

完善根目录 `.gitignore`，并取消 Git 对已经误提交的机器生成文件和本地配置的
跟踪。取消跟踪只修改 Git 索引，文件继续保留在本机。

## 忽略范围

- Python 字节码与缓存：`__pycache__/`、`*.py[cod]`；
- pytest、coverage 和构建缓存；
- 本地虚拟环境；
- `tmp/`、`.pytest-merge-tmp/`、日志和临时文件；
- 摄像头诊断目录与临时探测脚本；
- 根目录及子目录中的 `a4_corners.json` 本机标定文件；
- `.vscode/`、`.idea/` 和操作系统元数据；
- `.worktrees/`。

## 保留范围

- `output/` 继续作为固定种子示例和协议样例由 Git 跟踪；
- 源码、测试、文档、竞赛资料和正式脚本不取消跟踪；
- 本地文件不从磁盘删除。

## 已跟踪文件处理

先通过 `git ls-files` 解析命中忽略范围的精确文件列表，再用
`git rm --cached -- <paths>` 取消跟踪。禁止对目录执行磁盘删除，也不使用
`git reset --hard`。

## 验收

1. `git check-ignore -v` 能解释各类缓存、临时文件、标定和 IDE 文件；
2. `git ls-files` 不再包含 `__pycache__`、`.pyc`、`tmp/`、诊断文件、
   `a4_corners.json` 或 `.vscode/`；
3. `output/piece_plan.json` 等示例仍由 Git 跟踪；
4. 被取消跟踪的本地标定文件和诊断文件仍存在；
5. 全套 pytest 通过。
