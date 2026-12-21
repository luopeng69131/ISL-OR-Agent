<div align="center">

# ISL-OR-Agent

**面向低轨卫星网络的可配置流量工程仿真器**

[English](README.md) · 简体中文

[快速开始](#快速开始) · [仿真器指南](docs/simulator.md) · [轨道数据](docs/orbital-data.md)

</div>

<p align="center">
  <img src="assets/scenario.jpg" width="720" alt="地面网关停用后，卫星网络通过激光星间链路将应急视频流送往另一座可用网关">
</p>
<p align="center"><em>星间链路让卫星可以转接到其他网关。新路径还需要满足业务的带宽和时延要求。</em></p>

当地面网关停用时，低轨卫星网络可以经星间链路将流量送往其他网关。视频通话仍然需要足够的带宽和较低的时延，多条业务流也会争用星间链路和下行容量。**ISL-OR-Agent 将流量准入、出口网关选择和路径带宽分配放在同一个模型中。** 你可以用仿真器配置这些条件，回放自己的分配方案，观察不同网关停用时的业务表现。

## 从服务规则到可核验的分配

<p align="center">
  <img src="assets/framework.svg" width="900" alt="ISL-OR-Agent 将工程规格转换为求解程序，再独立核验程序导出的流量分配">
</p>

1. **描述服务规则。** 建模任务包含一个网络快照、业务需求、工程规格和出口规则。
2. **生成求解程序。** Agent 将规则写成数学约束，实现优化目标，并在交付之前运行可执行的规则检查。
3. **回放并核验。** 仿真器从路径流量重建分配，独立检查链路容量、时延和服务规则。同一求解程序还可以在规则不变时处理新的网络快照或工作负载。

可以从[建模流程](src/isl_or_agent/workflow.py)和[仿真器入口](src/isl_or_agent/simulator.py)阅读代码。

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

## 接入自己的求解器

任务包包含 `SPECIFICATION.md`、`SERVICE_RULE.md` 和 `instance.json`。可以把它交给建模 Agent，也可以据此实现自己的求解程序。

```sh
isl-or-agent packet demo-output/instance.json --mode R \
  --output-dir modeling-task
```

求解程序的接口为 `python solve.py INPUT OUTPUT`。`run-solver` 在指定时限内运行本地 Python 程序，再独立核验其分配结果。[COPT 示例](examples/copt_single_egress.py)展示可选单出口规则的两级优化，需要用户提供 COPT 运行环境和许可证。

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
