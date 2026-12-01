#!/usr/bin/env python3
"""Point the NetworkPolicies that let a pod reach the Kubernetes API at the cluster's real API server, on every deploy.

  python3 scripts/kube-api-egress.py rendered.yaml [more.yaml ...]          (KUBECONFIG: the deploy's ServiceAccount)
  python3 scripts/kube-api-egress.py --endpointslice slice.json rendered.yaml (tests, or a slice saved by hand)

A pod reaches the API at the Service address (10.43.0.1:443 on k3s), but a NetworkPolicy sees the address after it is
translated: the control plane's own address and port. That address belongs to the cluster, not to Git: on Hetzner it
was a private 10.x address, on Contabo it is the master's public IP, and a policy written for one blocked the other
after the move (2026-11-30: seo-agent could not start a flow run, practice-dispatcher could not list its pods).

So a policy that only allows the API carries the label `kube-api-egress: "true"` and holds nothing else: this script
reads the addresses and port of the API server from EndpointSlice default/kubernetes (what the policy is matched
against) and replaces that policy's egress with exactly those, one /32 (/128) per address, in the rendered files, in
place, before the deploy diffs and applies them. The address committed in Git is the fallback for a manual apply.

Reading the slice needs ClusterRole github-ci-applier-kube-api (jithendar.com kubernetes/85-ci-applier.yaml, applied
by mrjithendar/k8s-deployments → Actions → Contabo k3s CI access). Until it is applied the answer is "forbidden": the
committed address is kept, with a warning. Any other failure, or a slice without a ready address, stops the deploy.
A copy of this script is in both mrjithendar/jithendar.com and mrjithendar/practice-programming: keep them the same.
Needs PyYAML.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

LABEL = "kube-api-egress"
SLICE = ["kubectl", "get", "endpointslices.discovery.k8s.io", "kubernetes", "--namespace", "default", "-o", "json"]


class Forbidden(Exception):
    pass


def read_slice(path: str | None) -> dict:
    if path:
        return json.loads(Path(path).read_text())
    r = subprocess.run(SLICE, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        if "forbidden" in r.stderr.lower():
            raise Forbidden(r.stderr.strip())
        raise RuntimeError(f"kubectl get endpointslice default/kubernetes failed: {r.stderr.strip()}")
    return json.loads(r.stdout)


def api_server(endpoint_slice: dict) -> tuple[list[str], list[int]]:
    """The ready addresses of the API server as CIDRs (/32 or /128), and its ports."""
    cidrs = []
    for ep in endpoint_slice.get("endpoints") or []:
        if (ep.get("conditions") or {}).get("ready") is False:
            continue
        for address in ep.get("addresses") or []:
            ip = ipaddress.ip_address(address)
            cidr = f"{ip}/{ip.max_prefixlen}"
            if cidr not in cidrs:
                cidrs.append(cidr)
    ports = sorted({int(p["port"]) for p in endpoint_slice.get("ports") or [] if p.get("port") and p.get("protocol", "TCP") == "TCP"})
    if not cidrs or not ports:
        raise RuntimeError(f"EndpointSlice default/kubernetes has no ready address and port: {json.dumps(endpoint_slice.get('endpoints'))[:300]}")
    return cidrs, ports


def is_api_policy(doc: object) -> bool:
    return isinstance(doc, dict) and doc.get("kind") == "NetworkPolicy" and str(((doc.get("metadata") or {}).get("labels") or {}).get(LABEL)) == "true"


def committed(policy: dict) -> list[str]:
    return [t["ipBlock"]["cidr"] for rule in policy["spec"].get("egress") or [] for t in rule.get("to") or [] if "ipBlock" in t]


def rewrite(docs: list, cidrs: list[str], ports: list[int]) -> list[str]:
    """Replace the egress of every labelled NetworkPolicy; one line per policy, saying what it allows now."""
    lines = []
    for doc in docs:
        if not is_api_policy(doc):
            continue
        before = committed(doc)
        spec = doc["spec"]
        spec["egress"] = [{"to": [{"ipBlock": {"cidr": c}} for c in cidrs], "ports": [{"port": p, "protocol": "TCP"} for p in ports]}]
        if "Egress" not in (spec.get("policyTypes") or []):
            spec["policyTypes"] = [*(spec.get("policyTypes") or []), "Egress"]
        meta = doc["metadata"]
        where = f"{', '.join(cidrs)} port {', '.join(map(str, ports))}"
        if sorted(before) == sorted(cidrs):
            lines.append(f"NetworkPolicy {meta.get('namespace', '')}/{meta['name']}: the API server at {where}")
        else:
            lines.append(
                f"NetworkPolicy {meta.get('namespace', '')}/{meta['name']}: the API server at {where} "
                f"(Git has {', '.join(before) or 'nothing'}: update the manifest so a manual apply allows it too)"
            )
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", help="rendered manifests, rewritten in place")
    parser.add_argument("--endpointslice", help="read the EndpointSlice from this JSON file instead of the cluster")
    args = parser.parse_args()

    try:
        cidrs, ports = api_server(read_slice(args.endpointslice))
    except Forbidden as e:
        print(
            "::warning::The deploy's ServiceAccount may not read EndpointSlice default/kubernetes, so the Kubernetes API "
            "NetworkPolicies keep the address committed in Git. Run mrjithendar/k8s-deployments → Actions → Contabo k3s "
            f"CI access once (it applies ClusterRole github-ci-applier-kube-api). {e}"
        )
        return 0
    except (RuntimeError, ValueError) as e:
        print(f"::error::{e}")
        return 1

    lines = []
    for name in args.files:
        path = Path(name)
        docs = list(yaml.safe_load_all(path.read_text()))
        changed = rewrite(docs, cidrs, ports)
        if changed:
            path.write_text(yaml.safe_dump_all(docs, sort_keys=False))
            lines += changed
    if not lines:
        print(f"::warning::No NetworkPolicy labelled {LABEL}=true in {', '.join(args.files)}: nothing to point at the API server")
    for line in lines:
        print(line)
        if "update the manifest" in line:
            print(f"::warning::{line}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and lines:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("### Kubernetes API egress\n" + "".join(f"- {line}\n" for line in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
