# 分布式共识黑盒优化 Benchmark（DCBO Benchmark）

本项目面向分布式共识黑盒优化（Distributed Consensus Black-Box Optimization，DCBO）的算法开发、实验验证和在线评测，提供统一的测试数据集、局部目标函数评价接口、邻居通信接口、算法运行环境与评价工具。

支持 Python 和 C++ 算法。使用者只需实现单个智能体的优化逻辑并提交算法源码，评测框架负责创建多智能体、分配测试问题、管理通信、统计函数评价次数并计算最终结果。算法可自主设计搜索算子、种群规模、参数更新和协作策略。

**在线评测使用 [Codabench](https://www.codabench.org/)。旧版 `CDO_Trusted_*` 包含公开开发集配置及矩阵，只适用于组织者可信代码自测，不得用于隐藏数据或陌生参赛者。新的安全试点包不携带 Benchmark 数据，参赛算法由管理员授权的 Bridge 在独立 Docker Agent 容器中运行；部署仍需 Codabench Worker 管理员批准，尚未取得公开竞赛安全认证。**


## Current hosted competition configuration (2026-12-11)

The current CDO Validation and Test competition packages use the same 28-task architecture. The private organizer repository builds the actual Codabench import ZIPs; this public repository remains the source of the Agent SDK, benchmark evaluator, baseline adapters and public 2025 dataset.

- **One upload per algorithm:** one Python/C++ ZIP creates 28 child Tasks, one per displayed function F1-F28.
- **Two fixed seeds per function:** each Task runs both seeds sequentially and returns that function's mean Fitness.
- **Task time:** 10,800 seconds (3 hours) Phase limit; 10,740 seconds internal budget; 60 seconds packaging reserve.
- **FE budget:** 3,000,000 per node, with a 3,000 FE soft overrun allowance.
- **Consensus stop:** total-disagreement mode, strictly less than 1e-8, for 3 consecutive complete checks.
- **Live Codabench table:** one shared mean_fitness column expanded into 28 Task-labelled F1-F28 cells. **Overall Average Rank:** organizer-side post-processing from the complete phase API JSON; native avg_rank is not used because it would sum raw Fitness across functions.
- **Validation:** public CDO-2025 F1-F28. **Test:** frozen private 28-instance data; internal IDs, parameters and seeds are not published.
- **Public page / protected data:** both competition pages and aggregate leaderboards are intended to be public; algorithm source, task inputs, prediction archives, detailed scores and hidden Test data remain private.

The Codabench V2 bundle importer does not map the competition-level published field. After importing each competition, the organizer must enable **Edit → Details → Publish**. The default Worker server-side execution cap must also be at least 10,800 seconds; a lower cap cannot be overridden by the ZIP. A CI build is not proof of live three-hour default-queue capacity.

The private release contains the actual import packages and MASOIE / CCSA-DES Starting Kit. This public repository does not contain the sealed Test provider or its hidden instances. The organizer-side ranker is maintained in the private repository at scripts/rank_codabench_leaderboard.py; it consumes the root-submission Phase API JSON and excludes incomplete 28-Task submissions.

## 目录

- [1. 快速开始：在线运行算法](#1-快速开始在线运行算法)
- [2. 算法提交格式与要求](#2-算法提交格式与要求)
- [3. 智能体 SDK 接口](#3-智能体-sdk-接口)
- [4. 测试数据集与数据接口](#4-测试数据集与数据接口)
- [5. 评价指标与实验规则](#5-评价指标与实验规则)
- [6. 本地运行与测试](#6-本地运行与测试)
- [7. Codabench 部署](#7-codabench-部署)
- [8. 结果文件与问题排查](#8-结果文件与问题排查)
- [9. 项目结构与参考资料](#9-项目结构与参考资料)

## 1. 快速开始：在线运行算法

运行流程：

```mermaid
flowchart LR
    A[上传算法 ZIP] --> B[解析源码与编译]
    B --> C[多智能体优化]
    D[Benchmark 数据集] --> C
    C --> E[独立评价与计数复核]
    E --> F[平台评分和实验报告]
```

### 1.1 获取竞赛包和示例算法

进入 [GitHub Actions：CDO hosted trusted optimization bundle](https://github.com/ruiyo/cdo-competition-benchmark/actions/workflows/hosted-trusted-optimization.yml)，打开成功的构建记录，在 Artifacts 中下载 `cdo-hosted-optimization-bundles-v082`（[已通过构建与双基线测试的产物](https://github.com/ruiyo/cdo-competition-benchmark/actions/runs/47292161641/artifacts/15820043421)）。需要拥有仓库访问权限；若产物已过期，可重新运行构建工作流。

解压 Actions 外层下载包，保留内部各 ZIP 文件：

| 文件 | 用途 |
| --- | --- |
| `CDO_Trusted_Smoke_v082.zip` | 旧版可信代码快速测试包（包含公开开发数据；仅限组织者自测） |
| `CDO_Trusted_Full_v082.zip` | 旧版可信代码完整预算包（包含公开开发数据；仅限组织者自测） |
| `MASOIE_Submission.zip` | MASOIE C++ 算法提交包 |
| `CCSA_DES_Submission.zip` | CCSA-DES Python 算法提交包 |
| `Python_Example_Submission.zip` | Python SDK 接口示例 |
| `CPP_Example_Submission.zip` | C++ SDK 接口示例 |

### 1.2 在平台上提交算法

若组织者已经创建竞赛，进入对应的竞赛页面即可；否则按[第7节](#7-codabench-部署)创建。

1. 登录 Codabench，进入组织者创建的私有竞赛。
2. 在 `My Submissions` 中上传算法 ZIP，例如 `MASOIE_Submission.zip`。
3. 平台自动解析提交包、启动各节点、执行优化并评分，无需额外提供预测结果或手动启动计算任务。
4. 状态为 `Finished` 后，查看成绩并下载预测与评分报告。

当前提供两个独立的在线测试配置：

| 参数 | 快速测试 | 完整预算测试 |
| --- | --- | --- |
| 问题 | F1 | F1 |
| 节点数 / 维度 | 20 / 100 | 20 / 100 |
| 随机种子 | 2026 | 2026 |
| FE 阈值（每节点） | 10,000 | 3,000,000 |
| 优化超时（秒） | 600 | 5,400 |
| 申请的平台执行时限（秒） | 900 | 7,200 |
| 测试计划 | [SMOKE](test_plans/hosted_trusted_smoke.json) | [FULL](test_plans/hosted_trusted_full.json) |

建议先通过快速测试，再使用同一个算法提交包运行完整预算测试。完整预算测试指 F1 的一次完整优化，不是全部28个问题。平台实际配额和时限以 Worker 为准。


### 1.3 运行架构与计算资源

当前 Codabench 在线评测采用**单个 Worker 容器内的多进程并发执行架构**，不依赖 MPI、`mpirun` 或跨服务器通信。框架根据测试问题创建相应数量的智能体进程，统一提供局部黑盒评价服务、邻居通信服务及评价计数。

```mermaid
flowchart TB
    A[算法源码 ZIP] --> B
    subgraph W[Codabench 单个计算 Worker]
        B[Ingestion：解析、编译与启动]
        B --> C[Benchmark 评测主进程]
        D[数据集：局部目标与通信拓扑] --> C
        subgraph P[多智能体算法进程]
            P0[Agent 0]
            P1[Agent 1]
            PN[Agent N-1]
        end
        C <-->|二进制管道| P0
        C <-->|二进制管道| P1
        C <-->|二进制管道| PN
        P0 -.-> R[操作系统 CPU 调度]
        P1 -.-> R
        PN -.-> R
        C --> E[最终节点解与评价计数]
    end
    E --> F[Scoring：独立复核与评分]
    F --> G[平台成绩与实验报告]
```

图中的主进程是组织者提供的评测服务，并不是算法的中央优化器。智能体通过 SDK 提交本地候选解进行函数评价、向指定邻居发送消息并接收消息；评测主进程负责执行局部目标函数、按拓扑转发消息及记录计数，不负责选择候选解、更新种群或替算法达成共识。

| 运行组成 | 实现方式 |
| --- | --- |
| 智能体执行 | 每个逻辑节点运行一个独立 Python 或 C++ 算法进程，各自维护搜索状态与随机数流 |
| 进程启动与调度 | Python subprocess 与 asyncio，操作系统调度计算资源 |
| 局部目标评价 | 评测主进程通过 LocalOracle 提供指定节点的局部函数值 |
| 邻居通信 | Message Broker 检查邻居关系并转发消息 |
| 物理传输 | 二进制 stdin/stdout 管道（binary / stdio） |
| 函数评价及通信计数 | 评测主进程统一记录 |
| 最终评价 | 收集各节点的最终解，由独立评分程序复核 |

在线运行后端配置为 `backend=process`、`transport=binary`、`channel=stdio`，参见 [在线优化入口](codabench/trusted_ingestion.py) 和 [通用运行器](tools/rpc_competition.py)。

**智能体数量不等于物理计算节点数量，也不等于 CPU 核心数量。** N 个智能体对应 N 个算法进程，另外还有评测主进程及少量辅助进程。多个算法进程可以共享同一个 CPU 核心，由操作系统进行时间片调度，不要求每个智能体独占一核，也不需要为每个智能体提供一台物理服务器。

| 测试问题 | 智能体数 | 算法进程数 | CPU 核心要求 |
| --- | ---: | ---: | --- |
| F1–F8 | 20 | 20 | 不要求20个独占核心 |
| F9–F16 | 40 | 40 | 不要求40个独占核心 |
| F17–F24 | 81 | 81 | 不要求81个独占核心 |
| F25–F28 | 40 | 40 | 不要求40个独占核心 |

此前真实 Codabench 环境探针检测到6个可见逻辑 CPU，但这不代表平台保证分配6个独占核心，也不代表每次提交具有相同配额。以6个可见逻辑 CPU 为例，20、40、81个算法进程分别对应约3.33、6.67、13.50个进程/核（仅为数量比例，未计入评测主进程）。实际能否在平台时限内完成优化取决于 CPU 配额、内存、进程限制、算法计算量及评价与通信开销。当前在线完整预算配置为 F1 的20个智能体，不应将本地81节点接口测试视为官方 Worker 的81节点完整预算验收。

框架设置 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`、`MKL_NUM_THREADS=1` 和 `NUMEXPR_NUM_THREADS=1`，限制常用数值库的线程数量，减少多进程运行时的线程过度竞争。这不是对算法进程进行 CPU 核心绑定。

### 1.4 是否属于真正的分布式优化

需要区分**优化算法的信息与决策结构**和**底层计算部署方式**。

- **算法层面：分布式共识优化的逻辑仿真。** 对于遵守 SDK 约束的算法，每个智能体独立维护优化状态，只通过本节点的黑盒评价接口获得局部目标函数值，并根据给定的邻居拓扑交换信息，自主生成候选解与最终决策。评测主进程提供评价及消息服务，但不为智能体提供其他节点的目标函数值、全局最优解或集中式搜索决策。因此，可以研究分布式搜索、局部协作和共识形成机制。
- **计算部署层面：单机多进程仿真，而非多物理节点上的分布式执行。** 当前在线算法进程共用一个 Worker 容器，局部函数的实际计算与邻居消息的物理转发均由评测主进程提供。逻辑网络拓扑不等同于真实物理网络拓扑。普通子进程也不构成严格的安全隔离边界，因而上述局部信息约束是可信算法必须遵守的接口规范，而不是对恶意代码的强制隔离保证。

| 可以开展的验证 | 当前不能直接支持的结论 |
| --- | --- |
| 优化质量、最终 Fitness | 真实跨服务器网络延迟与带宽性能 |
| 共识误差、共识达成能力 | 多物理节点上的通信与计算加速比 |
| 实际函数评价次数（FE） | 每个智能体拥有独立计算资源时的运行效率 |
| 基于邻居发送事件与向量数量的逻辑通信成本 | 真实网络吞吐量、网络拥塞与通信能耗 |

不同运行后端的定位如下：

| 后端 | 定位 |
| --- | --- |
| Process | 当前 Codabench 在线评测与本地可信算法测试；无需 MPI |
| Docker | 本地独立节点容器隔离验证；仍使用统一评价与通信服务，不代表跨物理服务器运行 |
| 原始 MPI 实现 | 保留用于原始 Benchmark 的回归验证；不是当前统一 SDK 在线执行后端 |

若研究需要真实多物理节点上的分布式计算性能，可进一步实现与统一 SDK 兼容的 MPI 或其他跨主机运行后端，在集群上部署并单独测量实际网络通信与并行效率。目前尚未实现该统一跨主机后端。

## 2. 算法提交格式与要求

### 2.1 提交包目录

每个算法提交一个 ZIP。推荐将 `submission.json` 和算法源码直接放在 ZIP 根目录，不要再包一层同名文件夹。

Python：

```text
my_algorithm.zip
├── submission.json
├── agent.py
└── optimizer.py          # 可选的本地算法模块
```

C++：

```text
my_algorithm.zip
├── submission.json
├── agent.cpp
├── optimizer.cpp        # 可选
└── optimizer.h          # 可选
```

Python 提交清单示例（`submission.json`）：

```json
{
  "schema": "cdo.submission.v1",
  "api": "cdo.agent.jsonl.v1",
  "algorithm_id": "my_python_optimizer",
  "language": "python",
  "entrypoint": "agent.py"
}
```

C++ 提交清单示例：

```json
{
  "schema": "cdo.submission.v1",
  "api": "cdo.agent.jsonl.v1",
  "algorithm_id": "my_cpp_optimizer",
  "language": "cpp",
  "sources": ["agent.cpp", "optimizer.cpp"]
}
```

| 字段 | 含义及要求 |
| --- | --- |
| `schema` | 固定为 `cdo.submission.v1` |
| `api` | 固定为 `cdo.agent.jsonl.v1`；两种语言使用相同逻辑接口 |
| `algorithm_id` | 1–64字符；首字符为英文字母或数字，其余可用字母、数字、下划线或连字符 |
| `language` | `python` 或 `cpp` |
| `entrypoint` | Python 根目录入口文件，后缀为 `.py` |
| `sources` | C++ 需要编译的相对源码路径列表，1–128个，后缀为 `.cpp`、`.cc` 或 `.cxx` |

不得在清单中添加额外字段。C++ 的头文件随源码提供，但不列入 `sources`；示例中的 `optimizer.cpp` 仅在实际存在时列出。

### 2.2 运行环境和提交条件

| 项目 | 要求 |
| --- | --- |
| Codabench Python | Python 3.7.3 兼容语法、NumPy 1.21.6；竞赛包自带运行依赖 |
| 本地 Docker Python | Python 3.12、NumPy 2.2.6 |
| C++ | C++17、Eigen、nlohmann/json；框架负责固定编译命令 |
| 文件容量 | 提交源码及本地文件总大小不超过32 MiB，最多2048个文件；双层 ZIP 还限制压缩包大小、条目及路径 |
| 文件类型 | 源码、头文件及必要的本地文件；不允许符号链接、特殊文件或不安全路径 |
| 依赖 | 不依赖在线安装、外部网络、任意 Shell 启动命令或自定义 Dockerfile |
| 输入输出 | stdout/stdin 保留给 SDK 协议；算法日志使用 stderr 或 Python 的 `log()` |
| 启动方式 | 每个节点运行同一个入口程序；节点 ID、维度、邻居和随机种子由框架分配 |
| 终止方式 | 完成优化后调用 `finish(x)`，随后正常退出；不得自行生成评分文件 |

不得把组织者的目标函数、完整拓扑、参考解、其他节点数据或测试计划作为算法输入，也不得绕过 SDK 直接访问其他节点、篡改计数或成绩。

### 2.3 打包自己的算法

例如源码保存在 `my_algorithm/`，在目录内打包：

```bash
cd my_algorithm
python3 -m zipfile -c ../my_algorithm.zip submission.json agent.py
cd ..
```

多文件算法请将所有必需的模块、源码和头文件一同打包。也可使用仓库自带工具生成兼容的双层 ZIP：

```bash
python3 codabench/package_submission.py my_algorithm my_algorithm.zip
```

该工具生成的外层 ZIP 仅包含 `submission.zip`，内层包含算法清单及源码。当前私有在线评测兼容两种格式；不要将直接源码 ZIP 再随意包入额外目录。

## 3. 智能体 SDK 接口

### 3.1 初始化与节点信息

Python 使用 `from cdo_agent import Agent`，C++ 使用 `#include "cdo_agent.hpp"`。SDK 由评测环境提供，提交者不需要附带或修改 SDK。

| 属性 | 含义 |
| --- | --- |
| `node_id` | 当前节点编号，从0开始 |
| `node_count` | 网络总节点数 |
| `dimension` | 决策向量维度 |
| `lower_bound` / `upper_bound` | 决策变量上下界 |
| `neighbors` | 当前节点可通信的邻居编号，不包含自身 |
| `weights` | 邻居编号到对应混合权重的映射 |
| `seed` | 分配给当前节点的随机种子 |
| `max_fes` | 当前节点的函数评价预算阈值 |
| `fes` | 当前节点已完成的函数评价次数 |
| `sent_events` / `sent_individuals` | 已计费的发送事件数及发送向量数 |
| `termination` | `budget`、`natural` 或 `consensus_or_budget` |
| `consensus_tolerance` / `consensus_stable_window` | 共识提前停止阈值与连续稳定检查轮数（仅共识模式提供） |

### 3.2 局部评价与通信

| Python 接口 | 功能 |
| --- | --- |
| `a.evaluate(x)` | 评价当前节点的局部目标函数，返回一个适应值，计1 FE |
| `a.evaluate_batch(X)` | 批量评价候选解，返回与输入顺序一致的适应值列表，计 len(X) FE |
| `a.send_vectors(peer, X, tag=0)` | 向指定邻居发送一批决策空间同维向量，返回是否投递成功 |
| `a.send_scalar(peer, value, tag=0)` | 向指定邻居发送一个标量 |
| `a.receive(peer=None, tag=None, block=True)` | 阻塞或非阻塞接收符合条件的消息 |
| `a.poll(peer=None, tag=None)` | 非阻塞接收 |
| `a.status()` | 查询当前计数和预算状态 |
| `a.budget_reached` | 是否达到 FE 阈值或收到共识停止信号；C++ 对应方法 `budget_reached()` |
| `a.check_consensus(x, round_id)` | 在迭代边界报告本节点候选解；只返回是否停止，不返回全局均值或共识误差 |
| `a.finish(x)` | 提交本节点最终解，不增加 FE |

其中 `x` 为长度 D 的向量，`X` 为形状 P×D 的批量向量。目标函数评价及最终解要求有限实数且位于搜索边界内；单批最多2048个向量，同时受2 MiB 协议帧限制。通信向量必须维度正确且数值有限，可以用于交换搜索状态，不要求其位于决策边界内。`tag` 为非负32位有符号整数范围内的消息标记。

Python 接收接口返回 `{"message": ..., "closed": ...}`。存在消息时可读取 `sender`、`tag`、`kind`，以及 `vectors` 或 `value`；无消息时 `message` 为 `None`。`closed` 表示所选发送方均已提交最终解，仍应先处理已经收到的消息。向已结束节点发送不会成功投递，也不计入通信成本。算法需处理邻居退出和收发顺序，避免所有节点同时阻塞等待而导致超时。

C++ 提供相同的评价、发送、接收及终止接口，接收结果为 `cdo::ReceiveResult`，消息使用 `std::optional` 表示是否存在。详细接口见 [Python SDK](sdk/python/cdo_agent.py)、[C++ SDK](sdk/cpp/cdo_agent.hpp) 和 [C++ 技术说明](docs/CPP_SDK.md)。

### 3.3 Python 最小优化算法示例

以下程序独立执行随机搜索，仅用于说明接口，不是能够保证共识的算法。实际算法需要自行加入邻居通信及共识更新。

```python
import random
from cdo_agent import Agent, log

a = Agent()
rng = random.Random(a.seed)
best_x = None
best_f = float("inf")

while not a.budget_reached:
    xs = [
        [rng.uniform(a.lower_bound, a.upper_bound)
         for _ in range(a.dimension)]
        for _ in range(10)
    ]
    fs = a.evaluate_batch(xs)
    for x, f in zip(xs, fs):
        if f < best_f:
            best_x, best_f = x, f

log("node", a.node_id, "FEs", a.fes)
a.finish(best_x)
```

可参考已有的 [Python 示例](examples/rpc_numpy_search)、[C++ 示例](examples/rpc_cpp_search)、[邻居通信示例](examples/rpc_neighbor_search)、[CCSA-DES](baselines/ccsa_des_sdk) 和 [MASOIE](baselines/masoie_sdk) 实现完整算法。框架不要求采用特定的种群结构、通信轮次或搜索算子。

## 4. 测试数据集与数据接口

### 4.1 数据集

当前使用原始公开的 [2025 分布式共识黑盒优化测试集](https://github.com/iamrice/Proposal-for-Competition-on-Black-box-Consensus-based-Distributed-Optimization)，固定上游提交 `35d670dcbdeaeacb41d1a8df3ad111d591eb294e`。实际包含28个问题，全部为100维，变量范围 [-100,100]，包含旋转、平移及节点间局部目标差异。

| 问题编号 | 节点数量 | 类型 |
| --- | ---: | --- |
| F1–F8 | 20 | 同构 |
| F9–F16 | 40 | 同构 |
| F17–F24 | 81 | 同构 |
| F25–F28 | 40 | 异构 |

基础函数包括 Elliptic、Rosenbrock、Schwefel 和 Griewank。异构问题由不同类型的局部基础函数组成。数据准备时保持原始数据矩阵及拓扑不变，仅修正 F11 配置中的函数名拼写错误（`schewefel` → `schwefel`）。原始81节点混合矩阵保持其行随机结构，不强制修改为双随机矩阵。

组织者执行：

```bash
python3 tools/prepare.py
python3 tools/audit.py
python3 tools/competition.py catalog --output work/dataset_catalog.json
```

数据准备程序下载固定的上游源码，校验 Git blob 哈希并生成 `work/patched/Benchmarks/`，包括 `default_config.json`、`manifest.tsv` 和 `data/` 中的拓扑权重、局部差异、旋转和平移矩阵。`audit.py` 检查全部28个问题的数值、拓扑及数据一致性，不修改原始上游数据。

### 4.2 数据集接口（组织者侧）

数据提供器定义在 [tools/standard_dataset.py](tools/standard_dataset.py)，局部黑盒接口定义在 [tools/agent_protocol.py](tools/agent_protocol.py)。

```python
# 从仓库根目录运行，且已完成数据准备
import sys
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from standard_dataset import Legacy2025Dataset

dataset = Legacy2025Dataset(Path("work/patched/Benchmarks"))
print(dataset.identity)
print(dataset.case_info("F1"))
print(dataset.public_catalog())
```

| 数据接口 | 返回内容 |
| --- | --- |
| `dataset.identity` | 数据集 ID 和版本标识，供测试计划一致性检查 |
| `dataset.case_info(case)` | 问题 ID、节点数、维度和变量上下界 |
| `dataset.public_catalog()` | 数据集公开元数据及全部问题目录 |
| `dataset.create_local_oracle(case)` | 当前问题的局部黑盒评价对象 |
| `oracle.neighbor_weights(node)` | 指定节点的邻居及对应权重 |
| `oracle.evaluate(node, points)` | 指定节点对批量候选解的局部目标值 |
| `dataset.score_solutions(case, X)` | 对 N×D 的全体最终节点解计算 Fitness 和共识误差 |

`LocalOracle` 还提供 `n`、`d`、`bounds`。这些是组织者内部接口，算法端只使用第3节的 SDK，不能自行传入节点编号评价其他节点的目标函数。当前 CLI 固定接入 `Legacy2025Dataset`；扩展新数据集时需要实现 `DatasetProvider` / `LocalOracle` 协议，并将新提供器接入组织者运行及评分流程，不能仅替换文件名。

### 4.3 测试计划

测试问题、随机种子、预算和超时由组织者通过测试计划确定，而不是由算法提交清单决定。

```json
{
  "schema": "cdo.test-plan.v1",
  "dataset": {
    "id": "cdo-2025",
    "version": "35d670dcbdeaeacb41d1a8df3ad111d591eb294e+f11-fix"
  },
  "cases": ["F1", "F9", "F17", "F25"],
  "seeds": [2026, 2027, 2028],
  "max_fes_per_node": 10000,
  "termination": "budget",
  "timeout_seconds": 600
}
```

本地通用评测器依次执行问题与随机种子的笛卡尔积，每次运行独立初始化。`budget` 模式要求所有节点达到 FE 阈值；`natural` 模式允许算法按自身条件提前结束；隔离 Agent SDK 另支持 `consensus_or_budget`：算法在每个完整迭代轮次调用 `check_consensus`，可信测评端按全体候选解计算共识误差，连续达到组织者阈值和稳定窗口后向各 Agent 仅返回停止布尔值，否则运行至 FE 阈值。共识检查是可信控制面，不计入邻居通信成本；不调用该接口的旧算法仍兼容并运行至 FE 阈值。共识停止时，最终解必须与停止轮次报告的候选解一致。

当前在线竞赛包固定一个问题和一个种子；如需修改在线问题或预算，组织者应修改对应的 `hosted_trusted_*.json` 并重新构建竞赛包。不得由提交算法覆盖测试计划。

## 5. 评价指标与实验规则

设 N 为节点数，最终节点决策为 x_i，局部目标函数为 f_i，平均决策为 x̄。

| 指标 | 定义 |
| --- | --- |
| Fitness | 在平均决策 x̄ 处计算各局部目标函数的平均值，越低越好 |
| 共识误差 | 各节点最终解到平均决策的平均欧氏距离，越低越好 |
| 平均通信成本 | 各节点成功发送事件数与发送向量数量之和的节点平均值 |
| 实际 FE | 各节点真正执行的局部目标函数评价次数，并记录总数和最大超限量 |
| 运行时间 | 优化运行耗时，在线模式不包含 C++ 编译时间；用于性能诊断 |

每次成功向一个邻居发送 P 个向量，通信成本为 `1 + P`；发送一个标量计1，接收不重复计费。例如发送300个体计301。实际传输字节数只用于工程分析，不替代逻辑通信成本。

FE 采用软预算：算法完成当前完整迭代后检查阈值，不应截断当前迭代中的种群评价；实际超出量如实记录。达到预算后不得故意继续开启额外迭代。当前统一超限上界尚未实施，正式竞赛的公平性边界需要另行规定。

最终评价由组织者根据保存的全体节点解重新计算，并检查形状、边界、有限数值、预算及通信计数的一致性。算法运行失败、超时、未提交全部节点解或预算模式未达到阈值，不产生有效成绩。当前平台显示原始指标，尚未启用正式综合排序权重。

## 6. 本地运行与测试

### 6.1 环境准备

推荐 Ubuntu 24.04 或 WSL2 的 Linux 环境、Python 3.12。以下命令在项目根目录执行：

```bash
git clone https://github.com/ruiyo/cdo-competition-benchmark.git
cd cdo-competition-benchmark

sudo apt-get update
sudo apt-get install -y git python3 python3-numpy python3-pip \
    g++ libeigen3-dev nlohmann-json3-dev zip

python3 tools/prepare.py
python3 tools/audit.py
python3 tools/prepare_baselines.py
```

私有仓库需要具备访问权限。`prepare_baselines.py` 会从已验证的原始源码准备 MASOIE SDK 算法目录 `work/submissions/masoie_sdk`。

### 6.2 测试自定义算法及基线

使用可信本地进程后端（无需 Docker）进行开发测试：

```bash
# CCSA-DES 快速优化
python3 tools/rpc_competition.py \
    --submission baselines/ccsa_des_sdk \
    --plan test_plans/hosted_trusted_smoke.json \
    --output work/test_ccsa \
    --backend process --transport binary

# MASOIE 快速优化
python3 tools/rpc_competition.py \
    --submission work/submissions/masoie_sdk \
    --plan test_plans/hosted_trusted_smoke.json \
    --output work/test_masoie \
    --backend process --transport binary
```

将 `--submission` 替换为自定义算法目录即可测试其他算法。需要完整预算时，使用 `test_plans/hosted_trusted_full.json` 和新的输出目录。

可选 Docker 节点隔离测试（需安装 Docker）：

```bash
docker build -f docker/agent-python.Dockerfile -t cdo-agent-python:0.6.2 .
docker build -f docker/agent-cpp.Dockerfile -t cdo-agent-cpp:0.6.2 .

python3 tools/rpc_competition.py \
    --submission baselines/ccsa_des_sdk \
    --plan test_plans/hosted_trusted_smoke.json \
    --output work/test_isolated \
    --backend docker --transport binary --channel unix
```

镜像名称须与当前运行脚本配置一致。`process` 后端仅用于可信算法；Docker 后端为节点级隔离原型，也不能视为已经完成公开竞赛的安全认证。JSONL 与二进制传输由组织者选择，不改变 SDK 方法和逻辑通信成本。

### 6.3 测试配置与验收

| 配置文件 | 用途 |
| --- | --- |
| [rpc_interface_acceptance.json](test_plans/rpc_interface_acceptance.json) | 多问题、双种子的短接口验证 |
| [hosted_trusted_smoke.json](test_plans/hosted_trusted_smoke.json) | F1 每节点1万 FE 快速优化 |
| [hosted_trusted_full.json](test_plans/hosted_trusted_full.json) | F1 每节点300万 FE 完整优化 |
| [ranking_calibration.json](test_plans/ranking_calibration.json) | 4个代表性问题、3个种子的初步标定 |
| [ranking_formal.json](test_plans/ranking_formal.json) | 全部28个问题、3个种子的正式预算计划，计算开销较大 |

每次运行使用新的空输出目录。`summary.json` 中 `status=pass` 且 `passed_runs=total_runs` 才表示该计划全部运行成功，不代表算法已经达到共识或具备良好的优化性能。

独立复核保存的最终解与计数：

```bash
python3 tools/competition.py evaluate \
    --plan test_plans/hosted_trusted_smoke.json \
    --case F1 --seed 2026 \
    --record work/test_ccsa/F1_2026.native.json \
    --solutions work/test_ccsa/F1_2026.csv \
    --output work/rescore.json
```

也可通过 [GitHub Actions](https://github.com/ruiyo/cdo-competition-benchmark/actions) 运行已配置的标准接口、隔离、多语言、基线标定和在线镜像兼容性测试，下载对应 Artifacts 检查实际验收结果。

## 7. Codabench 部署

### 7.1 使用已构建的竞赛包

当前最简单的部署方式使用 Codabench 默认计算队列和公开运行镜像 `codalab/codalab-legacy:py37`，无需另外搭建计算集群、发布镜像或部署专用评测服务。

1. 按第1节下载竞赛创建包。
2. 登录 Codabench，在 `Benchmarks → Management → Upload` 上传 `CDO_Trusted_Smoke_v082.zip`，保持 ZIP 原样。
3. 打开创建的 `CDO Private Algorithm Optimization - SMOKE`，核实以下设置：

| 配置项 | 值 |
| --- | --- |
| Publish | 不勾选，保持未公开 |
| Registration Auto Approve | False |
| Auto Run Submissions | True |
| Compute Queue | 平台默认（或经批准的队列） |
| Docker Image | `codalab/codalab-legacy:py37` |
| Accepts Only Result Submissions | False（接收算法代码） |
| Ingestion Program | 竞赛包内置的优化执行程序 |
| Scoring Program | 竞赛包内置的独立评分程序 |
| Leaderboard | 私有诊断指标 |

4. 在 `My Submissions` 上传 MASOIE 或 CCSA-DES 算法提交包，检查运行日志与最终报告。
5. 快速优化通过后，导入 `CDO_Trusted_Full_v082.zip` 创建独立的完整预算测试竞赛，上传同一个算法 ZIP。

**竞赛创建包和算法提交包是两类不同文件，不可混用。** 不必在正常导入后手动替换 Task。真实平台已通过环境探针，双基线优化已通过相同旧版镜像的 GitHub CI；真实 Codabench 上的算法优化及完整预算仍须以实际提交结果为准。

### 7.2 自行构建竞赛部署包

推荐在 GitHub Actions 中运行 [hosted-trusted-optimization.yml](.github/workflows/hosted-trusted-optimization.yml)，自动准备数据、离线依赖和基线源码，生成竞赛与示例算法 ZIP，并验证旧版镜像内的真实优化。

如需在本地重新构建，先完成第6.1节，再执行：

```bash
mkdir -p work/wheels
python3 -m pip download --only-binary=:all: \
    --platform manylinux2014_x86_64 --python-version 37 \
    --implementation cp --abi cp37m --no-deps \
    --dest work/wheels numpy==1.21.6

python3 codabench/build_trusted_bundle.py \
    --output work/hosted-bundles \
    --numpy-wheel work/wheels/numpy-1.21.6-cp37-cp37m-*.whl
```

`work/hosted-bundles/` 包含两个完整竞赛包、四个算法提交包和构建信息。若需使用管理员批准的镜像或队列，可设置 `--image`、`--queue`（队列 vhost）。

竞赛包包含 `competition.yaml`、`ingestion.zip`、`scoring.zip`、页面及 Starting Kit。Ingestion 从 `/app/ingested_program` 获取提交，在 `/app/output` 写入优化结果；Scoring 读取 `/app/input/res/evaluation` 并复核生成 `scores.json`。原始公开数据及离线依赖由组织者打包。

### 7.3 运行模式的适用范围

当前直接部署方式将各智能体作为同一平台容器内的普通子进程运行。它适合组织者自己的算法验证，逻辑 SDK 接口不能阻止恶意代码访问共享文件或进程。不要提供隐藏测试数据、凭证或接收未经审核的代码。

运行架构、智能体与 CPU 的映射关系及分布式优化的适用范围，详见[第1.3节](#13-运行架构与计算资源)和[第1.4节](#14-是否属于真正的分布式优化)。

如需进一步部署独立节点容器、签名结果和受信评测端点，请参考 [隔离模式部署指南](docs/CODABENCH_PILOT.md) 与 [Worker 部署手册](docs/CODABENCH_DEPLOYMENT.md)。该模式需要平台管理员批准对应的 Worker 和运行权限，不是当前默认队列的必要前置条件。

## 8. 结果文件与问题排查

### 8.1 在线结果

```text
prediction_result.zip
└── evaluation/
    ├── plan.json           # 实际测试计划
    ├── submission.json     # 算法清单
    ├── solutions.csv       # 各节点最终解
    ├── native.json         # 原始运行记录
    ├── evaluation.json     # 独立复核结果、FE和通信计数
    ├── profile.json        # 优化耗时及通信/评价性能诊断
    ├── summary.json        # 执行状态和算法信息
    ├── compile.log         # C++ 编译日志（如适用）
    └── node_logs/          # 各节点 stderr 日志

scoring_result.zip
├── scores.json             # Codabench 评分字段
└── optimization_report.json
```

在线日志标记：

| 日志 | 含义 |
| --- | --- |
| `CDO_COMPILING_CPP` | 正在编译 C++ 提交（如适用） |
| `CDO_OPTIMIZATION_START` | 优化开始，包含问题、节点数、预算等 |
| `CDO_PROGRESS` | 每30秒输出已执行的 FE 和结束节点数 |
| `CDO_OPTIMIZATION_PASS` | 优化完成并通过首次结果验证 |
| `CDO_HOSTED_SCORING_PASS` | 评分程序重新验证通过 |

本地输出为 `summary.json`、`runs.json`、`runs.csv`，以及以 `F1_2026` 等问题和种子命名的最终解、评价、原始记录、性能统计和节点日志。

### 8.2 常见问题

| 现象 | 排查方式 |
| --- | --- |
| ZIP 上传后提示清单不存在 | 确认 submission.json 位于源码 ZIP 根目录，未多套一层目录 |
| Python 导入或语法错误 | 检查在线环境是否兼容 Python 3.7 和已提供的依赖 |
| C++ 编译失败 | 检查 sources 中的文件、C++17 语法和 compile.log |
| 协议错误或消息解析失败 | 检查是否向 stdout 打印日志、向非邻居发送消息或传入错误维度 |
| 长时间不完成 | 查看 FE 进度、节点日志，检查阻塞接收及邻居结束处理 |
| 预算模式未达到 FE 阈值 | 检查算法是否提前退出或未调用 finish |
| 平台超时 | 先运行快速测试，检查平台实际时限与算法通信/评价开销 |
| Fitness 很低但共识误差较大 | 检查算法的邻居交互及共识策略；运行成功不等于达成共识 |

## 9. 项目结构与参考资料

```text
.
├── baselines/             # MASOIE、CCSA-DES及其来源说明
├── examples/              # Python/C++ SDK与邻居通信示例
├── sdk/
│   ├── python/            # Python智能体 SDK
│   └── cpp/               # C++智能体 SDK
├── tools/
│   ├── prepare.py         # 数据集下载、校验与准备
│   ├── audit.py           # 原始数据与独立数值校验
│   ├── standard_dataset.py     # 数据集接口
│   ├── agent_protocol.py        # 局部黑盒与通信服务
│   ├── rpc_competition.py       # 算法执行与测试
│   ├── standard_evaluation.py  # 计数及结果验证
│   └── competition.py          # 数据目录与独立评分 CLI
├── test_plans/            # 问题、种子、预算、终止及超时配置
├── codabench/             # 部署包、提交打包、运行及评分
├── docker/                # 本地隔离运行镜像
├── tests/                 # 接口、数值、传输与异常测试
├── docs/                  # 技术文档
└── .github/workflows/     # 自动构建和验收
```

基线算法均通过统一 SDK 提交，不设置专属评价规则。MASOIE 为保留原搜索逻辑的通信适配实现，CCSA-DES 为研究复现实现的 SDK 移植，不声明与作者原始程序逐位等价，详见 [基线来源与实现差异](baselines/README.md)。

其他技术文档：

- [中文参赛者技术手册](docs/PARTICIPANT_GUIDE_ZH.md)
- [C++ SDK 接口说明](docs/CPP_SDK.md)
- [标准数据集、测试及评价规范](docs/INTERFACE_SPEC.md)
- [分布式算法合规与数据隔离规范](docs/DISTRIBUTED_COMPLIANCE.md)
- [私有在线优化操作说明](docs/HOSTED_TRUSTED_OPTIMIZATION.md)
- [评分与基线标定技术说明](docs/RANKING_CALIBRATION.md)
- [Codabench 官方文档](https://docs.codabench.org/)
