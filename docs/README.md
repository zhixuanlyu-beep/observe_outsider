# 目录结构与复现指南

[首页](../README.md) · [按问题浏览实验](../experiments/README.md) · [独立复现包](../REPRODUCE-AFFINE.md)

## 先选问题，再找文件

在仓库根目录使用 Python 3.10 或以上版本。实验和目录查询都只需要标准库。

```sh
python -m experiments
python -m experiments scale-followup
```

第一条按主题列出编号；第二条打印该实验的报告、主要源码、输入、归档和复现命令，不启动计算。每项的模块列表是阅读入口，不是全部导入依赖。

- **想读结论或核查证据**：从[实验目录](../experiments/README.md)点开报告、结果与复核记录。先读 JSON，完整轨迹才需要解压 `.jsonl.gz`。原始、扩展和环境实验分卷，分卷名以各自的 `manifest.json` 为准。
- **想重跑实验**：复制查询输出的命令，依序生成再复核。新文件在 `.runs/<编号>/`，不会加入 Git；再次运行会覆盖该编号的本地结果。不指定 `--output` 时，生成器和部分复核器会写回发布目录。
- **想读底层机制**：[IC 规约内核](../ic_kernel.py) · [观察者](../observer.py) · [轨迹写入](../archive.py) · [独立逐端口重放](../literal_replay.py) · [原始实验复核](../verify.py)。

三个容易混淆的路径：

1. `environment` 同时读取[扩展矩阵](../expanded-experiment-matrix.json)和[环境矩阵](../environment-experiment-matrix.json)，无需先重新生成扩展轨迹。
2. `scale-followup` 默认使用已发布的 [scale-results/](../scale-results/) 作为基线。若要比较自己的基线，先跑 `scale`，再给复查的生成和复核命令**都**附加 `--baseline .runs/scale`。
3. `switch-probe` 和 `multi-switch` 共用 [switch-probe-results/](../switch-probe-results/)。后者的 `--output` 是文件名，不能写成目录。示例：

```sh
python -m run_multi_switch --output .runs/multi-switch/walk-audit.json
python -m run_multi_switch --verify --output .runs/multi-switch/walk-audit.json
```

## 文件放在哪里

| 位置 | 用途 |
| --- | --- |
| [experiments/](../experiments/) | 按主题维护 JSON 清单，生成可点击目录；不复制模型、报告或数据。 |
| 仓库根目录 | 已发布的 `python -m` 模块、论文、报告、冻结矩阵和独立复现 ZIP。源码以相邻路径定位输入，打包脚本按顶层模块名收集依赖，因此保留这些公开路径。 |
| [results/](../results/) 和各 `*-results/` | 已发布的轨迹、判定、证书和复核结果；不是临时工作目录。 |
| [tests/](../tests/) | 目录一致性与跨实验测试。原论文和 ZIP 引用的测试仍可通过顶层模块名运行。 |
| [tools/](../tools/) | 不参与实验的独立辅助脚本。`search.py` 读取工作目录中自备的 `g.html`，依赖 `beautifulsoup4` 与 `lxml`。 |

## 维护与检查

在对应主题的 JSON 清单中新增或调整实验后，运行：

```sh
python -m experiments --write-index
python -m unittest discover
```

第一条只重新生成 [experiments/README.md](../experiments/README.md)。第二条检查目录、文件引用及算法单元测试，不替代完整的轨迹重放。独立 ZIP 只覆盖[复现说明](../REPRODUCE-AFFINE.md)列出的研究，不包含整个仓库；[构建脚本](../build_affine_reproduction.py)会覆盖仓库内同名 ZIP。
