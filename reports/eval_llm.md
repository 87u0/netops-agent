# NetOps Copilot 评测报告

- 规划器：`llm`
- 场景数：5
- 根因命中率：100.0%
- Runbook 引用正确率：100.0%
- 平均工具召回率：100.0%
- 平均工具调用次数：11.8
- 平均耗时：7168.93 ms
- 错误数：0

> 说明：`llm` 通过 OpenAI 兼容接口调用真实模型，指标反映端到端诊断效果；
> 不同模型/提示词/温度会显著影响结果，建议多次运行取平均。

| 场景 | 根因命中 | 关键点 | Runbook 引用 | 工具召回 | 工具调用 | 耗时(ms) | 错误 |
|---|---|---|---|---|---|---|---|
| s1_ospf_mtu | 通过 | 3/3 | 通过 | 100.0% | 10 | 5970.17 | - |
| s2_interface_flap | 通过 | 4/4 | 通过 | 100.0% | 12 | 7550.57 | - |
| s3_broadcast_storm | 通过 | 4/4 | 通过 | 100.0% | 16 | 10139.49 | - |
| s4_acl_block | 通过 | 3/3 | 通过 | 100.0% | 6 | 3973.44 | - |
| s5_dns_unreachable | 通过 | 3/3 | 通过 | 100.0% | 15 | 8210.97 | - |

## 各场景诊断

- **s1_ospf_mtu**：R-EDGE-01 的 Gi0/0 接口配置了 mtu 1400，而对端 SW-CORE-01 的 Gi0/1 为 mtu 1500，链路两端 MTU 不一致。OSPF 在 ExStart 阶段交换 DD 报文时，大尺寸 DD 报文被 MTU 较小的一端丢弃，导致邻居无法进入 Exchange/Full，分支路由因此学不到。
- **s2_interface_flap**：SW-ACC-01 上联口 Gi0/0 与 SW-AGG-01 侧链路存在双工不匹配：SW-ACC-01 Gi0/0 硬编码 duplex full / speed 1G，而对端 SW-AGG-01 Gi0/1 配置为 duplex half（speed 1G），半双工侧产生冲突与 CRC 错误，导致 Gi0/0 频繁 up/down（5 分钟内 7 次 flap、CRC 1287），办公区用户间歇性掉线。
- **s3_broadcast_storm**：SW-ACC-02 的 Gi0/1 接口配置了 stp disable（其余接口及对端 SW-ACC-01、SW-AGG-01 均为 stp enable），导致该链路无法参与生成树计算，与 SW-ACC-01 Gi0/1 之间形成二层环路，广播帧在环内无限泛洪（SW-ACC-02 Gi0/1 达 45000 pps，SW-ACC-01 Gi0/1 达 38000 pps），泛洪流量由 CPU 中断/协议处理承担，使 SW-ACC-02 CPU 持续 93%，整层接入网络变慢。
- **s4_acl_block**：FW-01 上的 ACL 3010 rule 5 配置为 deny tcp 10.10.20.0/24 -> SRV-APP-01 eq 443，导致办公区网段（10.10.20.0/24）访问业务服务器 SRV-APP-01 的 HTTPS 443 端口被防火墙拦截；ICMP 未被该规则限制，因此 ping 通但 HTTPS 打不开。
- **s5_dns_unreachable**：DNS-01（10.0.0.53）的物理链路中断：DNS-01 的 eth0 与 SW-CORE-01 的 Gi0/4 两端接口均为 down（admin_down=false，无 flap、无 CRC 错误，MTU/双工/速率配置一致），导致办公区到 DNS 服务器的三层路径不可达，53/UDP 查询超时、域名解析失败；而业务服务器 SRV-APP-01 路径正常，因此表现为“能 ping 通服务器 IP 但域名打不开”。
