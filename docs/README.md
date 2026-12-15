# 怎样复现一项实验

[原始问题](../README.md) · [实验历程](RESEARCH_JOURNEY.md) · [主线实验](../experiments/README.md) · [延伸研究归档](../experiments/archive/README.md)

在仓库根目录使用 Python 3.10 或以上版本。实验和索引只需要标准库。

```sh
python -m experiments                 # 查看主线
python -m experiments --archived      # 查看归档
python -m experiments phase-probe     # 查看一项研究的文件和复现命令
```

查询不运行实验。复制最后一条命令打印的步骤，依次生成和复核。新结果写入 `.runs/<编号>/`，重复运行会覆盖该编号的本地结果。不指定 `--output` 时，生成器和部分复核器会写回发布目录。

只想核对主动干预反例，可直接读取已发布的 62 条轨迹，不必重新生成：

```sh
python -m run_phase_probe --verify
```

## 复核拆除前提的试验

下列命令只读冻结材料，结果输出到终端；不用运行规模实验，也不会覆盖证据。

```sh
python -m assumption_audit --verify            # 共享规律、端口绑定与输入可见性
python -m assumption_audit.local --verify      # 只看各端口本地记录
python -m assumption_audit.local --schedules   # 相同本地日志可来自不同联合时序
python -m assumption_audit.local_memory       # 本地顺序与最多两状态的普通规律
python -m unittest tests.test_local_memory    # 另用完整状态表检查边界案例
```

前两项逐项比对已发布的 [规律与接口复核](../assumption_audit/results.json) 和 [本地记录复核](../assumption_audit/local-results.json)；记忆试验将摘要输出到终端，`--certificates` 可附带重放证书。三个试验复用旧的 [108 个重叠窗口](../scale-results/prefixes.json)，不是 108 次独立采样。规模实验的研究问题虽归档，这份输入仍是主线证据。

## 读代码与数据

观察者在网内构造和核验预测，沿用 [M21 的原生观察方法](https://github.com/zhixuanlyu-beep/local-native-computing/blob/692d62541b53cffffb7a9bf4b3d6b0b2967a8abc/docs/M21_INTERNAL_OBSERVER.md)与[从实际回执形成模型](https://github.com/zhixuanlyu-beep/Local-Self-Modeling/blob/14b7cd3ef1c36f464f0f18bea7911bb33e30dbd9/docs/FRAMEWORK_NATIVE_FORMATION.md)的思路。离线分析则沿用 [LSM 的被动辨识](https://github.com/zhixuanlyu-beep/Local-Self-Modeling/blob/14b7cd3ef1c36f464f0f18bea7911bb33e30dbd9/docs/TASK_PASSIVE.md)，筛选相同历史下仍然成立的解释。

- [规约内核](../ic_kernel.py) → [观察者](../observer.py) → [轨迹写入](../archive.py) → [独立逐端口重放](../literal_replay.py)。原始、扩展和环境实验分卷，文件名见结果目录的 `manifest.json`。
- `environment` 同时读取[扩展矩阵](../expanded-experiment-matrix.json)和[环境矩阵](../environment-experiment-matrix.json)，不必先重跑扩展实验。
- `scale-followup` 默认读取已发布的 [scale-results/](../scale-results/)。若要用自己重跑的基线，给生成和复核命令都附加 `--baseline .runs/scale`。
- `switch-probe` 和 `multi-switch` 共用 [switch-probe-results/](../switch-probe-results/)；后者的 `--output` 是文件名，不是目录。
- [独立复现包](../REPRODUCE-AFFINE.md)只覆盖其中列出的研究。[构建脚本](../build_affine_reproduction.py)会覆盖仓库内同名 ZIP。独立辅助工具 [tools/search.py](../tools/search.py) 不参与实验，另需 `beautifulsoup4`、`lxml` 和自备的 `g.html`。

## 维护索引

按研究目的在 [experiments/](../experiments/) 或 [experiments/archive/](../experiments/archive/) 编辑 JSON 清单，再运行 `python -m experiments --write-index` 重建两份目录。运行 `python -m unittest discover` 检查索引和单元测试；这不代替完整轨迹重放。旁支整理见[归档边界与证据复用](../experiments/archive/SCOPE.md)。命令与证据文件路径保留，部分报告原址有跳转。
