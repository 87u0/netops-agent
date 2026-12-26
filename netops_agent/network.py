"""网络拓扑模拟器。

不是真实设备模拟器，而是一个确定性的“实验台”：
- 用拓扑图 + 故障注入，模拟 ping / traceroute / TCP 探测；
- 模拟接口计数、OSPF 邻居、设备 CPU、ACL、DNS 等常见观测；
- 同一个场景每次运行结果完全一致，便于做回归测试和离线 Demo。

真正的生产环境应把这些 handler 换成真实设备/网管接口（SNMP、Telemetry、SSH 等）。
"""
from __future__ import annotations

import copy
import ipaddress
import re
from collections import deque
from typing import Any

IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


class NetworkSim:
    def __init__(self, topology: dict, scenario: dict):
        self.topology = topology
        self.scenario = scenario
        self.faults: dict = scenario.get("faults", {})
        self.devices: dict[str, dict] = copy.deepcopy(topology["devices"])
        self.links: list[dict] = copy.deepcopy(topology["links"])
        self.alerts: list[dict] = list(scenario.get("alerts", []))
        self.interfaces: dict[str, dict[str, dict]] = {}
        self._build()

    # ── 构建状态 ────────────────────────────────────────────
    @staticmethod
    def _default_iface() -> dict:
        return {
            "status": "up",
            "mtu": 1500,
            "duplex": "full",
            "speed": "1G",
            "crc_errors": 0,
            "in_errors": 0,
            "flap_count": 0,
            "broadcast_per_sec": 10,
            "stp": True,
            "admin_down": False,
        }

    def _build(self) -> None:
        for device in self.devices:
            self.interfaces[device] = {}

        for link in self.links:
            for side in ("a", "b"):
                device = link[side]
                iface = link[f"{side}_if"]
                self.interfaces.setdefault(device, {})[iface] = self._default_iface()

        for link in self.links:
            if link["id"] in self.faults.get("down_links", []):
                for side in ("a", "b"):
                    self.interfaces[link[side]][link[f"{side}_if"]]["status"] = "down"

        for key, overrides in self.faults.get("interfaces", {}).items():
            device, iface = key.split(":", 1)
            self.interfaces.setdefault(device, {}).setdefault(iface, self._default_iface()).update(overrides)

    def _iface(self, device: str, iface: str) -> dict | None:
        return self.interfaces.get(device, {}).get(iface)

    def _cpu(self, device: str) -> int:
        return int(self.faults.get("cpu", {}).get(device, self.devices[device].get("base_cpu", 10)))

    # ── 工具：告警 / 设备状态 / 计数器 / 配置 ───────────────
    def list_alerts(self) -> list[dict]:
        return self.alerts

    def list_devices(self) -> list[dict]:
        """设备清单，便于模型把 IP 对应到设备名，减少参数幻觉。"""
        return [
            {
                "name": name,
                "role": dev.get("role", ""),
                "mgmt_ip": dev.get("mgmt_ip", ""),
            }
            for name, dev in self.devices.items()
        ]

    def _canonical_device(self, target: str) -> str | None:
        """把设备名或管理 IP 统一成设备名；找不到返回 None。"""
        if target in self.devices:
            return target
        for name, dev in self.devices.items():
            if dev.get("mgmt_ip") == target:
                return name
        return None

    def device_status(self, device: str) -> dict | None:
        device = self._canonical_device(device) or device
        if device not in self.devices:
            return None
        dev = self.devices[device]
        ifaces = self.interfaces.get(device, {})
        return {
            "device": device,
            "role": dev.get("role", ""),
            "mgmt_ip": dev.get("mgmt_ip", ""),
            "cpu_percent": self._cpu(device),
            "memory_percent": dev.get("base_memory", 30),
            "uptime": dev.get("uptime", "21d 06:41"),
            "interfaces_up": sum(1 for v in ifaces.values() if v["status"] == "up"),
            "interfaces_total": len(ifaces),
            "interfaces": {name: {"status": v["status"]} for name, v in ifaces.items()},
            "ospf_neighbors": self.faults.get("ospf_neighbors", {}).get(device, []),
            "recent_logs": self._logs(device),
        }

    def _logs(self, device: str) -> list[str]:
        logs: list[str] = []
        for name, v in self.interfaces.get(device, {}).items():
            if v["flap_count"] >= 3:
                logs.append(f"%LINEPROTO-5-UPDOWN: Interface {name} flapping, count={v['flap_count']}")
            if v["crc_errors"]:
                logs.append(f"%PHY-4-BADCRC: CRC errors on {name}: {v['crc_errors']}")
            if v["broadcast_per_sec"] >= 10000:
                logs.append(f"%STORM-3-BROADCAST: broadcast {v['broadcast_per_sec']} pps on {name}")
        for neighbor in self.faults.get("ospf_neighbors", {}).get(device, []):
            logs.append(
                f"%OSPF-5-ADJCHG: neighbor {neighbor['neighbor']} on "
                f"{neighbor['interface']} state {neighbor['state']}"
            )
        cpu = self._cpu(device)
        if cpu >= 80:
            logs.append(f"%CPU-3-HIGHCPU: CPU utilization {cpu}%")
        for rule in self.faults.get("acl_deny", []):
            if rule.get("device") == device:
                logs.append(
                    f"%ACL-6-DENY: {rule['rule']} {rule['protocol']} "
                    f"{rule['src_cidr']} -> {rule['dst']}:{rule['port']}"
                )
        dns = self.faults.get("dns", {})
        if dns.get("reachable") is False:
            logs.append(f"%DNS-3-UNREACHABLE: DNS server {dns.get('server')} unreachable")
        return logs[-10:]

    def interface_counters(self, device: str, interface: str) -> dict | None:
        device = self._canonical_device(device) or device
        attrs = self._iface(device, interface)
        if attrs is None:
            return None
        return {"device": device, "interface": interface, **attrs}

    def get_config(self, device: str, keyword: str = "") -> dict | None:
        """返回按块组织的配置片段，按关键字过滤（大小写不敏感）。"""
        device = self._canonical_device(device) or device
        if device not in self.devices:
            return None
        sections: list[dict] = [
            {
                "name": "system",
                "lines": [
                    f"hostname {device}",
                    f"interface Mgmt0 ip address {self.devices[device].get('mgmt_ip', '')} 255.255.255.0",
                ],
            }
        ]

        for name, v in self.interfaces.get(device, {}).items():
            block = [
                f"interface {name}",
                f" mtu {v['mtu']}",
                f" duplex {v['duplex']}",
                f" speed {v['speed']}",
                f" stp {'enable' if v['stp'] else 'disable'}",
            ]
            if v.get("admin_down"):
                block.append(" shutdown")
            sections.append({"name": f"interface {name}", "lines": block})

        if device in ("SW-CORE-01", "R-EDGE-01"):
            sections.append(
                {
                    "name": "ospf",
                    "lines": ["router ospf 1", " network 10.0.0.0 0.0.0.255 area 0"],
                }
            )

        dns_server = self.faults.get("dns", {}).get("server", "10.0.0.53")
        if device == "SW-CORE-01":
            sections.append(
                {
                    "name": "dhcp",
                    "lines": [
                        "ip dhcp pool LAN",
                        f" dns-server {dns_server}",
                        " default-router 10.10.20.1",
                    ],
                }
            )
        if device in ("PC-USER-01", "PC-BRANCH-01"):
            sections.append(
                {
                    "name": "host-dns",
                    "lines": [f"ip name-server {dns_server}", "ip default-gateway 10.10.20.1"],
                }
            )

        if device == "FW-01":
            acl_lines = ["acl 3010"]
            for rule in self.faults.get("acl_deny", []):
                if rule.get("device") == "FW-01":
                    acl_lines.append(
                        f" {rule['rule']} {rule['action']} {rule['protocol']} "
                        f"{rule['src_cidr']} -> {rule['dst']} eq {rule['port']}"
                    )
            sections.append({"name": "acl", "lines": acl_lines})

        if keyword:
            needle = keyword.lower()
            sections = [
                s for s in sections if any(needle in line.lower() for line in s["lines"])
            ]

        return {"device": device, "keyword": keyword, "sections": sections}

    # ── 工具：连通性探测 ────────────────────────────────────
    def _resolve_target(self, target: str) -> tuple[str | None, str | None]:
        if target in self.devices:
            return target, None
        for name, dev in self.devices.items():
            if dev.get("mgmt_ip") == target:
                return name, None
        if IP_RE.match(target):
            return None, "unknown_ip"
        # 既不是设备名也不是 IP，按域名处理
        if self.faults.get("dns", {}).get("reachable", True) is False:
            return None, "dns_failed"
        return "SRV-APP-01", None

    def _path(self, src: str, dst: str) -> tuple[list[str] | None, list[dict] | None]:
        adjacency: dict[str, list[tuple[str, dict]]] = {d: [] for d in self.devices}
        for link in self.links:
            a, b = link["a"], link["b"]
            if (
                self.interfaces[a][link["a_if"]]["status"] == "up"
                and self.interfaces[b][link["b_if"]]["status"] == "up"
            ):
                adjacency[a].append((b, link))
                adjacency[b].append((a, link))

        queue = deque([src])
        parent: dict[str, str | None] = {src: None}
        via: dict[str, dict] = {}
        while queue:
            cur = queue.popleft()
            if cur == dst:
                break
            for nxt, link in adjacency.get(cur, []):
                if nxt not in parent:
                    parent[nxt] = cur
                    via[nxt] = link
                    queue.append(nxt)

        if dst not in parent:
            return None, None

        nodes: list[str] = []
        links: list[dict] = []
        cur = dst
        while parent[cur] is not None:
            nodes.append(cur)
            links.append(via[cur])
            cur = parent[cur]  # type: ignore[assignment]
        nodes.append(src)
        nodes.reverse()
        links.reverse()
        return nodes, links

    def ping(self, src: str, dst: str) -> dict:
        src_dev, src_err = self._resolve_target(src)
        if src_dev is None:
            return {"src": src, "dst": dst, "success": False, "loss_percent": 100,
                    "rtt_ms": None, "detail": f"unknown source: {src}"}

        dst_dev, dst_err = self._resolve_target(dst)
        if dst_dev is None:
            if dst_err == "dns_failed":
                return {"src": src, "dst": dst, "success": False, "loss_percent": 100,
                        "rtt_ms": None, "detail": "DNS resolution failed: DNS server unreachable"}
            return {"src": src, "dst": dst, "success": False, "loss_percent": 100,
                    "rtt_ms": None, "detail": f"cannot resolve destination: {dst}"}

        path, links = self._path(src_dev, dst_dev)
        if path is None:
            return {"src": src, "dst": dst, "success": False, "loss_percent": 100,
                    "rtt_ms": None, "detail": "no path: a link on the path is down"}

        flapping = False
        for link in links or []:
            for side in ("a", "b"):
                if self.interfaces[link[side]][link[f"{side}_if"]]["flap_count"] >= 3:
                    flapping = True
        if flapping:
            return {"src": src, "dst": dst, "success": True, "loss_percent": 67,
                    "rtt_ms": 48, "detail": f"path {' -> '.join(path)}; interface flapping detected"}
        return {"src": src, "dst": dst, "success": True, "loss_percent": 0,
                "rtt_ms": 2, "detail": f"path {' -> '.join(path)}"}

    def traceroute(self, src: str, dst: str) -> dict:
        src_dev, _ = self._resolve_target(src)
        dst_dev, _ = self._resolve_target(dst)
        if src_dev is None or dst_dev is None:
            return {"src": src, "dst": dst, "success": False, "hops": [], "detail": "cannot resolve"}
        path, links = self._path(src_dev, dst_dev)
        if path is None:
            return {"src": src, "dst": dst, "success": False, "hops": [], "detail": "no path"}
        return {
            "src": src,
            "dst": dst,
            "success": True,
            "hops": path,
            "link_ids": [link["id"] for link in links or []],
            "detail": f"{len(path)} hops",
        }

    @staticmethod
    def _ip_in_cidr(ip: str, cidr: str) -> bool:
        try:
            return ipaddress.ip_address(ip) in ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            return False

    def test_tcp_connect(self, src: str, dst: str, port: int) -> dict:
        port = int(port)
        probe = self.ping(src, dst)
        if not probe["success"]:
            return {"src": src, "dst": dst, "port": port, "connected": False,
                    "reason": "host unreachable"}

        src_dev, _ = self._resolve_target(src)
        dst_dev, _ = self._resolve_target(dst)
        if src_dev and dst_dev:
            src_ip = self.devices[src_dev].get("mgmt_ip", "")
            dst_ip = self.devices[dst_dev].get("mgmt_ip", "")
            for rule in self.faults.get("acl_deny", []):
                if rule.get("protocol") != "tcp":
                    continue
                if int(rule.get("port", -1)) != port:
                    continue
                if not self._ip_in_cidr(src_ip, rule.get("src_cidr", "")):
                    continue
                if rule.get("dst") not in (dst_dev, dst, dst_ip):
                    continue
                return {
                    "src": src,
                    "dst": dst,
                    "port": port,
                    "connected": False,
                    "reason": f"denied by {rule.get('device')} {rule.get('rule')} (ACL)",
                    "acl_rule": rule,
                }

            services = self.devices[dst_dev].get("services", [])
            if port not in services:
                return {"src": src, "dst": dst, "port": port, "connected": False,
                        "reason": "connection refused: port not open"}

        return {"src": src, "dst": dst, "port": port, "connected": True,
                "reason": "tcp handshake ok"}
