# Conda 环境配置文档设计

## 目标

为 Windows 本地开发者提供一套从零开始、可验证、可排错的 Conda 环境配置流程。
Conda 负责 Python 版本与环境隔离，项目 Python 包统一通过
`python -m pip install -r requirements.txt` 安装。

## 交付文件

- 新增 `docs/Conda环境配置指南.md`：完整操作和故障排查手册。
- 更新 `README.md`：保留最短可执行步骤，并链接完整手册。

## 支持条件

- Python 最低版本：3.10。
- 推荐版本：Python 3.11。
- 环境名称：`puzzle-repro`。
- 不复用 `base` 或已有复杂环境。
- 不新增 `environment.yml`，避免与 `requirements.txt` 形成两套依赖来源。

## 完整手册内容

1. Anaconda 与 Miniconda 的适用范围；
2. 检查 Conda 安装和初始化 PowerShell；
3. 创建、激活 `puzzle-repro`；
4. 确认 `python`、`pip` 路径来自当前环境；
5. 使用 `requirements.txt` 安装依赖；
6. 验证 Python、NumPy、OpenCV、Pillow、pytest 和 matplotlib；
7. 运行固定种子、三种切割模式、测试和多种子审计；
8. 退出、更新、导出、迁移、删除和重建环境；
9. 排查 `conda activate` 失败、Windows Store Python 抢占、缺少 `cv2`、
   NumPy 导入崩溃、共享环境冲突和控制台编码问题；
10. 给出成功验收清单。

## README 内容

README 的环境章节只保留：

- 环境要求；
- 创建、激活、安装、运行的复制即用命令；
- 环境路径验证命令；
- 完整 Conda 指南链接；
- 测试与审计命令。

## 验证标准

- 所有命令适用于仓库根目录下的 Windows PowerShell。
- 依赖名称与 `requirements.txt` 一致。
- README 链接指向真实文件。
- 不要求修改系统全局 Python 或永久依赖 `base`。
- Markdown 无空白错误。
- 运行现有测试，确认只修改文档。
