# IC 中的无先验观察者

[按研究问题查找 15 组实验](experiments/README.md) · [目录结构与复现指南](docs/README.md) · [独立复现包说明](REPRODUCE-AFFINE.md)

在仓库根目录用 `python -m experiments` 浏览全部编号，或用 `python -m experiments multi-switch` 查看某项研究的报告、代码、证据和复现命令。查询本身不会运行实验。下文保留原始命令；如需避免覆盖已发布的结果，使用查询给出的 `--output .runs/…` 路径。

## 每周期只采一次时，校准能漂移多少？

在可信切点上，若每个周期的校准都能任意变化，单次采样无法区分校准与作用。若一组有 `D` 个相位，作用固定且最多占 `s` 个相位，满足 `0 < 2s < D`，校准的切换次数有上限，就能给出精确的最坏周期数。

- 固定计划允许校准切换至多 `r` 次、读数翻转至多 `e` 次、标记擦除至多 `d` 次。最少需要 `D(r+2e+d+1)` 个周期，依次轮询即可达到。
- 允许根据读数选择下一相位、校准至多切换一次且无翻转时，最少需要 `D+t+d` 个周期，其中 `t` 是满足 `2^t ≥ 2s+t+1` 的最小非负整数。例如 16 个相位、最多两个作用相位、无擦除时，固定计划需要 32 周期，自适应计划需要 19 周期。
- 允许多次切换时，设 `r≥2`、`m=floor(r/2)+1` 且 `D≥2m+1`。无读数翻转时，自适应最坏周期数恰为 `mD+r+2(r mod 2)+d`。16 个相位、最多 3 次切换且无擦除时，自适应计划需要 37 周期，固定计划需要 64 周期。另有读数翻转时，需按 `R=r+2e` 重新计算规模条件。有翻转且 `r≥1` 时，令 `m=floor(R/2)+1`，要求 `D≥2m+1`。最优周期数为 `mD+R+d` 加一项修正。正偶数 `r` 加 0，`r=1` 加 1，奇数 `r≥3` 加 2。详见[多次切换证明及小规模例外](MULTI-SWITCH-PAPER.md)和[完整复核记录](switch-probe-results/walk-audit.json)。
- 原生电路反例展示了误判风险。按最多一次切换设计的观察者遇到两次切换时，无作用的世界可以与存在单相位作用的世界产生完全相同的主动读数。结论仅在所列模型内成立，尚未经过外部设备验证，也无法单凭这些读数判定作用来自系统外部。

```sh
python -m run_switch_probe --verify
python -m run_multi_switch --verify
python -m unittest test_switch_probe test_multi_switch test_ordered_clock test_prefix_supports
```

