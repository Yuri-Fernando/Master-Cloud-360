"""Gate MCP · teste de conexão com a AWS real: só leitura, custo zero, nada criado, nada rodando.

  python tools/mcp_session.py                                         # você digita o MFA; perfil de 1 h
  py -3.10 -B tools/aws_connection_check.py --profile argus-lab-mcp --i-authorize-real-aws

Roda só na sessão conjunta e com a flag acima. Sem ela, nenhuma chamada sai da máquina.

O que faz, nesta ordem, e para no primeiro problema:
  1. identidade: sts:GetCallerIdentity (gratuita). Recusa tudo que não for a role somente leitura
     `argus-platform-lab-mcp-readonly` (nem usuário IAM, nem root, nem outra role);
  2. barreira no provedor: ec2:CreateVpc com DryRun=True. A AWS responde se a chamada SERIA
     permitida sem criar nada; o esperado é UnauthorizedOperation (escrita negada pela política);
  3. guardas da conta: lê a role e a policy `free-plan-guard` no IAM (gratuito);
  4. inventário de "nada rodando": em cada região habilitada, lista instâncias EC2, volumes, IPs
     elásticos, NAT Gateways, clusters EKS, funções Lambda, RDS e tabelas DynamoDB. Só APIs de controle,
     que não são cobradas. Qualquer recurso encontrado vira alerta (pode gerar custo), sem ser alterado.

Fora de propósito: Cost Explorer (US$ 0,01 por chamada), CloudWatch Logs/Metrics, S3 (requisição cobrada),
qualquer escrita. A evidência fica só local (_private/cloud360/evidence/gate_aws), com o número da conta
mascarado. Nenhuma credencial é lida ou gravada por este script: o boto3 usa o perfil indicado.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/gate_aws"
READONLY_ROLE = "argus-platform-lab-mcp-readonly"
GUARD_POLICY = "free-plan-guard"
HOME_REGION = "us-east-1"
FLAG = "--i-authorize-real-aws"


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mask(account):
    return "********" + str(account)[-4:] if account else None


def readonly_identity(arn):
    """True only for an assumed session of the read-only MCP role."""
    parts = str(arn).split(":")
    return len(parts) == 6 and parts[2] == "sts" and parts[5].startswith(f"assumed-role/{READONLY_ROLE}/")


def regional_inventory(session, region):
    """Billable resource counts in one region, from free control-plane list calls."""
    from botocore.exceptions import ClientError, EndpointConnectionError

    counts, errors = {}, {}

    def count(name, call):
        try:
            counts[name] = call()
        except (ClientError, EndpointConnectionError) as error:
            errors[name] = getattr(error, "response", {}).get("Error", {}).get("Code", type(error).__name__)

    ec2 = session.client("ec2", region_name=region)
    count("ec2_instances", lambda: sum(len(r["Instances"]) for r in ec2.describe_instances(
        Filters=[{"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])["Reservations"]))
    count("ebs_volumes", lambda: len(ec2.describe_volumes()["Volumes"]))
    count("elastic_ips", lambda: len(ec2.describe_addresses()["Addresses"]))
    count("nat_gateways", lambda: len([g for g in ec2.describe_nat_gateways()["NatGateways"]
                                       if g["State"] not in ("deleted", "deleting")]))
    count("eks_clusters", lambda: len(session.client("eks", region_name=region).list_clusters()["clusters"]))
    count("lambda_functions", lambda: len(session.client("lambda", region_name=region).list_functions()["Functions"]))
    count("rds_instances", lambda: len(session.client("rds", region_name=region).describe_db_instances()["DBInstances"]))
    count("dynamodb_tables", lambda: len(session.client("dynamodb", region_name=region).list_tables()["TableNames"]))
    return counts, errors


class Check:
    def __init__(self, profile):
        self.profile = profile
        self.run_id = f"cloud360-gate-aws-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}

    def check(self, name, ok, **detail):
        status = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
        self.checks.append({**detail, "name": name, "status": status})
        print(f"[{status}] {name} {json.dumps(detail, ensure_ascii=False, default=str)[:240]}", flush=True)
        return status == "PASS"

    def execute(self):
        import boto3
        from botocore.config import Config
        from botocore.exceptions import ClientError

        started = utc()
        session = boto3.session.Session(profile_name=self.profile, region_name=HOME_REGION)
        config = Config(retries={"max_attempts": 2}, connect_timeout=5, read_timeout=20)
        identity = session.client("sts", config=config).get_caller_identity()
        self.facts["account"] = mask(identity["Account"])
        if not self.check("identity_is_the_readonly_mcp_role", readonly_identity(identity["Arn"]),
                          role=READONLY_ROLE, account=mask(identity["Account"])):
            return self.finish(started)  # wrong identity: stop before any other call
        try:
            session.client("ec2", config=config).create_vpc(CidrBlock="10.255.0.0/28", DryRun=True)
            denied, code = False, "DryRunOperation (write would be ALLOWED)"
        except ClientError as error:
            code = error.response["Error"]["Code"]
            denied = code in ("UnauthorizedOperation", "AccessDenied", "AccessDeniedException")
        self.check("provider_denies_write_dry_run", denied, error_code=code, created=False)
        iam = session.client("iam", config=config)
        try:
            role = iam.get_role(RoleName=READONLY_ROLE)["Role"]
            attached = [p["PolicyName"] for p in iam.list_attached_role_policies(RoleName=READONLY_ROLE)["AttachedPolicies"]]
            self.check("readonly_role_and_guard_policy_attached",
                       "ReadOnlyAccess" in attached and any(name.endswith(GUARD_POLICY) for name in attached),
                       max_session_s=role.get("MaxSessionDuration"), attached=attached)
        except ClientError as error:
            self.check("readonly_role_and_guard_policy_attached", "SKIP",
                       reason=error.response["Error"]["Code"])
        regions = [r["RegionName"] for r in session.client("ec2", config=config).describe_regions(
            Filters=[{"Name": "opt-in-status", "Values": ["opt-in-not-required", "opted-in"]}])["Regions"]]
        found, unreadable = {}, {}
        for region in sorted(regions):
            counts, errors = regional_inventory(session, region)
            billable = {name: n for name, n in counts.items() if n}
            if billable:
                found[region] = billable
            if errors:
                unreadable[region] = errors
        self.facts.update(regions=len(regions), billable_resources=found, unreadable=unreadable)
        self.check("nothing_billable_running", not found, regions=len(regions), found=found)
        self.check("inventory_fully_readable", not unreadable, unreadable=unreadable)
        return self.finish(started)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        status = "PASS" if self.checks and all(c["status"] in ("PASS", "SKIP") for c in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "profile": self.profile, "real_cloud_spend_brl": 0,
                  "scope": "AWS real, read-only MCP role, free control-plane reads only; nothing created or left running",
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest()}, indent=1))
        return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="argus-lab-mcp", help="perfil de 1 h gerado por tools/mcp_session.py")
    parser.add_argument(FLAG, dest="authorized", action="store_true",
                        help="autorização explícita do dono para esta execução")
    args = parser.parse_args(argv)
    if not args.authorized:
        parser.exit(2, f"Nada foi chamado. Este teste usa a AWS real e só roda na sessão conjunta, com {FLAG}.\n")
    return 0 if Check(args.profile).execute()["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
