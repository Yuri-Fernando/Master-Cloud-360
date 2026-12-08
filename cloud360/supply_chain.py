"""Supply chain and runtime review of the lab (REAUDITORIA §8): SBOM, licenses and per-service hardening.

  py -3.10 -B -m cloud360.supply_chain [--markdown docs/audit/SUPPLY_CHAIN.md] [--no-images]

* SBOM: every pinned lab image (cloud360/labs/compose.yml plus the k3s workload image) is exported with
  ``docker save`` to non-synced staging and described by the pinned Trivy in CycloneDX, with ``--network none`` and
  ``--offline-scan``; no socket mount, nothing downloaded. Each SBOM is kept under _private (large, not in git) and
  indexed by SHA-256.
* Licenses: component licenses from the SBOMs, grouped as permissive, weak copyleft, strong copyleft, network
  copyleft (AGPL/SSPL/BUSL) and unknown; plus the Python packages pinned in cloud360/requirements-*.txt read from the
  installed metadata (offline).
* Runtime: each compose service against read-only rootfs, cap_drop ALL, no-new-privileges, non-root user, memory,
  CPU and PID limits, loopback-only ports, privileged mode, host network and Docker socket mounts.

Findings are recorded, never fixed here: changing a third-party pin or a service's runtime is a decision with its own
proof. Status PASS_WITH_FINDINGS when the review ran but found items to act on; FAIL only if something could not be
reviewed. Evidence: _private/cloud360/evidence/supply_chain/<run_id>.json.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from importlib import metadata
import json
import re
import shutil
import subprocess
from uuid import uuid4

import yaml

from cloud360 import image_scan

ROOT = image_scan.ROOT
COMPOSE = image_scan.COMPOSE
EVIDENCE = ROOT / "_private/cloud360/evidence/supply_chain"
STAGING = image_scan.STAGING.with_name("cloud360-sbom")
NETWORK_COPYLEFT = re.compile(r"(?i)\b(AGPL|SSPL|BUSL|Commons-Clause)")
STRONG_COPYLEFT = re.compile(r"(?i)\b(GPL|EUPL|OSL|CC-BY-SA)")
WEAK_COPYLEFT = re.compile(r"(?i)\b(LGPL|MPL|EPL|CDDL|CPL)")
PERMISSIVE = re.compile(r"(?i)\b(MIT|BSD|Apache|ISC|Zlib|PSF|Python|Unlicense|public[- ]domain|CC0|0BSD|BSL-1\.0|"
                        r"X11|HPND|OpenSSL|curl|WTFPL|Artistic|PostgreSQL)")
SOCKET = "docker.sock"


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def license_class(text):
    """Most restrictive family named in a license string or SPDX expression (``A OR B`` lists both: the review
    reports the most restrictive one, since the choice of the other side was never made explicitly)."""
    if not text or text.strip().lower() in ("unknown", "noassertion", "none"):
        return "unknown"
    if NETWORK_COPYLEFT.search(text):
        return "network_copyleft"
    if WEAK_COPYLEFT.search(text):
        weak = True
    else:
        weak = False
    if STRONG_COPYLEFT.search(re.sub(r"(?i)\bLGPL", "", text)):
        return "strong_copyleft"
    if weak:
        return "weak_copyleft"
    return "permissive" if PERMISSIVE.search(text) else "unknown"


def component_licenses(component):
    out = []
    for item in component.get("licenses") or []:
        lic = item.get("license") or {}
        out.append(lic.get("id") or lic.get("name") or item.get("expression") or "")
    return [x for x in out if x] or ["unknown"]


def sbom_summary(bom):
    components = bom.get("components") or []
    classes, names, unknown = Counter(), Counter(), 0
    flagged = []
    for component in components:
        licenses = component_licenses(component)
        names.update(licenses)
        kind = max((license_class(x) for x in licenses), key=SEVERITY.index)
        classes[kind] += 1
        unknown += kind == "unknown"
        if kind == "network_copyleft":
            flagged.append(f"{component.get('name')} {component.get('version', '')} ({', '.join(licenses)})".strip())
    return {"components": len(components), "license_classes": dict(classes), "top_licenses": names.most_common(8),
            "network_copyleft_components": sorted(flagged)[:20], "unknown_license_components": unknown}


SEVERITY = ["permissive", "unknown", "weak_copyleft", "strong_copyleft", "network_copyleft"]


def requirement_names():
    names = set()
    for path in sorted(ROOT.glob("cloud360/requirements-*.txt")):
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"\s*([A-Za-z0-9_.-]+)", line)
            if match and not line.strip().startswith(("#", "-")):
                names.add(match.group(1).lower())
    return sorted(names)


def python_licenses(names):
    rows = {}
    for name in names:
        try:
            meta = metadata.metadata(name)
        except metadata.PackageNotFoundError:
            rows[name] = {"installed": False, "license": None, "class": "unknown"}
            continue
        text = meta.get("License-Expression") or meta.get("License") or ""
        if not text or len(text) > 80:  # some packages paste the whole license text: use the classifiers instead
            classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License")]
            text = "; ".join(classifiers) or text[:80]
        rows[name] = {"installed": True, "version": meta.get("Version"), "license": text or None,
                      "class": license_class(text)}
    return rows


def service_hardening(name, spec):
    ports = [str(p) for p in spec.get("ports") or []]
    volumes = [str(v if isinstance(v, str) else v.get("source", "")) for v in spec.get("volumes") or []]
    caps = [str(c).upper() for c in spec.get("cap_drop") or []]
    sec = [str(s) for s in spec.get("security_opt") or []]
    user = str(spec.get("user", ""))
    row = {
        "read_only": spec.get("read_only") is True,
        "cap_drop_all": "ALL" in caps,
        "no_new_privileges": any(s.replace("=", ":").startswith("no-new-privileges") and not s.endswith("false")
                                 for s in sec),
        "non_root_user": bool(user) and user.split(":")[0] not in ("0", "root"),
        "mem_limit": "mem_limit" in spec,
        "cpu_limit": "cpus" in spec,
        "pids_limit": "pids_limit" in spec,
        "ports_loopback_only": all(p.startswith(("127.0.0.1:", "[::1]:")) for p in ports),
        "not_privileged": spec.get("privileged") is not True,
        "no_host_network": spec.get("network_mode") != "host",
        "no_docker_socket": not any(SOCKET in v for v in volumes),
    }
    return {"service": name, "image": spec.get("image"), "profiles": spec.get("profiles") or [],
            "checks": row, "missing": sorted(k for k, ok in row.items() if not ok)}


def runtime_review(text, image_user=None):
    """``image_user(image)`` returns the USER baked in a locally cached image (None if unknown): a service that does
    not declare ``user:`` still runs as non-root when its image says so, and the row records where that came from."""
    services = (yaml.safe_load(text) or {}).get("services") or {}
    rows = [service_hardening(name, spec or {}) for name, spec in sorted(services.items())]
    for row in rows:
        row["user_source"] = "compose" if row["checks"]["non_root_user"] else "not_declared"
        if not row["checks"]["non_root_user"] and image_user and row["image"]:
            baked = image_user(row["image"])
            if baked is not None:
                row["user_source"] = f"image USER {baked or '(vazio = root)'}"
                row["checks"]["non_root_user"] = bool(baked) and baked.split(":")[0] not in ("0", "root")
                row["missing"] = sorted(k for k, ok in row["checks"].items() if not ok)
    totals = Counter(k for row in rows for k, ok in row["checks"].items() if ok)
    return rows, {"services": len(rows), "passing": dict(totals)}


class Review:
    def __init__(self):
        self.run_id = f"cloud360-supply-chain-{uuid4().hex[:12]}"
        self.checks, self.facts, self.findings = [], {"images": {}}, []

    def check(self, name, ok, **detail):
        status = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
        self.checks.append({**detail, "name": name, "status": status})
        print(f"[{status}] {name} {json.dumps(detail, ensure_ascii=False, default=str)[:200]}", flush=True)
        return status == "PASS"

    @staticmethod
    def run(args, timeout=900):
        return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)

    def image_user(self, image):
        found = self.run(["docker", "image", "inspect", image_scan.local_ref(image), "--format", "{{.Config.User}}"], 60)
        return found.stdout.strip() if found.returncode == 0 else None

    def execute(self, images=True, markdown=None):
        started = utc()
        text = COMPOSE.read_text(encoding="utf-8")
        pins_before = sha256(COMPOSE.read_bytes()).hexdigest()
        rows, totals = runtime_review(text, self.image_user)
        self.facts["runtime"] = {"rows": rows, **totals}
        self.check("runtime_review_ran", bool(rows), services=len(rows))
        for row in rows:
            danger = [k for k in ("not_privileged", "no_host_network", "no_docker_socket") if k in row["missing"]]
            if danger:
                self.findings.append(f"{row['service']}: {', '.join(danger)} (profiles {row['profiles'] or ['default']})")
        exposed = [r["service"] for r in rows if "ports_loopback_only" in r["missing"]]
        if exposed:
            self.findings.append(f"portas fora do loopback: {', '.join(exposed)}")

        python = python_licenses(requirement_names())
        self.facts["python"] = python
        missing = sorted(k for k, v in python.items() if not v["installed"])
        self.check("python_licenses_read", bool(python), packages=len(python), not_installed=missing)
        for name, row in python.items():
            if row["class"] in ("network_copyleft", "strong_copyleft"):
                self.findings.append(f"Python {name}: {row['license']} ({row['class']})")

        if images:
            self.sboms(text)
        self.check("pins_unchanged_during_run", sha256(COMPOSE.read_bytes()).hexdigest() == pins_before)
        return self.finish(started, markdown)

    def sboms(self, text):
        meta = image_scan.TRIVY_CACHE / "db/metadata.json"
        scanner = self.run(["docker", "image", "inspect", image_scan.TRIVY, "--format", "{{.Id}}"], 60)
        if not self.check("preflight_scanner", scanner.returncode == 0 and meta.exists(), scanner=image_scan.TRIVY):
            return
        images = [*image_scan.lab_images(text), *image_scan.EXTRA_IMAGES]
        out = EVIDENCE / self.run_id
        out.mkdir(parents=True, exist_ok=True)
        STAGING.mkdir(parents=True, exist_ok=True)
        try:
            for image in images:
                self.sbom(image, out)
        finally:
            shutil.rmtree(STAGING, ignore_errors=True)
        self.check("staging_tarballs_removed", not STAGING.exists())
        for image, row in self.facts["images"].items():
            for item in row.get("network_copyleft_components", []):
                self.findings.append(f"{image}: {item}")

    def sbom(self, image, out):
        ref = image_scan.local_ref(image)
        name = re.sub(r"[^a-z0-9]+", "_", ref.lower()).strip("_")
        if self.run(["docker", "image", "inspect", ref, "--format", "{{.Id}}"], 60).returncode:
            self.check(f"sbom_{name}", "SKIP", image=image, reason="image not in the local cache (not pulled)")
            return
        tarball = STAGING / f"{name}.tar"
        save = self.run(["docker", "save", "-o", str(tarball), ref], 900)
        if save.returncode:
            self.check(f"sbom_{name}", False, image=image, error=save.stderr.strip()[-200:])
            return
        coverage = "os_and_language_packages"
        result = self.trivy(tarball)
        if result.returncode and "java db" in (result.stderr + result.stdout).lower():
            # Same limit as image_scan: the Java index is not cached and the run is offline. Describe OS packages
            # only and say so, instead of downloading or failing.
            coverage = "os_packages_only (Java index not cached; JARs not described)"
            result = self.trivy(tarball, "--pkg-types", "os")
        tarball.unlink(missing_ok=True)
        try:
            bom = json.loads(result.stdout)
        except ValueError:
            self.check(f"sbom_{name}", False, image=image, error=(result.stderr or result.stdout).strip()[-300:])
            return
        raw = result.stdout.encode("utf-8")
        path = out / f"{name}.cdx.json"
        path.write_bytes(raw)
        summary = sbom_summary(bom)
        summary.update(image=image, sbom=path.relative_to(ROOT).as_posix(), sha256=sha256(raw).hexdigest(),
                       format=f"{bom.get('bomFormat')} {bom.get('specVersion')}", coverage=coverage)
        self.facts["images"][image] = summary
        self.check(f"sbom_{name}", True, image=image, components=summary["components"],
                   network_copyleft=len(summary["network_copyleft_components"]), coverage=coverage)

    def trivy(self, tarball, *extra):
        return self.run(["docker", "run", "--rm", "--network", "none",
                         "-v", f"{STAGING.as_posix()}:/in:ro",
                         "-v", f"{image_scan.TRIVY_CACHE.as_posix()}:/root/.cache/trivy",
                         image_scan.TRIVY, "image", "--input", f"/in/{tarball.name}", "--format", "cyclonedx",
                         "--scanners", "license", "--quiet", "--skip-db-update", "--skip-java-db-update",
                         "--offline-scan", "--timeout", "15m", *extra], 1200)

    def finish(self, started, markdown):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        failed = any(c["status"] == "FAIL" for c in self.checks)
        status = "FAIL" if failed or not self.checks else "PASS_WITH_FINDINGS" if self.findings else "PASS"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scanner": image_scan.TRIVY, "checks": self.checks, "findings": self.findings, "facts": self.facts,
                  "limits": LIMITS}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, default=str, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        if markdown:
            (ROOT / markdown).write_text(render(record), encoding="utf-8")
        print(json.dumps({"run_id": self.run_id, "status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest(), "findings": len(self.findings),
                          "passed": sum(c["status"] == "PASS" for c in self.checks), "total": len(self.checks)},
                         indent=1))
        return record


LIMITS = [
    "Licenças vêm dos metadados dos pacotes (dpkg/apk/rpm e manifestos de linguagem); arquivos sem metadado e "
    "binários estáticos aparecem como 'unknown'. Não é parecer jurídico.",
    "Expressões 'A OR B' são classificadas pela família mais restritiva citada.",
    "O índice Java do Trivy não está em cache: JARs podem ficar sem componente no SBOM.",
    "As imagens são usadas só localmente no laboratório; obrigações de distribuição de GPL/LGPL nascem ao "
    "redistribuir a imagem, o que o projeto não faz.",
    "A revisão de runtime lê o compose do laboratório; contêineres de terceiros já existentes na VPS não são "
    "alterados nem inspecionados aqui.",
]


def render(record):
    f = record["facts"]
    out = ["# Cadeia de suprimentos e endurecimento em runtime · Cloud 360", "",
           f"Gerado por `cloud360/supply_chain.py` · execução `{record['run_id']}` · status **{record['status']}** · "
           f"commit `{record['source_commit'][:7]}`{' com mudanças não commitadas' if record['worktree_dirty'] else ''}.",
           "", "Nada foi alterado: pins e runtime ficam como estão; cada achado vira recomendação.", "",
           "## Endurecimento por serviço (cloud360/labs/compose.yml)", "",
           "| Serviço | Perfis | Usuário | Faltando |", "|---|---|---|---|"]
    for row in f["runtime"]["rows"]:
        out.append(f"| `{row['service']}` | {', '.join(row['profiles']) or 'padrão'} | {row.get('user_source', '—')} | "
                   f"{', '.join(row['missing']) or '—'} |")
    total = f["runtime"]["services"]
    out += ["", "| Controle | Serviços que atendem |", "|---|---|"]
    out += [f"| {k} | {f['runtime']['passing'].get(k, 0)}/{total} |"
            for k in f["runtime"]["rows"][0]["checks"]] if f["runtime"]["rows"] else []
    if f["images"]:
        out += ["", "## SBOM e licenças das imagens", "",
                "| Imagem | Componentes | Permissiva | Copyleft fraca | Copyleft forte | Copyleft de rede | Desconhecida "
                "| Cobertura |", "|---|---|---|---|---|---|---|---|"]
        for image, row in sorted(f["images"].items()):
            c = row["license_classes"]
            out.append(f"| `{image}` | {row['components']} | {c.get('permissive', 0)} | {c.get('weak_copyleft', 0)} | "
                       f"{c.get('strong_copyleft', 0)} | {c.get('network_copyleft', 0)} | {c.get('unknown', 0)} | "
                       f"{'completa' if row.get('coverage', '').startswith('os_and') else 'só pacotes do SO'} |")
    out += ["", "## Licenças das dependências Python fixadas", "", "| Pacote | Versão | Licença | Família |",
            "|---|---|---|---|"]
    out += [f"| `{k}` | {v.get('version') or '—'} | {v.get('license') or 'não instalado'} | {v['class']} |"
            for k, v in sorted(f["python"].items())]
    out += ["", "## Achados", ""] + ([f"- {x}" for x in record["findings"]] or ["- nenhum"])
    out += ["", "## Limites da revisão", ""] + [f"- {x}" for x in record["limits"]]
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--markdown", help="repository-relative path for the report")
    parser.add_argument("--no-images", action="store_true", help="skip the SBOM part (runtime and Python only)")
    args = parser.parse_args(argv)
    return 0 if Review().execute(not args.no_images, args.markdown)["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
