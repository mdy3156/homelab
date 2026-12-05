"""Validate the effective network and isolation settings from docker inspect."""
import json
import sys


LAN_IP = "192.168.0.8"
# Expected published port and Compose networks for each service.
SERVICES = {
    "postgres": (None, {"homelab-ml-platform_database"}),
    "seaweedfs": ("8333", {"homelab-ml-platform_artifacts"}),
    "mlflow": ("5000", {"homelab-ml-platform_database", "homelab-ml-platform_artifacts"}),
    "uptime-kuma": ("3001", {"homelab-monitoring_monitoring"}),
}


def check_container(container):
    service = container["Config"]["Labels"]["com.docker.compose.service"]
    port, networks = SERVICES[service]
    expected = {}
    if port:
        expected[f"{port}/tcp"] = [{"HostIp": LAN_IP, "HostPort": port}]

    host = container["HostConfig"]
    network = container["NetworkSettings"]
    if (host["PortBindings"] or {}) != expected:
        sys.exit(f"{service}: unexpected configured port bindings")
    published = {port: targets for port, targets in (network["Ports"] or {}).items() if targets}
    if published != expected:
        sys.exit(f"{service}: unexpected effective port bindings")
    connected = network["Networks"]
    if set(connected) != networks or not all(n["EndpointID"] and n["IPAddress"] for n in connected.values()):
        sys.exit(f"{service}: missing or unexpected network attachment")
    if host["Privileged"] or host["NetworkMode"] == "host":
        sys.exit(f"{service}: unexpected host privileges or host network")
    if any(mount["Source"] == "/var/run/docker.sock" for mount in container["Mounts"]):
        sys.exit(f"{service}: unexpected Docker socket mount")


if __name__ == "__main__":
    for container in json.load(sys.stdin):
        check_container(container)
    print("Effective published ports, network attachments and container isolation: OK")
