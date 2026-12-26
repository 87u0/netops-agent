# NetOps Copilot 评测报告

- 规划器：`mock`
- 场景数：5
- 根因命中率：100.0%
- Runbook 引用正确率：100.0%
- 平均工具召回率：100.0%
- 平均工具调用次数：6.4
- 平均耗时：0.19 ms
- 错误数：0

> 说明：`mock` 使用规则规划器回放预设诊断路径，仅用于离线回归测试，
> 验证工具链、状态机与评测脚本是否正常，**不代表大模型能力**。
> 真实模型效果请配置 `.env` 后运行 `python -m netops_agent.evaluate --provider llm`。

| 场景 | 根因命中 | 关键点 | Runbook 引用 | 工具召回 | 工具调用 | 耗时(ms) | 错误 |
|---|---|---|---|---|---|---|---|
| s1_ospf_mtu | 通过 | 3/3 | 通过 | 100.0% | 7 | 0.23 | - |
| s2_interface_flap | 通过 | 4/4 | 通过 | 100.0% | 7 | 0.24 | - |
| s3_broadcast_storm | 通过 | 4/4 | 通过 | 100.0% | 7 | 0.16 | - |
| s4_acl_block | 通过 | 3/3 | 通过 | 100.0% | 5 | 0.17 | - |
| s5_dns_unreachable | 通过 | 3/3 | 通过 | 100.0% | 6 | 0.13 | - |

## 各场景诊断

- **s1_ospf_mtu**：R-EDGE-01 的 Gi0/0 接口 MTU 为 1400，而 SW-CORE-01 的 Gi0/1 接口 MTU 为 1500；两端 MTU 不一致导致 OSPF 邻居卡在 ExStart，无法建立 Full 邻接。
- **s2_interface_flap**：SW-AGG-01 的 Gi0/1 双工为 half，SW-ACC-01 的 Gi0/0 为 full，两端双工不匹配，导致 CRC 错误与链路频繁 up/down。
- **s3_broadcast_storm**：SW-ACC-02 的 Gi0/1 与 SW-ACC-01 的 Gi0/1 形成冗余链路，但 SW-ACC-02 的 Gi0/1 关闭了 STP（stp disable），产生二层环路和广播风暴，导致 CPU 持续飙升。
- **s4_acl_block**：FW-01 的 ACL 3010 第 5 条拒绝（deny）了 10.10.20.0/24 访问 SRV-APP-01 的 443 端口；ICMP 不受该规则影响，因此能 ping 通但 HTTPS 打不开。
- **s5_dns_unreachable**：SW-CORE-01 与 DNS-01 之间的链路 L9 中断，DNS 服务器 10.0.0.53 不可达，导致域名解析失败；业务服务器 IP 直连仍正常。
