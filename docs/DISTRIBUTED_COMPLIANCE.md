# 分布式算法合规与数据隔离规范

本文定义当前 CDO Benchmark 的分布式约束、可验证范围和正式竞赛所需的隔离方式。它区分“遵循接口的分布式算法”与“恶意代码无法绕过接口”两个不同命题。

## 1. 算法提交单位

参赛者提交一个单智能体（Agent）程序。评测器按测试问题创建 N 个相互独立的实例，所有实例运行同一份算法代码，但拥有不同的 node_id、随机种子、本地目标函数和邻居列表。参赛者不提交一个可直接读取全体节点状态的中央调度程序。

## 2. 必须遵守的信息约束

每个 Agent 只允许读取自身节点 ID、节点总数、维度、变量边界、随机种子、预算和本地邻居及其混合权重；调用本节点局部目标函数；通过评测器消息代理与当前拓扑邻居通信；在本地维护种群和搜索状态并提交本节点最终解。

禁止评价其他节点的局部目标函数、读取其他节点种群或历史状态、读取完整通信权重矩阵和隐藏目标参数、通过文件/共享内存/网络/额外进程通信交换节点状态，或由中央程序收集全部节点信息并代替节点完成优化决策。

节点数、维度和搜索边界是当前公开任务元数据，不等于全局优化信息。通过合法多跳邻居通信逐步传播信息并形成共识是允许的。若信息合法汇聚至一个节点并由其集中决策，是否违规须依据竞赛规则和行为审计判断；单凭拓扑检查不能证明不存在中心化决策。

## 3. 接口层约束

tools/agent_protocol.py 由评测器绑定进程身份，算法请求中不接受参与者指定 sender/node_id、FE 计数、目标函数编号或评分字段。算法源码还会经过静态合规扫描，检查网络/IPC、额外进程、动态加载、环境变量读取、受保护路径引用，以及显式按 node_id 区分特殊节点的分支（leader_role_specialization）；扫描结果随签名回执传递。evaluate 不含节点参数，始终调用当前连接进程对应的局部 oracle。发送和接收操作均通过 peer() 检查邻居关系。FE、发送事件和发送向量数量由服务端统计。每次成功投递都会将不含消息内容的元数据（发送者、接收者、tag、消息类型、向量数量、逻辑负载长度及单调时钟序号）纳入整体及逐发送节点 SHA-256 链式摘要，并累计每个节点的发送/接收事件数、唯一出站邻居数和唯一入站发送者数。

评测回执会签名携带上述审计摘要。Codabench scoring 在验证签名后额外输出 communication_audit.json，供组织者复核。报告包含发送/接收事件份额、HHI 集中度和邻居覆盖率；若单一节点连接覆盖至少一半其他节点且承担至少一半的发送或接收事件，则标记 receiver_hub / sender_hub，要求人工复核。该规则只是保守启发式：星形拓扑、合法中继也可能触发；多跳信息汇聚也可能不触发。它不自动淘汰算法，也不能证明算法不存在集中式决策。审计仅覆盖通过受控 Broker 的消息，不能发现 Broker 之外的行为，隔离仍是必要条件。

静态扫描仅是源码审查提示，可能存在误报，也无法发现动态构造或混淆后的访问；显式 leader 分支也可能属于合法的领导者/协调者算法，命中项必须结合源码、通信拓扑和实际行为人工复核，不自动淘汰。没有命中也不等于证明算法分布式。运行时隔离和接口约束仍是安全边界。

这些检查可以拒绝通过标准 SDK 发起的越权请求，但不能约束同一主机上运行的恶意进程。因此，Process 后端仅供可信本地开发，不是正式竞赛安全边界。

## 4. 正式隔离执行

安全试点采用 codabench/ingestion.py → 管理员授权的 codabench/bridge.py → tools/rpc_competition.py --backend docker --channel unix 路径：

