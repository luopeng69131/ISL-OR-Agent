<div align="center">

# ISL-OR-Agent

**为低轨卫星流量工程自动建立数学模型并求解**

[English](README.md) · 简体中文

[自动建模与求解](#自动建模与求解) · [快速开始](#快速开始) · [仿真器指南](docs/simulator.md) · [轨道数据](docs/orbital-data.md)

</div>

<p align="center">
  <img src="assets/scenario.jpg" width="720" alt="地面网关停用后，卫星网络通过激光星间链路将应急视频流送往另一座可用网关">
</p>
<p align="center"><em>星间链路让卫星可以转接到其他网关。新路径还需要满足业务的带宽和时延要求。</em></p>

当地面网关停用时，低轨卫星网络可以沿星间链路把视频流送到另一座网关。可用路径需要满足时延上限，分流后的总速率也要达到业务要求。多条流还会争用同一批星间链路和下行容量。能接纳哪些保障流，取决于它们从哪里下行，以及每条路径能分到多少带宽。

**ISL-OR-Agent 将这些工程规则转化为可执行的优化程序。** 具备工具调用能力的大语言模型 Agent 读取规则和开发实例，自动建立数学优化模型，并编写调用求解器的代码。生成的程序可在相同服务规则下求解新实例，每次输出都可以交给仿真器独立回放。

## 自动建模与求解

<p align="center">
  <img src="assets/framework.svg" width="900" alt="ISL-OR-Agent 从工程规格生成数学模型和求解程序，再独立核验流量分配">
</p>
<p align="center"><em>Agent 按服务规格生成并测试求解程序。定稿的程序处理新实例，仿真器独立核验每次分配。</em></p>

1. **从规则建立模型。** Agent 从工程规格中提取准入、网关选择和路径速率三类决策，将服务规则写成变量和约束，并在 `MODEL.md` 中记录对应关系。
2. **编写并测试求解程序。** Agent 实现 `solve.py`，在开发实例上运行，并设计应通过和应被拒绝的规则用例。程序定稿前，Agent 根据检查结果修订模型和代码。
3. **求解当前实例。** 程序读取当前拓扑、容量和流量需求并构造优化问题。求解器先最大化已准入保障流的总权重，固定该值后再最大化总交付带宽。程序输出准入结果以及所选路径和分配速率。
4. **独立核验分配。** 仿真器从输出的路径速率重算链路和网关负载，检验共享容量、端到端传播时延、准入要求和声明的停用场景。核验报告记录实际交付情况，并定位违规约束。

### 服务规则改变后，模型怎么变

在单出口规则下，一条流可以分到通往同一网关的多条路径。加入停用保障后，正常状态下接纳的保障流，在每个声明的停用场景中都要保持最低速率。模型需要给每个停用场景分别分配路径速率，并让这些分配共享正常状态的准入决定。这样，求解器在接纳业务前就能把所需的备用容量算进去。下方的四星示例可以回放这条规则。

改动服务规则时，Agent 根据新规格生成并测试对应的求解程序。在规则相同的情况下，变更拓扑、容量或流量需求可以直接交给定稿的程序。仓库提供[建模任务包与程序执行接口](src/isl_or_agent/workflow.py)、[两阶段 COPT 示例](examples/copt_single_egress.py)和[独立仿真器](src/isl_or_agent/simulator.py)。

## 快速开始

请使用 Python 3.8 或更新版本。仿真器与入门示例运行时使用 Python 标准库。

```sh
git clone https://github.com/luopeng69131/ISL-OR-Agent.git
cd ISL-OR-Agent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

### 运行一次网关停用仿真

示例使用合成的四星网络，包含两座地面网关、一条有保障的视频流和一条尽力而为的业务流。运行示例后，可以通过同一个仿真接口回放这份分配，或换成自己的程序输出。

```sh
isl-or-agent demo --output-dir demo-output
isl-or-agent simulate demo-output/instance.json demo-output/allocation.json \
  --output demo-output/replay.json
```

| 运行状态 | 视频流使用的网关 | 已准入保障业务权重 | 总交付速率 |
| --- | --- | ---: | ---: |
| 正常 | 西侧网关，两条路径分别承担 6 和 4 Mbit/s | 5 | 13 Mbit/s |
| 西侧网关停用 | 东侧网关，备用路径承载 8 Mbit/s | 5 | 8 Mbit/s |

正常计划还为尽力业务交付 3 Mbit/s。网关停用时，备用容量保证视频流仍达到 8 Mbit/s 的最低速率。输出目录中的 `instance.json` 包含网络与业务需求，`allocation.json` 记录分配的路径和速率，`report.json` 保存核验结果。第二条命令将回放结果写入 `replay.json`。

可以运行 `isl-or-agent demo --backup-capacity 7 --output-dir tight-backup`，将备用容量改为 7 Mbit/s。仿真器会在回放同一份分配时指出超载链路，记录违反的约束，并以状态码 1 退出。

## 配置自己的场景

| 可调整的输入 | 可以研究的问题 |
| --- | --- |
| 卫星、有向星间链路、地面网关、容量和传播时延 | 星间共享路径与下行链路的瓶颈 |
| 业务源节点、需求速率、保障最低速率、路径时延上限和优先权重 | 服务承诺如何影响准入与带宽分配 |
| 候选路径、可用网关 | 固定或可选单出口、多路径与多出口策略 |
| 共享配额和停用网关 | 业务配额约束，以及每种停用情形下能否保留已准入业务的保障 |

仿真模式与服务规则对应。`F` 使用固定出口，`S` 为每条获得服务的业务流选择一个出口，`M` 允许多个出口。`P` 在单出口规则上增加出口许可名单和尽力业务上限，`Q` 指定出口数量和共享配额，`R` 建模单网关停用保障。`simulate` 默认读取分配记录中的 `spec` 字段，也可以通过 `--mode` 指定规则。

回放报告包含可行性与违规原因、路径和业务流的速率、链路和网关负载，以及准入和吞吐量目标。`R` 模式还分别报告各个网关停用情形的结果。完整 JSON 字段、单位和报告结构见[仿真器指南](docs/simulator.md)。

## 接入建模 Agent 或求解器

导出包含 `SPECIFICATION.md`、`SERVICE_RULE.md` 和 `instance.json` 的任务包，将要实现的服务规则和一个具体的网络流量实例一起交给 Agent。

```sh
isl-or-agent packet demo-output/instance.json --mode R \
  --output-dir modeling-task
```

让具备工具调用能力的建模 Agent 按 `SPECIFICATION.md` 中的流程工作，将数学建模结果写入 `MODEL.md`，编写符合 `python solve.py INPUT OUTPUT` 接口的程序。程序就绪后，用同一服务规则运行并核验分配。

```sh
isl-or-agent run-solver modeling-task/instance.json modeling-task/solve.py \
  --mode R --output-dir agent-output --timeout 60
```

运行后，输出目录中会写入 `allocation.json` 和 `report.json`。也可以用仓库已有的[COPT 示例](examples/copt_single_egress.py)体验同一接口。该示例实现可选单出口下的两阶段优化，使用用户提供的 COPT 运行环境和许可证。

```sh
python -m pip install '.[copt]'
isl-or-agent run-solver demo-output/instance.json examples/copt_single_egress.py \
  --mode S --output-dir solver-output --timeout 60
```

## 从轨道根数构建场景

轨道数据适配器将 OMM 根数传播到指定时刻，筛选可用的星间链路和星地接入，再把候选路径与业务需求转换为仿真器输入。仓库中的 OMM 样例为合成数据。

```sh
python -m pip install '.[orbits]'
python -m isl_or_agent.orbits examples/orbits/synthetic-omm.json \
  examples/orbits/config.json runs/orbital.json --epoch 2026-01-01T00:00:00Z
```

输入格式和可调整的几何与业务参数见[轨道数据处理指南](docs/orbital-data.md)。

## 社区与许可证

欢迎通过 [Issues](https://github.com/luopeng69131/ISL-OR-Agent/issues) 或 Pull Request 分享新场景、求解器集成和仿真器改进。项目采用 [MIT 许可证](LICENSE)。
