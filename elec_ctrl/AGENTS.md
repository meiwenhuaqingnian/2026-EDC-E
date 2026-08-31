# Repository Guidelines

## 项目结构与模块组织

`run.py` 是推荐的端到端入口。核心代码位于 `puzzle_sim/`：
`geometry.py` 定义几何与数据模型，`cutter.py` 和 `scatter.py` 负责切割与
场景生成，`detector.py` 负责图像分割，`plan_pieces.py` 负责模板匹配和
位姿规划。测试位于 `puzzle_sim/tests/`，竞赛原始资料位于 `docs/E题/`。
`output/` 保存生成的图片、JSON 和报告；仅在有意更新示例或测试基准时提交。

## 构建、测试与开发命令

使用独立 Conda 环境安装运行和测试依赖：

```powershell
conda create -n puzzle-repro python=3.11 -y
conda activate puzzle-repro
python -m pip install -r requirements.txt
```

运行固定种子的完整流程：

```powershell
python run.py 7 poly
```

切割模式可选 `poly`、`guillotine` 或 `grid`。运行全部测试：

```powershell
python -m pytest puzzle_sim\tests -q
```

审计多随机种子下的重叠、越界和生成约束：

```powershell
python verify_no_overlap.py --seeds 30 --cuts poly,guillotine,grid --width 6.3 --height 9.0 --no-viz
```

## 编码风格与命名约定

使用四空格缩进；函数和变量采用 `snake_case`，类采用 `PascalCase`，常量采用
全大写命名。新增公共函数应带类型标注；几何、坐标或角度语义不直观时添加简短
docstring。内部几何统一使用厘米，仅在渲染或图像处理边界转换为像素。仓库目前
没有强制格式化或 lint 工具，应遵循相邻代码风格。

## 测试规范

测试框架为 pytest。测试文件命名为 `test_*.py`，测试函数命名为 `test_*`。
修复缺陷时应先添加能够复现问题的回归测试。随机流程必须使用固定种子，并验证
不重叠、不越界、顶点数、面积守恒和拟合误差等几何不变量。

## 提交与 Pull Request 规范

Git 历史较少；现有提交采用简短祈使句，并可使用 `docs:` 等类型前缀。每个提交
只处理一个主题。PR 应说明算法或行为变化、列出实际执行的验证命令、关联相关
Issue；若可视化输出发生变化，应附修改前后的图片。

## 仓库卫生

不要提交虚拟环境、`__pycache__/`、`.pytest_cache/` 或机器专用绝对路径。
修改时保持主链路清晰：生成 → 散落 → 检测 → 匹配 → 规划。
