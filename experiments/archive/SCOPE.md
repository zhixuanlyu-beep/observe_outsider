# 哪些实验回答原问题？

[原始问题](../../README.md) · [主线实验](../README.md) · [归档目录与证据](README.md)

如果内部电路和外部入口都能产生同一段端口记录，**哪项观察能让两者给出不同答案？** 主线实验改变观察者能看到什么、能干预什么，或允许普通电路使用不同的规律，检验哪些解释仍然成立。下面的实验转而比较实现成本或采样效率。

例如，普通世界 `period-7-shared` 留下了 12 帧记录。[一开始](reports/SCALE-REPORT.md#等价配对与语法边界)只准每个组件从一处取值，搜到 1,025 个胞元仍找不到普通解释。[放宽接线限制](reports/SCALE-FOLLOWUP-REPORT.md#验收对照)，允许两个输入做异或，[1,022 个胞元就能重放同一段记录](../../scale-followup-results/verification.json)。变的是允许搜索的电路，不是记录的来源。

## 这 11 项研究换了什么问题？

| 实验 | 实际比较的对象 | 为什么不能单独判定来源 |
| --- | --- | --- |
| [`scale`](reports/SCALE-REPORT.md) → [`scale-followup`](reports/SCALE-FOLLOWUP-REPORT.md) | 同一前缀下，放宽胞元预算、允许两个信号合流，会不会找回普通解释？ | 在给定接线和预算内没找到，不等于不存在。 |
| [`scale-separation`](../../SCALE-SEPARATION-REPORT.md) | 同一延迟脉冲，改用不同的电路实现要多少胞元？ | 换一组可用的逻辑元件，哪种实现更省就可能反过来。 |
| [`affine-realization`、`visible-realization`](../../AFFINE-REALIZATION-PAPER.md) | 知道时钟但只看得到部分相位时，仿射电路至少需要多少状态位？ | 下界只约束给定电路类别，不能指定谁产生了记录。 |
| [`phase-noise`、`tap-design`](../../AFFINE-REALIZATION-PAPER.md) | 读数有误时还能容忍多少差错？预算有限时选哪些相位？ | 纠错和选点并不提供作用路径的证据。 |
| [`raw-probe`](../../PHASE-INTERVENTION-PAPER.md#5-raw-receipt-noise-and-adaptive-clamp-counts)、[`drift-probe`](../../PHASE-INTERVENTION-PAPER.md#6-calibration-that-drifts-independently-across-periods) | 读数翻转、擦除或校准逐周期漂移后，还能否恢复动作？ | 即使准确恢复动作，内部电路也可能在同一位置翻转。 |
| [`switch-probe`](../../BOUNDED-SWITCH-PAPER.md) → [`multi-switch`](../../MULTI-SWITCH-PAPER.md) | 每周期只能采一次、校准变化次数受限时，何时能确定动作位置？ | 采样轮数回答“多快知道哪里翻转”，不回答“翻转来自哪里”。 |

## 同一份材料，为什么也在主线出现？

- **数据可以复用，结论要重新检验。** [前提拆解](../../assumption_audit/README.md)只取 [原始前缀](../../scale-results/prefixes.json) 中 `interface=x` 的 `history`，不采用成本、候选世界或真值标签。36 个用例各取 4、8、12 帧，形成 108 个重叠窗口。去掉[跨端口对时](../../assumption_audit/LOCAL.md)或允许[端口记忆](../../assumption_audit/LOCAL-MEMORY.md)，检验的仍是哪些普通解释可以被排除。
- **一篇论文可以回答两类问题。** [`phase-probe`](../../PHASE-INTERVENTION-PAPER.md)直接检验可信输入干预能识别什么、内部是否仍能模仿；同文的读数误差和漂移实验单独归档。

## 文件和复现

- [规模基线](reports/SCALE-REPORT.md)与[预算复查](reports/SCALE-FOLLOWUP-REPORT.md)全文放在 `reports/`，旧地址保留章节入口。
- [独立复现包](../../REPRODUCE-AFFINE.md)依赖[构建脚本](../../build_affine_reproduction.py)列出的根目录原稿。为保留包内相对链接、旧命令及已发布证据，打包原稿、运行模块和结果文件仍在原路径。
- 运行 `python -m experiments --archived` 查编号，再按[复现指南](../../docs/README.md)核对单项。