- Codabench ingestion 只转发提交 ZIP，不执行参赛代码。
- Bridge 在管理员控制的 Worker 上解包、验证清单并启动独立节点容器。
- 每个节点容器使用独立 PID/IPC/network namespace、只读根文件系统、非 root 用户、capability drop、no-new-privileges、CPU/内存/PID/文件描述符限制和独立临时目录。
- 节点容器不挂载 Benchmark、完整配置、其他节点目录、Docker socket、Bridge socket 目录或签名密钥。
- 只挂载该节点的只读源码目录和该节点唯一的消息端点。SDK 通过消息代理与评测器交互，容器之间不能直接建立网络连接。
- C++ 编译在单独的受限构建容器中进行；编译产物只读挂载到对应 Agent 容器。
- Bridge 对完整测试计划执行评测，签署经过筛选的结果回执；Codabench scoring 只验证回执和策略，不执行参赛代码。

Docker 隔离依赖 Worker 管理员的 Docker daemon 和主机配置。不能把 Docker socket 挂载到参赛容器，也不能在普通 Codabench scoring/ingestion 容器中假设可使用嵌套 Docker。必须先获得管理员对专用 Bridge/Worker、队列、资源限制和 Unix socket 挂载的明确批准。若 Bridge 不可用，安全竞赛应失败关闭，不得自动回退到 Process 模式。

## 5. 数据集公开策略

当前原始 2025 Benchmark 的 GitHub 仓库本身是公开的；本仓库的公开开发数据也不能被视为秘密。当前 CDO_Trusted_* 竞赛包把原始数据随 ingestion/scoring 程序打包，并让普通 Process 子进程在共享容器中运行，因此只能用于组织者可信算法验证，不得用于隐藏数据或陌生参赛者。旧的 hosted-trusted-optimization 工作流曾将这类完整竞赛包上传为 Actions artifact，现已停用，避免继续发布包含配置和矩阵的数据包；此前已生成的 artifact 需等待过期或由仓库管理员在 GitHub Actions 页面手动删除。

正式竞赛采用公开开发集、隐藏实例集和隐藏函数族三层数据体系：公开开发集保留原始 F1–F28 数据、SDK、示例及本地验证工具；隐藏实例集使用独立生成的参数、拓扑、旋转和平移矩阵及随机种子；隐藏函数族使用公开集没有出现过的函数结构和组合方式。私有正式集由组织者在受信环境中生成或导入。Provider 与测试要求见 [隐藏函数集规范](HIDDEN_FUNCTION_SUITE.md)。受信主机可使用 `tools/validate_private_dataset.py` 对私有 Provider、12 个案例、局部 Oracle、图结构和独立评分器执行部署前检查。私有数据只部署在 Bridge 所在的受信评测主机；不得进入公开仓库、公开 Actions artifacts、Starting Kit、参与者镜像、participant filesystem 或可下载日志。

公开规则可以说明问题类型、维度、节点规模和生成分布，但不公开隐藏实例的具体参数。评分器只向 Codabench 返回最小必要的指标和签名回执。

## 6. 合规验证与报告

每次提交至少执行：清单、源码包路径、文件类型和大小检查；标准协议负向测试；Docker 隔离探针；正常邻居通信与局部评价正向测试；完整 FE 和最终解独立评分。组织者还应检查 communication_audit.json 中的消息集中度、节点收发份额及 hub 提示；命中提示时结合算法源码、拓扑和消息流程进行人工复核。 CI 另有一个显式 Leader 分支探针：该算法应能完成接口评测，但必须在 source_review 中命中 leader_role_specialization，并在 compliance_review.json 中触发 centralized_behavior_review_required；这验证了系统会标记复核而不是自动拒绝。

Codabench 的 compliance_review.json 分开记录 interface_compliant（标准接口执行成功）、communication_audit_verified（签名回执及通信计数验证通过）、source_review（源码静态扫描结果）、centralized_behavior_review_required（领导者分支或通信枢纽需要人工复核）、sandbox_mode（当前为 docker_isolated_prototype）和 sandbox_security_certified（当前为 false）。manual_review_required 表示源码或通信行为存在需要复核的信号。该报告不把 Docker 原型测试等同于正式安全认证。不得把算法运行成功或通信只经过邻居直接表述为已证明不存在集中式决策。

自动检测无法在一般情形下证明算法在数学意义上不是集中式算法。竞赛应通过信息访问强制隔离、明确规则、行为测试和人工复核共同判定。
