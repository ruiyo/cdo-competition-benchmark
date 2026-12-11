# 当前正式竞赛配置（2026-12-11）

以下参数覆盖本手册中早期 V0.8 预览阶段的候选阈值和试点预算。

- 每个算法只上传一次 ZIP，自动运行28个函数 Task（F1-F28）。
- 每个函数运行两个固定种子；该函数分数为两个种子的平均 Fitness。
- 每个 Task 的 Phase 上限为10,800秒（3小时），内部预算10,740秒，预留60秒打包。
- 每节点 FE 上限3,000,000，软超限3,000。
- 共识模式为总偏差求和；严格停止阈值为1e-8，连续3次完整检查达标。
- Codabench 实时排行榜显示 F1-F28 各自的 Mean Fitness。组织方在全部28个 Task 完成后，按每个函数内的 fractional rank 计算并另行发布 Overall Average Rank；不跨函数直接比较原始 Fitness。
- Validation 使用公开 CDO-2025 F1-F28；Test 使用独立冻结的隐藏28实例。
- 两个竞赛页面和总体排行榜为公开设置；Test 内部 ID、参数、种子、输入、预测和详细评分仍然保密。

Codabench V2 导入器不会自动应用 competition.yaml 的 published 字段。组织者导入后还需在 Edit → Details 手动启用 Publish。默认 Worker 服务端时限也必须至少为10,800秒。
---

# CDO 参赛者技术手册（中文快速入门）

版本：V0.8 预览开发版；协议 cdo.agent.jsonl.v1。完整技术规范及线协议见
[Participant Technical Guide](PARTICIPANT_GUIDE.md)。

## 参赛任务

各节点仅能访问自身黑盒目标函数，且只能与邻居通信。参赛者自主设计搜索、
学习、参数调整和共识策略，不固定种群规模、搜索算子或迭代方式。
原有公开数据用于开发测试，不是隐藏测试集。

## 提交结构

    submission/
      submission.json
      agent.py
      其他 Python 模块及允许的本地文件

submission.json 包含 schema=cdo.submission.v1、api=cdo.agent.jsonl.v1、
algorithm_id、language=python、entrypoint=agent.py。
当前隔离运行环境支持 Python 3.12 + NumPy 2.2.6 以及 C++17 + Eigen + nlohmann/json。
C++ 使用 language=cpp、sources=["agent.cpp"] 代替 entrypoint，并提供 main()。
C++ SDK 见 [C++ 技术指南](CPP_SDK.md)；原生 C++/MPI 仍为独立的可信开发接口。
请不要在提交包中包含自定义评测器、Dockerfile、启动脚本或外部依赖安装命令。

## 最简算法

    import random
    from cdo_agent import Agent, log

    a = Agent()
    rng = random.Random(a.seed)
    best = None
    best_f = float("inf")
    while not a.budget_reached:
        xs = [[rng.uniform(a.lower_bound, a.upper_bound)
               for _ in range(a.dimension)] for _ in range(7)]
        for x, f in zip(xs, a.evaluate_batch(xs)):
            if f < best_f:
                best, best_f = x, f
    log(a.fes)
    a.finish(best)

节点 ID、邻居 ID 和对应权重由服务端提供；evaluate/evaluate_batch
只评价本节点目标。send_vectors(peer, vectors, tag) 发送 D 维向量批，
send_scalar(peer, value, tag) 发送单个标量；receive 和 poll 分别为阻塞和
非阻塞接收。闭合状态和退休节点处理规则见英文技术手册。
标准输出只能用于协议，日志使用 log 或 stderr。

## C++ SDK 快速入门

    #include "cdo_agent.hpp"
    int main(){
        cdo::Agent a;
        cdo::Vector x(a.dimension, 0.0);
        while(!a.budget_reached()) a.evaluate(x);
        a.finish(x);
    }

以上仅为接口示例。C++ 与 Python 共用局部目标评价、邻居通信、FE 计数和独立评估服务。
Docker 模式由组织者使用固定编译命令在独立受限容器中编译，不允许自定义编译命令。

## 评价规则

