import unittest

from netops_agent.data import get_scenario, load_topology
from netops_agent.network import NetworkSim


def make_sim(scenario_id=None):
    if scenario_id is None:
        scenario = {
            "id": "baseline",
            "title": "baseline",
            "ticket": "",
            "alerts": [],
            "faults": {},
        }
    else:
        scenario = get_scenario(scenario_id)
    return NetworkSim(load_topology(), scenario)


class NetworkSimTest(unittest.TestCase):
    def test_baseline_connectivity(self):
        sim = make_sim()
        ping = sim.ping("PC-USER-01", "SRV-APP-01")
        self.assertTrue(ping["success"])
        self.assertEqual(ping["loss_percent"], 0)
        # 支持用 IP 作为目的
        self.assertTrue(sim.ping("PC-USER-01", "10.0.0.10")["success"])
        self.assertTrue(sim.test_tcp_connect("PC-USER-01", "SRV-APP-01", 443)["connected"])

    def test_device_lookup_by_ip(self):
        sim = make_sim()
        self.assertEqual(sim.device_status("10.0.0.1")["device"], "SW-CORE-01")
        self.assertEqual(sim.interface_counters("10.0.0.1", "Gi0/1")["device"], "SW-CORE-01")
        self.assertEqual(sim.get_config("10.0.0.1", "ospf")["device"], "SW-CORE-01")

    def test_baseline_closed_port(self):
        sim = make_sim()
        result = sim.test_tcp_connect("PC-USER-01", "SRV-APP-01", 8443)
        self.assertFalse(result["connected"])
        self.assertIn("not open", result["reason"])

    def test_baseline_traceroute(self):
        sim = make_sim()
        result = sim.traceroute("PC-USER-01", "SRV-APP-01")
        self.assertTrue(result["success"])
        self.assertIn("SW-AGG-01", result["hops"])
        self.assertIn("FW-01", result["hops"])

    def test_s1_ospf_mtu_mismatch(self):
        sim = make_sim("s1_ospf_mtu")
        status = sim.device_status("R-EDGE-01")
        self.assertEqual(status["ospf_neighbors"][0]["state"], "ExStart")
        self.assertEqual(sim.interface_counters("R-EDGE-01", "Gi0/0")["mtu"], 1400)
        self.assertEqual(sim.interface_counters("SW-CORE-01", "Gi0/1")["mtu"], 1500)
        config = sim.get_config("R-EDGE-01", "mtu")
        lines = [line for section in config["sections"] for line in section["lines"]]
        self.assertTrue(any("mtu 1400" in line for line in lines))

    def test_s2_interface_flap(self):
        sim = make_sim("s2_interface_flap")
        ping = sim.ping("PC-USER-01", "SRV-APP-01")
        self.assertTrue(ping["success"])
        self.assertEqual(ping["loss_percent"], 67)
        counters = sim.interface_counters("SW-ACC-01", "Gi0/0")
        self.assertEqual(counters["flap_count"], 7)
        self.assertEqual(counters["crc_errors"], 1287)
        self.assertEqual(sim.interface_counters("SW-AGG-01", "Gi0/1")["duplex"], "half")

    def test_s3_broadcast_storm(self):
        sim = make_sim("s3_broadcast_storm")
        status = sim.device_status("SW-ACC-02")
        self.assertEqual(status["cpu_percent"], 93)
        counters = sim.interface_counters("SW-ACC-02", "Gi0/1")
        self.assertEqual(counters["broadcast_per_sec"], 45000)
        self.assertFalse(counters["stp"])
        self.assertTrue(any("STORM" in log for log in status["recent_logs"]))
        config = sim.get_config("SW-ACC-02", "stp")
        lines = [line for section in config["sections"] for line in section["lines"]]
        self.assertIn(" stp disable", lines)

    def test_s4_acl_blocks_https_but_ping_works(self):
        sim = make_sim("s4_acl_block")
        self.assertTrue(sim.ping("PC-USER-01", "SRV-APP-01")["success"])
        tcp = sim.test_tcp_connect("PC-USER-01", "SRV-APP-01", 443)
        self.assertFalse(tcp["connected"])
        self.assertIn("ACL", tcp["reason"])
        config = sim.get_config("FW-01", "acl")
        lines = [line for section in config["sections"] for line in section["lines"]]
        self.assertTrue(any("deny tcp" in line and "443" in line for line in lines))

    def test_s5_dns_unreachable(self):
        sim = make_sim("s5_dns_unreachable")
        self.assertTrue(sim.ping("PC-USER-01", "10.0.0.10")["success"])
        by_domain = sim.ping("PC-USER-01", "www.example.com")
        self.assertFalse(by_domain["success"])
        self.assertIn("DNS", by_domain["detail"])
        self.assertFalse(sim.ping("PC-USER-01", "10.0.0.53")["success"])
        self.assertEqual(sim.device_status("DNS-01")["interfaces"]["eth0"]["status"], "down")
        config = sim.get_config("SW-CORE-01", "dns")
        lines = [line for section in config["sections"] for line in section["lines"]]
        self.assertTrue(any("dns-server 10.0.0.53" in line for line in lines))
        # 链路中断不是配置 shutdown：接口 down 但不应出现 shutdown 配置
        dns_config = sim.get_config("DNS-01", "interface")
        dns_lines = [line for section in dns_config["sections"] for line in section["lines"]]
        self.assertFalse(any("shutdown" in line for line in dns_lines))


if __name__ == "__main__":
    unittest.main()
