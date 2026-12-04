from pathlib import Path
import unittest

import yaml

from cloud360 import k8s_proof, workload

ROOT = Path(__file__).resolve().parents[2]


def documents(values=k8s_proof.GOOD):
    return {f"{d['kind']}/{d['metadata']['name']}": d for d in yaml.safe_load_all(k8s_proof.render(values, "a" * 64))}


class K8sManifestTests(unittest.TestCase):
    def test_render_fills_every_placeholder_and_ships_the_code(self):
        docs = documents()
        self.assertEqual(set(docs), {"Namespace/cloud360-lab", "ResourceQuota/lab-quota", "LimitRange/lab-defaults",
                                     "ConfigMap/workload-code", "Deployment/workload", "Service/workload",
                                     "PodDisruptionBudget/workload", "HorizontalPodAutoscaler/workload"})
        self.assertEqual(set(docs["ConfigMap/workload-code"]["data"]), set(k8s_proof.CODE))
        items = docs["Deployment/workload"]["spec"]["template"]["spec"]["volumes"][0]["configMap"]["items"]
        self.assertEqual({i["key"] for i in items}, set(k8s_proof.CODE))
        template = docs["Deployment/workload"]["spec"]["template"]
        self.assertEqual(template["metadata"]["annotations"]["cloud360.io/code-sha256"], "a" * 64)

    def test_pod_meets_the_restricted_profile_and_never_pulls(self):
        docs = documents()
        self.assertEqual(docs["Namespace/cloud360-lab"]["metadata"]["labels"]["pod-security.kubernetes.io/enforce"],
                         "restricted")
        spec = docs["Deployment/workload"]["spec"]["template"]["spec"]
        container = spec["containers"][0]
        self.assertTrue(spec["securityContext"]["runAsNonRoot"])
        self.assertEqual(spec["securityContext"]["seccompProfile"]["type"], "RuntimeDefault")
        self.assertFalse(spec["automountServiceAccountToken"])
        self.assertEqual(container["securityContext"], {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                                        "capabilities": {"drop": ["ALL"]}})
        self.assertEqual(container["imagePullPolicy"], "Never")
        self.assertIn("limits", container["resources"])

    def test_probes_pass_the_host_check_and_rollout_never_drops_capacity(self):
        deployment = documents()["Deployment/workload"]
        container = deployment["spec"]["template"]["spec"]["containers"][0]
        for probe in ("readinessProbe", "livenessProbe"):
            self.assertEqual(container[probe]["httpGet"]["httpHeaders"], [{"name": "Host", "value": "127.0.0.1:8780"}])
        self.assertEqual(deployment["spec"]["strategy"]["rollingUpdate"], {"maxSurge": 1, "maxUnavailable": 0})
        self.assertNotIn("replicas", deployment["spec"])  # the HPA owns the count
        self.assertIn("preStop", container["lifecycle"])

    def test_bad_commit_changes_only_the_readiness_path(self):
        bad = documents({**k8s_proof.GOOD, "READINESS_PATH": "/does-not-exist"})["Deployment/workload"]
        self.assertEqual(bad["spec"]["template"]["spec"]["containers"][0]["readinessProbe"]["httpGet"]["path"],
                         "/does-not-exist")

    def test_compose_service_is_loopback_and_labelled(self):
        text = (ROOT / "cloud360/labs/compose.yml").read_text(encoding="utf-8")
        block = text.split("  k3s:", 1)[1].split("\nvolumes:", 1)[0]
        self.assertIn('"127.0.0.1:16443:6443", "127.0.0.1:18780:30780"', block)
        self.assertIn("rancher/k3s:v1.34.13-k3s1@sha256:", block)
        self.assertIn("--disable=traefik,servicelb,local-storage,coredns", block)
        self.assertIn('profiles: ["k8s"]', block)


class WorkloadBindTests(unittest.TestCase):
    def test_bind_is_loopback_by_default_and_rejects_other_addresses(self):
        server = workload.serve(port=0)
        try:
            self.assertEqual(server.server_address[0], "127.0.0.1")
        finally:
            server.server_close()
        with self.assertRaises(ValueError):
            workload.serve(port=0, bind="192.168.0.10")


if __name__ == "__main__":
    unittest.main()