目标值为各节点最终解均值处的局部目标平均值；共识误差为各最终解到均值的
平均欧氏距离；通信成本为各节点发送次数与所发送向量数之和的平均值。
单次向一个邻居发送300个体计301。接收不重复计费。服务端记录全部计数。
FE 预算保持软限制：完整迭代后判断终止，不截断最后一轮。
正式竞赛的共识阈值、跨实例归一化、排序和超限公平规则尚未确定。

## 本地验证

从项目根目录执行：

    python3 tools/prepare.py
    python3 tools/audit.py
    python3 tools/competition.py catalog
    python3 tools/rpc_competition.py --submission examples/rpc_neighbor_search --plan test_plans/rpc_interface_acceptance.json --output work/debug --backend process

process 后端只适合可信开发。隔离测试：

    docker build -f docker/agent-python.Dockerfile -t cdo-agent-python:0.6.2 .
    python3 tools/rpc_competition.py --submission examples/rpc_neighbor_search --plan test_plans/rpc_docker_acceptance.json --output work/isolated

C++ 隔离测试：

    docker build -f docker/agent-cpp.Dockerfile -t cdo-agent-cpp:0.6.2 .
    python3 tools/rpc_competition.py --submission examples/rpc_cpp_search --plan test_plans/rpc_docker_acceptance.json --output work/cpp-isolated

使用新的空结果目录。输出 summary.json、runs.csv、每次运行的评价 JSON、
最终节点解和日志。该开发版测试不代表正式性能排名。

V0.5 已加入跨语言一致性验证工作流，运行状态以实际验收报告为准。MASOIE SDK 版为通信适配版本，CCSA-DES 已恢复此前研究项目 v3 复现源码并完成标准 SDK 移植，原文件及移植差异见 [基线说明](../baselines/README.md)，不等同于已核实的作者原版。V0.6 预览新增批量评价加速和资源测量，该阶段未改变协议、提交格式；V0.6.1 则新增可选二进制传输及对应运行镜像。正式预算性能、80+节点容器资源和公开竞赛安全审计仍以实际验证结果为准。

## 性能诊断

每次运行新增 *.profile.json，记录实际 FE、耗时、评价吞吐量、JSON 请求/响应字节、目标函数计算时间、序列化时间和资源观测值，仅用于工程诊断，不参与排名。详见 [资源验证说明](RESOURCE_STUDY.md)。

## V0.6.1 二进制传输与本地测试

Python/C++ SDK 的方法与提交清单不变，组织者通过 --transport binary 选择 CDO1 二进制模式，兼容测试仍默认 JSONL。参赛者不需要修改算法或手动封装二进制帧。Python 二进制模式需要 NumPy（运行镜像已包含）。

    docker build -f docker/agent-python.Dockerfile -t cdo-agent-python:0.6.2 .
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_long.json --output work/binary-demo --transport binary

控制信息使用 JSON，批量候选解、向量消息、评价结果和最终解使用 little-endian float64 数组。邮箱限额统一按 float64 载荷字节加128字节消息开销计算，2 MiB 传输帧限制仍生效；不同协议可容纳的最大实际批量可能不同，因此正式比赛应统一传输模式。实际传输字节只用于诊断，不改变通信成本“发送次数+发送个体数量”。不得更改组织者选定的协议或向 stdout 输出日志。

10万、100万及300万 FE 是逐级性能验证计划，而非已完成的正式实验；后续预算受前一阶段实测吞吐量约束。详见 [传输规范及预算测试](BINARY_TRANSPORT.md)。

## V0.6.2 直连通道

组织者可在 Docker 模式下选择 `--transport binary --channel unix`。参赛者 SDK、提交格式、FE 预算、邻居通信与评分规则保持不变；参赛代码无需直接操作 socket。每个节点仅挂载自己的专用端点，仍禁止外部网络、跨节点直接连接和访问组织者私有数据。兼容默认通道为 stdio。直连模式以实际验收为准。

    docker build -f docker/agent-python.Dockerfile -t cdo-agent-python:0.6.2 .
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_long.json --output work/unix-demo --transport binary --channel unix