仪器接口可加 `--early-stop`，在只剩一个可能的作用集合时结束。10 条归档记录中，5 条能提前停止，另 5 条需要最后一个读数。该选项枚举至多 100,000 个候选集合，默认关闭。详情见[提前判定检查](MULTI-SWITCH-PAPER.md#9-first-identifying-prefix)。

[推导与证据边界](BOUNDED-SWITCH-PAPER.md) · [固定与自适应算法](switch_probe.py) · [独立仪器接口与盲测流程](BOUNDED-SWITCH-PAPER.md#6-interface-for-a-separate-instrument) · [逐例读数](switch-probe-results/readings.json) · [复核记录](switch-probe-results/verification.json) · [复现说明](REPRODUCE-AFFINE.md)

## 原生 IC 等价类规模实验

观察者根据公共时钟和三个绑定回执搜索能重放同一历史的普通世界与外控世界。对照接口再读取三个端口的本地输入。每种接口分别在 4、8、12 帧窗口核算初始胞元数、见证与普通候选的排除区间。

```sh
python -m run_scale
python -m verify_scale
```

需要 Python 3.10 或更新版本，无第三方依赖。两条命令默认使用 `scale-results/`，支持 `--output PATH` 和 `--jobs N`。可使用 `run_scale --limit-interactions N` 在单独的输出目录生成预算中断记录。

- [研究报告](SCALE-REPORT.md) 对比两种接口的见证、覆盖范围与规模界限。
- [冻结矩阵](scale-experiment-matrix.json) 登记种子、两个接口、三个帧窗、等价配对和语法外压力用例。
- [运行清单](scale-results/manifest.json) 索引[世界轨迹](scale-results/worlds.jsonl.gz)、[观察者轨迹](scale-results/observer.jsonl.gz)和[逐前缀见证与界限](scale-results/prefixes.json)。[独立复核](scale-results/verification.json)记录重放及穷举结果。

## 被动规模差距复查

复查以冻结基线中的外控见证成本为预算。先按信号的消费次数收紧单前驱普通候选的成本下限，再搜索带一个有序 XOR 合流的普通候选。三个帧窗沿用 4、8、12 帧。`x` 接口另行检验共享确定性回执规律。

```sh
python -m run_scale_followup
python -m verify_scale_followup
```

两条命令默认读取 `scale-results/` 并使用 `scale-followup-results/`。可以用 `--baseline PATH` 和 `--output PATH` 指定目录。`run_scale_followup --limit-interactions N` 可在单独的输出目录记录主矩阵的搜索中断。

- [复查报告](SCALE-FOLLOWUP-REPORT.md) 记录基线排除结论的变化。
- [逐前缀证书](scale-followup-results/prefixes.json) 保存基线、单前驱补查和加入 XOR 后的三个结果。[运行清单](scale-followup-results/manifest.json) 索引新轨迹及 [`x` 冲突证书](scale-followup-results/x-conflicts.json)。[独立复核](scale-followup-results/verification.json) 记录轨迹重放、穷举与对照运行结果。

## 延迟脉冲的规模优势

用 2 至 6 位原生计数器在每个周期末尾向端口 0 发出一帧脉冲。分别核验首次触发前、首次触发时和第二次触发时的被动前缀，并比较预载事件带、同原语的普通本地计数器和两种更新方式的普通移位环。

```sh
python -m run_scale_separation
python -m verify_scale_separation
```

两条命令默认使用 `scale-separation-results/`，均支持 `--output PATH`。 [研究报告](SCALE-SEPARATION-REPORT.md) · [运行清单](scale-separation-results/manifest.json) · [逐前缀证书](scale-separation-results/prefixes.json) · [独立复核](scale-separation-results/verification.json)

## 已知时钟下的最小仿射状态

给定交替时钟，有限多路回执的最少仿射状态位数等于两拍差分的最短共同递推阶数。复现程序生成可校验的最小性证书，并重放仿射与布尔见证的原生轨迹。

```sh
python -m run_affine_realization
python -m run_affine_realization --verify
```

[英文研究稿 HTML](AFFINE-REALIZATION-PAPER.html) · [Markdown](AFFINE-REALIZATION-PAPER.md) · [证书](affine-realization-results/certificates.json) · [复核记录](affine-realization-results/verification.json)

当普通电路只可读取部分时钟相位时，最少状态位取决于相位位置。相位对照程序验证有限窗公式、最优接入位置和四条原生规约轨迹。

```sh
python -m run_visible_realization
python -m run_visible_realization --verify
```

[相位对照证书](visible-realization-results/certificates.json) · [复现说明](REPRODUCE-AFFINE.md)

当单路脉冲位于每个周期的末帧时，可以精确计算受限仿射模型与记录的联合汉明距离。复现程序允许候选改变相位信号，并另行检查回执保持可信时所需的最少输入改动。

```sh
python -m run_phase_noise
python -m run_phase_noise --verify
```

[噪声对照证书](phase-noise-results/certificates.json) · [复核记录](phase-noise-results/verification.json)

相位接入具有不同价格时，可以在预算内精确最小化仿射状态位数。复现程序覆盖任意有限窗、包含非目标相位的受限候选，以及二进制编码的稀疏大周期。

```sh
python -m run_tap_design
python -m run_tap_design --verify
```

[加权设计证书](tap-design-results/certificates.json) · [复核记录](tap-design-results/verification.json)

## 可信切点下的主动外控辨识

在固定规律之前钳位目标输入，从未知的相位校准中分离稀疏的规律后作用。实验分别核算必须钳位的相位槽和返回的奇偶校验位，并重放主动读数仍然无法区分的内生复制对照。

```sh
python -m run_phase_probe
python -m run_phase_probe --verify
```

[英文研究稿 HTML](PHASE-INTERVENTION-PAPER.html) · [Markdown](PHASE-INTERVENTION-PAPER.md) · [主动读数](phase-probe-results/readings.json) · [复核记录](phase-probe-results/verification.json)

逐帧读数允许翻转或擦除时，自适应钳位可以节省实际采样次数。复现程序逐槽核对原生停止条件，并分别记录钳位次数和经过的时钟槽数。

```sh
python -m run_raw_probe
python -m run_raw_probe --verify
```

[自适应钳位记录](raw-probe-results/readings.json) · [复核记录](raw-probe-results/verification.json)

校准可以在每个周期、每个相位组独立变化时，同一周期内的比较仍能消除校准。研究稿给出固定计划在原始读数发生翻转和擦除时可辨识的充要条件，并对任意整数采样上限给出钳位次数与完整周期数的精确最优值。奇数上限时，保留原始读数可以比只保留不重叠的成对比较更早完成辨识。每组每周期只采一次，即使覆盖所有相位也可能无法辨识。

```sh
python -m run_drift_probe
python -m run_drift_probe --verify
```

[校准漂移实验](drift-probe-results/readings.json) · [复核记录](drift-probe-results/verification.json)

## 环境组件干扰实验

整套扩展矩阵的每个原用例都加入两组环境组件对照。断开组只增加网内规约，接入组在选定时隙由独立环境网络驱动目标的本地输入。实验比较原回执历史与增加目标输入审计线后的因果可辨识性。

```sh
python -m run_environment
python -m verify_environment
```

两条命令默认使用 `environment-results/`，都支持 `--output PATH` 和 `--jobs N`。需要 Python 3.10 或更新版本，无第三方依赖。

- [干扰实验报告](ENVIRONMENT-REPORT.md) 记录外部作用与环境干扰的匹配见证、抵消和可辨识条件。
- [冻结干扰矩阵](environment-experiment-matrix.json) 引用完整扩展矩阵，登记每个用例的两种干扰接法。
- [原生轨迹清单](environment-results/manifest.json) 索引每个用例两种接法的机器可读原生轨迹。[独立复核](environment-results/verification.json) 保留逐帧因果真值和对照结果。[可辨识性数据](environment-results/identifiability.json) 记录按观察历史分组的结果和具体见证。

## 扩大世界的配对实验

小世界通过外部作用翻转目标回执。大世界只把同一二值规律下的普通实体接入目标的本地工况线。两边使用同一张从空表启动的 IC 观察图。

需要 Python 3.10 或更新版本，无第三方依赖。在仓库根目录运行下面两条命令。默认输出到 `expanded-results/`。两条命令都支持 `--output PATH` 和 `--jobs N`。

```sh
python -m run_expanded
python -m verify_expanded
```

- [研究报告](EXPANDED-REPORT.md) 记录回路不变量、匹配见证、最短反例和增加本地观测线后的可辨识性。
- [冻结矩阵](expanded-experiment-matrix.json) 记录配对、接线对照、预算与调度。
- [配对轨迹清单](expanded-results/manifest.json) 索引 gzip 压缩的 JSONL。每行包含一组配对的初态、逐步规约、终态、观察者输出与目标输入读数。
- [运行摘要](expanded-results/summary.json) 和[独立复核](expanded-results/verification.json) 记录覆盖范围与逐对结果。

## 原始被动观察实验

这个实验检验被动观察者何时能发现异常、定位异常回执的端口，以及确定该异常是否源于外控。它从空预测表启动。世界的正常规律、触发工况、外控位置和实验标签留在实验装配与独立验证侧。

需要 Python 3.10 或更新版本，无第三方依赖。在仓库根目录运行：

```sh
python -m observe_outsider analyze
python -m observe_outsider run
python -m observe_outsider verify
```

三条命令都可用 `--output PATH` 指定结果目录。`run --limit-interactions N` 可产生带部分归约轨迹的诊断结果，建议为此指定单独的目录。

- [研究报告](REPORT.md) 记录可识别条件、归约结果和最小反例。
- [预注册矩阵](experiment-matrix.json) 记录实验世界、预算、调度与预期结果。
- [可识别性数据](results/identifiability.json) 包含候选世界、最短见证、最坏期限与反例，[前缀数据](results/prefixes.json) 逐段列出原生历史的相容世界。
- [原生运行摘要](results/summary.json) 和[运行清单](results/manifest.json) 索引三份逐例轨迹。[第 1 部分](results/results-01.jsonl.gz) · [第 2 部分](results/results-02.jsonl.gz) · [第 3 部分](results/results-03.jsonl.gz)
- [独立验证结果](results/verification.json) 记录逐例重放的结论。
