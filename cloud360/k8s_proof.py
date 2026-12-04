"""PR-29 · Lab C on k3s: deploy, rolling update, held bad rollout + rollback, self-healing, drift, HPA.

  py -3.10 -B -m cloud360.k8s_proof

Starts a disposable single-node k3s (compose profile ``k8s``), imports the locally cached
``python:3.10-slim`` image by digest (nothing is pulled for the workload), and runs the credit
workload from the repository code (ConfigMap) behind a NodePort published on 127.0.0.1 only.
The desired state is the YAML in ``cloud360/labs/k8s``; every change is a re-render and apply of
that YAML, as a GitOps controller would do, and drift is found with ``kubectl diff``. Loopback
only; nothing talks to a cloud account. k3s itself pulls its metrics-server and pause images.
"""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import threading
import time
from uuid import uuid4

from cloud360 import lb_proof
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr29"
MANIFESTS = ROOT / "cloud360/labs/k8s"
PROFILES = ("k8s",)
SERVICES = ("k3s",)
PORTS = (16443, 18780)
NODE_PORT = 18780
NAMESPACE = "cloud360-lab"
IMAGE = "python:3.10-slim"
IMAGE_DIGEST = "sha256:6ff506466f8b1e981719b468cc0023b8ef000b983cdec0eafe119d01f379e31d"
CODE = {"workload.py": "cloud360/workload.py", "telemetry.py": "cloud360/telemetry.py",
        "tracing.py": "cloud360/tracing.py", "serverless.__init__.py": "cloud360/serverless/__init__.py",
        "serverless.scoring_core.py": "cloud360/serverless/scoring_core.py"}
GOOD = {"RELEASE": "v1", "READINESS_PATH": "/healthz"}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def compose(*args, stdin=None, timeout=180):
    return subprocess.run(["docker", "compose", "-f", str(lab.COMPOSE), "-p", lab.PROJECT, "--profile", "k8s", *args],
                          cwd=ROOT, env=lab.environment(), input=stdin, capture_output=True, timeout=timeout)


def kubectl(*args, stdin=None, timeout=180):
    """kubectl inside the k3s container: no kubeconfig or client certificate ever lands on the host."""
    result = compose("exec", "-T", "k3s", "kubectl", *args, stdin=stdin.encode() if isinstance(stdin, str) else stdin,
                     timeout=timeout)
    return result.returncode, result.stdout.decode(errors="replace").strip(), result.stderr.decode(errors="replace").strip()


def code_configmap():
    data = {key: (ROOT / path).read_text(encoding="utf-8") for key, path in sorted(CODE.items())}
    digest = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {"apiVersion": "v1", "kind": "ConfigMap",
            "metadata": {"name": "workload-code", "namespace": NAMESPACE, "labels": {"app": "workload"}},
            "data": data}, digest


def render(values, code_sha):
    """namespace.yaml + code ConfigMap + workload.yaml with the knobs filled: the desired state."""
    configmap, _ = code_configmap()
    workload = (MANIFESTS / "workload.yaml").read_text(encoding="utf-8")
    for key, value in {**values, "CODE_SHA256": code_sha}.items():
        workload = workload.replace("${" + key + "}", value)
    if "${" in workload:
        raise ValueError("unrendered placeholder in workload.yaml")
    return "\n---\n".join([(MANIFESTS / "namespace.yaml").read_text(encoding="utf-8"), json.dumps(configmap),
                           workload])