V0.6.1 已完成 F1 的10万 FE 阈值实验（实际100,104次/节点），V0.6.2 已通过100万和300万 FE 递进验证（F1、CCSA-DES、20节点；300万阈值实际3,000,024次/节点，耗时2048.14秒）。见 [直连通道技术说明](DIRECT_CHANNEL.md)。

## V0.7 Codabench 私有测试提交

算法接口及 submission.json 保持不变。外层 ZIP 只含一个 submission.zip，内层 ZIP 根目录包含 submission.json 和源码。内层压缩及解压大小均不得超过32 MiB，最多2048个条目；不允许路径穿越、符号链接、重复文件、自定义平台启动命令。

    python3 codabench/package_submission.py examples/rpc_numpy_search my_algorithm.zip

起始包内也提供打包工具与 Python/C++ 示例。待组织者批准 Worker 后，进入私有竞赛的 My Submissions 上传外层 ZIP，注册和执行均需人工批准。预览测试仅为 F1、20节点、38 FE/节点，诊断指标不构成正式排名。平台侧只转发源码包并校验签名，实际代码在原有隔离节点容器执行。当前尚未在真实 Codabench 官方 Worker 上完成验收，未公开发布竞赛。详细见 [部署及提交指南](CODABENCH_PILOT.md)。

## V0.7.1 多问题、多随机种子私有测试

参赛者仍只提交同一个 ZIP，无须修改 SDK 和算法清单。组织者将独立执行 F1、F9、F17、F25 四个问题，每个问题使用2026、2027两个随机种子，38 FE/节点软阈值，共8组运行。8组均成功才产生有效评分；任意一组失败、缺失、重复或计数不合法，整份提交无有效成绩。各问题分别统计两次运行的平均 Fitness、共识误差、节点平均通信成本及 FE 总和，暂不将不同问题的 Fitness 直接汇总，不设置正式排名权重。V0.7 已通过 GitHub Runner 上的平台目录模拟测试，真实 Codabench Worker 权限及部署尚待核实。参见 [部署及提交指南](CODABENCH_PILOT.md)。

## V0.8 候选评分与双基线标定

参赛者仍使用原有 Python/C++ SDK 和 ZIP 提交格式，无需修改算法。
组织者新增独立评分分析工具，保留原始适应值、平均欧氏共识误差、
实际 FE 和通信成本，使用同问题同随机种子的双基线成绩构造固定
归一化参考。候选规则优先比较未达成共识的运行次数，再比较归一化
适应值与通信成本的加权损失，最后比较归一化共识超限程度。
测试三种共识容差（1e-3、1e-5、1e-7）和两种适应值权重（0.8、0.95），
共六套候选配置，均不是正式规则。首轮1万 FE 标定仅为探索性实验；
正式计划为28个原问题、3个种子、300万 FE/节点。
正式成绩库、软预算公平边界、容差与权重须进一步确认。
平台现有诊断分数不变，尚未公开排行榜。
详见 [评分与标定技术说明](RANKING_CALIBRATION.md)。

## V0.8.2 私有平台算法自动优化测试

先实现上传算法 ZIP 后在 Codabench 自动完成一次真实优化。新增 SMOKE（F1，1万FE/节点）和 FULL（F1，300万FE/节点）两个独立私有竞赛包。Python/C++ 算法 ZIP 可以直接包含根目录 submission.json 和源码，也兼容原双层 ZIP。原有 SDK、局部评价、邻居通信与计费、软预算、评分不变。平台自动执行并输出 Fitness、共识误差、实际 FE、通信成本和耗时。仅允许组织者审核过的可信代码，普通子进程不是安全隔离边界，不可公开竞赛或接收陌生参赛者。详见 [V0.8.2 操作说明](HOSTED_TRUSTED_OPTIMIZATION.md)。正式预算完成须以真实平台报告为准。


## 多任务成绩与综合排名

实时排行榜中每个 Task 只显示自己的 Mean Fitness。28个函数成绩全部完成后，组织方会汇总同一根提交下的28个 Task 成绩，逐函数计算 fractional rank，再取平均得到 Overall Average Rank。缺少任意函数成绩的提交不会进入正式综合排名。