class Traffic:
    """Background client through the NodePort; counts status codes and connection errors."""

    def __init__(self, workers=2, pause=0.05):
        self.workers, self.pause = workers, pause
        self.codes, self.errors, self.lock, self.stop_event, self.threads = Counter(), Counter(), threading.Lock(), \
            threading.Event(), []

    def loop(self):
        while not self.stop_event.is_set():
            try:
                status, _ = lb_proof.request(NODE_PORT, "POST", "/v1/predict", lb_proof.BODY, timeout=5)
                with self.lock:
                    self.codes[status] += 1
            except OSError as error:
                with self.lock:
                    self.errors[type(error).__name__] += 1
            if self.pause:
                time.sleep(self.pause)

    def __enter__(self):
        self.threads = [threading.Thread(target=self.loop, daemon=True) for _ in range(self.workers)]
        for thread in self.threads:
            thread.start()
        return self

    def __exit__(self, *exc):
        self.stop_event.set()
        for thread in self.threads:
            thread.join(timeout=10)

    def summary(self):
        with self.lock:
            total = sum(self.codes.values()) + sum(self.errors.values())
            return {"requests": total, "codes": {str(k): v for k, v in sorted(self.codes.items())},
                    "connection_errors": dict(self.errors),
                    "failed": total - self.codes.get(200, 0)}


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr29-k8s-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}
        self.configmap, self.code_sha = code_configmap()

    def check(self, name, status, **detail):
        status = status if isinstance(status, str) else ("PASS" if status else "FAIL")
        self.checks.append({"name": name, "status": status, **detail})
        print(f"[{status}] {name} {json.dumps(detail, default=str, ensure_ascii=False)[:300]}", flush=True)
        return status == "PASS"

    # helpers -------------------------------------------------------------------------------------
    def apply(self, values):
        return kubectl("apply", "-f", "-", stdin=render(values, self.code_sha))

    def rollout(self, timeout):
        return kubectl("-n", NAMESPACE, "rollout", "status", "deployment/workload", f"--timeout={timeout}s",
                       timeout=timeout + 30)[0] == 0

    def deployment(self):
        code, out, _ = kubectl("-n", NAMESPACE, "get", "deployment", "workload", "-o", "json")
        return json.loads(out) if code == 0 else {}

    def ready_pods(self):
        code, out, _ = kubectl("-n", NAMESPACE, "get", "pods", "-l", "app=workload", "-o", "json")
        pods = json.loads(out)["items"] if code == 0 else []
        return sorted(p["metadata"]["name"] for p in pods if p["metadata"].get("deletionTimestamp") is None and any(
            c["type"] == "Ready" and c["status"] == "True" for c in p["status"].get("conditions", [])))

    def wait(self, predicate, seconds, step=2):
        end = time.time() + seconds
        while time.time() < end:
            value = predicate()
            if value:
                return value
            time.sleep(step)
        return None

    # proof ---------------------------------------------------------------------------------------
    def execute(self):
        started, up = utc(), False
        try:
            lab.require_local_docker()
            busy = [port for port in PORTS if not lab.port_free(port)]
            if not self.check("preflight_ports_free", not busy, busy=busy):
                return self.finish(started)
            digests = subprocess.run(["docker", "image", "inspect", IMAGE, "--format", "{{json .RepoDigests}}"],
                                     capture_output=True, text=True, timeout=60).stdout
            if not self.check("workload_image_cached_with_pinned_digest", IMAGE_DIGEST in digests, digests=digests.strip()):
                return self.finish(started)
            up = True
            t0 = time.time()
            lab.compose("up", "-d", *SERVICES, profiles=PROFILES)
            node = self.wait(lambda: "Ready" in (kubectl("get", "nodes", "--no-headers")[1].split() or [""]), 150)
            self.facts["cluster_ready_s"] = round(time.time() - t0, 1)
            version = kubectl("version", "-o", "json")[1]
            self.check("cluster_ready", bool(node), seconds=self.facts["cluster_ready_s"],
                       server=(json.loads(version).get("serverVersion", {}).get("gitVersion") if version.startswith("{")
                               else None))
            if node and self.import_image():
                self.namespace_and_security()
                if self.deploy():
                    self.rolling_update()
                    self.bad_rollout_and_undo()
                    self.self_healing()
                    self.drift()
                    self.autoscaling()
        except Exception as error:  # record and tear down
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:400]}")
        finally:
            self.teardown(up)
        return self.finish(started)

    def import_image(self):
        t0 = time.time()
        save = subprocess.Popen(["docker", "save", IMAGE], stdout=subprocess.PIPE)
        result = compose("exec", "-T", "k3s", "ctr", "-n", "k8s.io", "images", "import", "-", stdin=save.stdout.read(),
                         timeout=300)
        save.wait(timeout=60)
        listed = compose("exec", "-T", "k3s", "ctr", "-n", "k8s.io", "images", "ls").stdout.decode()  # REF TYPE DIGEST ...
        return self.check("image_imported_by_digest_without_pull", result.returncode == 0 and IMAGE_DIGEST in listed,
                          seconds=round(time.time() - t0, 1))

    def namespace_and_security(self):
        code, _, err = kubectl("apply", "-f", "-", stdin=(MANIFESTS / "namespace.yaml").read_text(encoding="utf-8"))
        labels = kubectl("get", "ns", NAMESPACE, "-o", "jsonpath={.metadata.labels}")[1]
        self.check("namespace_restricted_with_quota", code == 0 and '"pod-security.kubernetes.io/enforce":"restricted"'
                   in labels.replace(" ", ""), error=err[-200:] if code else None)
        privileged = json.dumps({"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "privileged-probe",
                                                                                 "namespace": NAMESPACE},
                                 "spec": {"containers": [{"name": "x", "image": f"docker.io/library/{IMAGE}",
                                                          "imagePullPolicy": "Never",
                                                          "securityContext": {"privileged": True}}]}})
        code, _, err = kubectl("apply", "--dry-run=server", "-f", "-", stdin=privileged)
        self.check("privileged_pod_rejected_by_pod_security", code != 0 and "PodSecurity" in err, error=err[-240:])

    def deploy(self):
        t0 = time.time()
        code, _, err = self.apply({**GOOD})
        ok = code == 0 and self.rollout(150)
        ready = self.wait(lambda: (lambda pods: pods if len(pods) >= 3 else None)(self.ready_pods()), 120) or []
        self.facts["deploy_s"] = round(time.time() - t0, 1)
        if not self.check("workload_rolled_out_three_ready", ok and len(ready) == 3, ready=len(ready),
                          seconds=self.facts["deploy_s"], error=err[-300:] if code else None):
            events = kubectl("-n", NAMESPACE, "get", "events", "--sort-by=.lastTimestamp")[1]
            self.facts["deploy_events_tail"] = events.splitlines()[-15:]
            return False
        slices = json.loads(kubectl("-n", NAMESPACE, "get", "endpointslices", "-l",
                                    "kubernetes.io/service-name=workload", "-o", "json")[1])
        endpoints = sum(1 for s in slices["items"] for e in s.get("endpoints") or []
                        if (e.get("conditions") or {}).get("ready"))
        codes = Counter(lb_proof.request(NODE_PORT, "POST", "/v1/predict", lb_proof.BODY)[0] for _ in range(60))
        foreign = lb_proof.request(NODE_PORT, "GET", "/healthz", host="evil.example:18780")[0]
        metrics = lb_proof.request(NODE_PORT, "GET", "/metrics")[1].decode(errors="replace")
        pods = json.loads(kubectl("-n", NAMESPACE, "get", "pods", "-l", "app=workload", "-o", "json")[1])["items"]
        image_ids = sorted({c.get("imageID", "") for p in pods for c in p["status"].get("containerStatuses", [])})
        inspect = compose("exec", "-T", "k3s", "crictl", "inspecti", "-o", "json", f"docker.io/library/{IMAGE}").stdout
        imported = json.loads(inspect or b"{}").get("status", {}).get("id")
        self.check("pods_run_the_imported_image", bool(imported) and image_ids == [imported],
                   image_ids=image_ids, imported_image_id=imported, index_digest=IMAGE_DIGEST)
        self.check("service_serves_through_nodeport", codes == Counter({200: 60}) and endpoints == 3,
                   codes=dict(codes), ready_endpoints=endpoints)
        self.check("host_header_check_still_enforced_in_pod", foreign == 403, http_status=foreign)
        self.check("workload_metrics_exposed", "cloud360_http_requests_total" in metrics)
        return True

    def rolling_update(self):
        before = self.deployment().get("metadata", {}).get("annotations", {}).get("deployment.kubernetes.io/revision")
        t0 = time.time()
        with Traffic() as traffic:
            code, _, _ = self.apply({**GOOD, "RELEASE": "v2"})
            ok = code == 0 and self.rollout(150)
            time.sleep(2)
        after = self.deployment().get("metadata", {}).get("annotations", {}).get("deployment.kubernetes.io/revision")
        result = traffic.summary()
        self.facts["rolling_update"] = {**result, "seconds": round(time.time() - t0, 1), "revision": [before, after]}
        self.check("rolling_update_without_failed_requests", ok and before != after and result["failed"] == 0
                   and result["requests"] > 50, **self.facts["rolling_update"])

    def bad_rollout_and_undo(self):
        t0 = time.time()
        with Traffic() as traffic:
            self.apply({**GOOD, "RELEASE": "v3-broken", "READINESS_PATH": "/does-not-exist"})
            stalled = not self.rollout(50)  # progressDeadlineSeconds 45 in the manifest
            serving = len(self.ready_pods())
            undo = kubectl("-n", NAMESPACE, "rollout", "undo", "deployment/workload")[0] == 0
            recovered = undo and self.rollout(120)
            time.sleep(2)
        result = traffic.summary()
        env = {e["name"]: e.get("value") for e in self.deployment()["spec"]["template"]["spec"]["containers"][0]["env"]}
        diff_code, diff_out, _ = kubectl("diff", "-f", "-", stdin=render({**GOOD, "RELEASE": "v2"}, self.code_sha))
        self.facts["bad_rollout"] = {**result, "stalled": stalled, "ready_while_stalled": serving,
                                     "release_after_undo": env.get("CLOUD360_RELEASE"),
                                     "seconds": round(time.time() - t0, 1)}
        self.check("bad_rollout_held_by_readiness_and_rolled_back",
                   stalled and serving >= 3 and recovered and env.get("CLOUD360_RELEASE") == "v2"
                   and result["failed"] == 0, **self.facts["bad_rollout"])
        self.check("live_state_matches_desired_after_undo", diff_code == 0, diff=diff_out[-300:])

    def self_healing(self):
        before = self.ready_pods()
        victim = before[0] if before else None
        t0 = time.time()
        with Traffic() as traffic:
            kubectl("-n", NAMESPACE, "delete", "pod", victim, "--wait=false")
            healed = self.wait(lambda: (lambda pods: pods if len(pods) >= len(before) and victim not in pods else None)(
                self.ready_pods()), 90)
            time.sleep(2)
        result = traffic.summary()
        self.facts["self_healing"] = {**result, "deleted": victim, "replaced_in_s": round(time.time() - t0, 1)}
        self.check("deleted_pod_replaced_without_failed_requests", bool(healed) and result["failed"] == 0,
                   **self.facts["self_healing"])

    def drift(self):
        desired = render({**GOOD, "RELEASE": "v2"}, self.code_sha)
        clean_before = kubectl("diff", "-f", "-", stdin=desired)[0] == 0
        kubectl("-n", NAMESPACE, "delete", "pdb", "workload")
        kubectl("-n", NAMESPACE, "patch", "resourcequota", "lab-quota", "--type=merge", "-p",
                '{"spec":{"hard":{"pods":"20"}}}')
        code, out, _ = kubectl("diff", "-f", "-", stdin=desired)
        detected = code == 1 and "PodDisruptionBudget" in out and "lab-quota" in out
        kubectl("apply", "-f", "-", stdin=desired)
        reconciled = kubectl("diff", "-f", "-", stdin=desired)[0] == 0
        quota = kubectl("-n", NAMESPACE, "get", "resourcequota", "lab-quota", "-o", "jsonpath={.spec.hard.pods}")[1]
        pdb = kubectl("-n", NAMESPACE, "get", "pdb", "workload")[0] == 0
        self.facts["drift"] = {"clean_before": clean_before, "detected": detected, "reconciled": reconciled,
                               "quota_pods": quota, "pdb_restored": pdb}
        self.check("drift_detected_and_reconciled_from_desired_state",
                   clean_before and detected and reconciled and quota == "10" and pdb, **self.facts["drift"])

    def autoscaling(self):
        metrics = self.wait(lambda: '"items":[{' in kubectl("get", "--raw",
                                                             f"/apis/metrics.k8s.io/v1beta1/namespaces/{NAMESPACE}/pods")[1]
                            .replace(" ", ""), 150, step=5)
        if not self.check("pod_metrics_available", bool(metrics)):
            return
        settled = self.wait(lambda: len(self.ready_pods()) == 3 and json.loads(kubectl(
            "-n", NAMESPACE, "get", "hpa", "workload", "-o", "json")[1] or "{}").get("status", {}).get(
            "desiredReplicas") == 3, 180, step=5)
        self.facts["autoscaling_baseline_three_replicas"] = bool(settled)
        t0, peak, samples = time.time(), 3, []
        with Traffic(workers=24, pause=0) as traffic:
            end = time.time() + 180
            while time.time() < end:
                hpa = json.loads(kubectl("-n", NAMESPACE, "get", "hpa", "workload", "-o", "json")[1] or "{}")
                status = hpa.get("status", {})
                current = next((m["resource"]["current"].get("averageUtilization") for m in status.get(
                    "currentMetrics") or [] if m.get("type") == "Resource"), None)
                ready = len(self.ready_pods())
                samples.append({"t": round(time.time() - t0), "cpu_pct": current, "desired": status.get(
                    "desiredReplicas"), "ready": ready})
                peak = max(peak, ready)
                if ready > 3:
                    break
                time.sleep(5)
        top = kubectl("-n", NAMESPACE, "top", "pods")[1]
        result = traffic.summary()
        self.facts["autoscaling"] = {"peak_ready": peak, "scale_out_after_s": round(time.time() - t0, 1),
                                     "samples": samples[-12:], "traffic": result, "top": top.splitlines()}
        self.check("hpa_scaled_out_under_cpu_load", bool(settled) and peak > 3, peak_ready=peak, baseline=bool(settled),
                   seconds=self.facts["autoscaling"]["scale_out_after_s"],
                   shed_503=result["codes"].get("503", 0))

    def teardown(self, up):
        left = []
        if up:
            for _ in range(3):
                try:
                    lab.compose("rm", "-sfv", *SERVICES, profiles=PROFILES)
                    break
                except RuntimeError as error:
                    left = [f"teardown error: {str(error)[-200:]}"]
                    time.sleep(3)
            left += [row["name"] for row in lab.status() if row["service"] in SERVICES]
        ports = [port for port in PORTS if not lab.port_free(port)]
        self.check("teardown_verified", not left and not ports, containers=left, ports=ports)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(r["status"] in ("PASS", "SKIP") for r in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": "loopback; disposable single-node k3s v1.34.13 in Docker (privileged, loopback ports, "
                           "anonymous volume); workload image imported by digest from the local cache; desired state "
                           "rendered from cloud360/labs/k8s and applied; kubectl only inside the k3s container",
                  "code_sha256": self.code_sha, "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, default=str, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest(),
                          "passed": sum(r["status"] == "PASS" for r in self.checks), "total": len(self.checks)},
                         indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
