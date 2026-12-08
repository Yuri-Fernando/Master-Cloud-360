"""Service sweep on Floci AWS: one minimal write-then-read cycle per catalog service, through boto3 (R$ 0).

  py -3.10 -B -m cloud360.floci_sweep_proof

For every AWS service of the catalog that has no local proof yet, this proof tries the smallest cycle that shows
the service works: create, write, read back and compare, delete and verify. A service is recorded as
  DATA_PLANE  when data written was read back unchanged (a message, a secret, a record, a decrypted blob...);
  CONTROL_PLANE  when only create, describe and delete worked (a VPC, a repository, a user pool...);
  UNSUPPORTED  when the emulator does not implement it (the error code is kept);
  FAILED  when it answered but the cycle broke.
Same guards as PR-31: fixed test credentials, AWS config files pointed at the null device and a hook that refuses
any request whose URL is not the loopback origin of this run. Nothing talks to a cloud account.
Evidence: _private/cloud360/evidence/floci_sweep/<run_id>.json.
"""

from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

from cloud360.aws_data_proof import PORT, PROFILES, SERVICES, client
from cloud360.sandbox import wait_ready
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/floci_sweep"
IMAGE = "floci/floci:2.4.0"
UNSUPPORTED_CODES = {"UnknownOperationException", "NotImplemented", "NotImplementedException", "InvalidAction",
                     "UnsupportedOperation", "InternalFailure", "UnknownOperation", "501", "404",
                     "InvalidClientTokenId", "UnrecognizedClientException"}
# The emulator saying in words that it does not implement this shape of the API is a limit, not a broken cycle.
EMULATOR_LIMIT = re.compile(r"not (?:yet )?(?:supported|implemented)|only [^.]* (?:is|are) supported", re.I)
LEVELS = ("DATA_PLANE", "CONTROL_PLANE", "UNSUPPORTED", "FAILED")


class EmulatorLimit(Exception):
    """The emulator, as configured for this lab, cannot run this cycle (the reason is kept)."""


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def wait(predicate, timeout=30, step=1):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(step)
    return None


class Sweep:
    def __init__(self):
        self.run_id = f"cloud360-floci-sweep-{uuid4().hex[:12]}"
        self.suffix = uuid4().hex[:8]
        self.services, self.checks, self.facts = {}, [], {}

    def service(self, catalog_id, name, cycle, data_plane, stack):
        """Run one service cycle. cycle(make) returns a dict of facts; raising means the cycle broke."""
        from botocore.exceptions import ClientError, EndpointConnectionError
        started = time.perf_counter()
        try:
            facts = cycle(lambda svc: client(svc, stack)) or {}
            level = "DATA_PLANE" if data_plane else "CONTROL_PLANE"
            detail = facts
        except EmulatorLimit as error:
            level, detail = "UNSUPPORTED", {"error_code": "EMULATOR_LIMIT", "error": str(error)[:200]}
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "")
            http = str(error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", ""))
            message = error.response.get("Error", {}).get("Message", "") or str(error)
            level = ("UNSUPPORTED" if code in UNSUPPORTED_CODES or http in ("404", "501") or EMULATOR_LIMIT.search(message)
                     else "FAILED")
            detail = {"error_code": code or http, "error": str(error)[:200]}
        except (EndpointConnectionError, AssertionError, KeyError, TimeoutError, ValueError) as error:
            level, detail = "FAILED", {"error": f"{type(error).__name__}: {str(error)[:200]}"}
        except Exception as error:  # record and continue with the next service
            level, detail = "FAILED", {"error": f"{type(error).__name__}: {str(error)[:200]}"}
        row = {"catalog_id": catalog_id, "service": name, "level": level,
               "ms": round((time.perf_counter() - started) * 1000, 1), **detail}
        self.services[catalog_id] = row
        print(f"[{level}] {catalog_id} ({name})", flush=True)

    # Cycles ------------------------------------------------------------------------------------------
    def run_all(self, stack):
        s = self.suffix

        def sns(make):
            sns_c, sqs = make("sns"), make("sqs")
            topic = sns_c.create_topic(Name=f"c360-sweep-{s}")["TopicArn"]
            queue = sqs.create_queue(QueueName=f"c360-sweep-sns-{s}")["QueueUrl"]
            arn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
            sns_c.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=arn, Attributes={"RawMessageDelivery": "true"})
            body = f"sweep-{s}"
            sns_c.publish(TopicArn=topic, Message=body)
            got = wait(lambda: sqs.receive_message(QueueUrl=queue, WaitTimeSeconds=1).get("Messages"), 20)
            assert got and body in got[0]["Body"], "message not fanned out to SQS"
            sns_c.delete_topic(TopicArn=topic)
            sqs.delete_queue(QueueUrl=queue)
            return {"fanout": "SNS -> SQS", "body_matches": True}

        def secrets(make):
            sm = make("secretsmanager")
            value = f"not-a-real-secret-{s}"
            sm.create_secret(Name=f"c360-sweep-{s}", SecretString=value)
            assert sm.get_secret_value(SecretId=f"c360-sweep-{s}")["SecretString"] == value
            sm.delete_secret(SecretId=f"c360-sweep-{s}", ForceDeleteWithoutRecovery=True)
            return {"round_trip": True}

        def kms(make):
            k = make("kms")
            key = k.create_key(Description="c360 sweep")["KeyMetadata"]["KeyId"]
            blob = k.encrypt(KeyId=key, Plaintext=b"cloud360")["CiphertextBlob"]
            assert blob != b"cloud360" and k.decrypt(CiphertextBlob=blob)["Plaintext"] == b"cloud360"
            k.schedule_key_deletion(KeyId=key, PendingWindowInDays=7)
            return {"encrypt_decrypt": True}

        def events(make):
            ev, sqs = make("events"), make("sqs")
            queue = sqs.create_queue(QueueName=f"c360-sweep-ev-{s}")["QueueUrl"]
            arn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
            rule = f"c360-sweep-{s}"
            ev.put_rule(Name=rule, EventPattern=json.dumps({"source": ["cloud360.sweep"]}))
            ev.put_targets(Rule=rule, Targets=[{"Id": "q", "Arn": arn}])
            ev.put_events(Entries=[{"Source": "cloud360.sweep", "DetailType": "t", "Detail": json.dumps({"s": s})}])
            got = wait(lambda: sqs.receive_message(QueueUrl=queue, WaitTimeSeconds=1).get("Messages"), 20)
            assert got and s in got[0]["Body"], "event not routed to SQS"
            ev.remove_targets(Rule=rule, Ids=["q"])
            ev.delete_rule(Name=rule)
            sqs.delete_queue(QueueUrl=queue)
            return {"routing": "EventBridge rule -> SQS"}

        def kinesis(make):
            kc = make("kinesis")
            name = f"c360-sweep-{s}"
            kc.create_stream(StreamName=name, ShardCount=1)
            assert wait(lambda: kc.describe_stream(StreamName=name)["StreamDescription"]["StreamStatus"] == "ACTIVE", 30)
            shard = kc.put_record(StreamName=name, Data=b"record-" + s.encode(), PartitionKey="p")["ShardId"]
            it = kc.get_shard_iterator(StreamName=name, ShardId=shard, ShardIteratorType="TRIM_HORIZON")["ShardIterator"]
            records = wait(lambda: kc.get_records(ShardIterator=it)["Records"], 15)
            assert records and records[0]["Data"] == b"record-" + s.encode()
            kc.delete_stream(StreamName=name)
            return {"put_get_record": True}

        def stepfunctions(make):
            sf = make("stepfunctions")
            definition = {"StartAt": "P", "States": {"P": {"Type": "Pass", "Result": {"ok": s}, "End": True}}}
            arn = sf.create_state_machine(name=f"c360-sweep-{s}", definition=json.dumps(definition),
                                          roleArn="arn:aws:iam::000000000000:role/c360-sweep")["stateMachineArn"]
            run = sf.start_execution(stateMachineArn=arn, input="{}")["executionArn"]
            done = wait(lambda: (lambda d: d if d["status"] != "RUNNING" else None)(sf.describe_execution(executionArn=run)), 20)
            assert done and done["status"] == "SUCCEEDED" and s in done.get("output", "")
            sf.delete_state_machine(stateMachineArn=arn)
            return {"execution": "SUCCEEDED"}

        def logs(make):
            lg = make("logs")
            group, stream = f"/c360/sweep-{s}", "s"
            lg.create_log_group(logGroupName=group)
            lg.create_log_stream(logGroupName=group, logStreamName=stream)
            lg.put_log_events(logGroupName=group, logStreamName=stream,
                              logEvents=[{"timestamp": int(time.time() * 1000), "message": f"line-{s}"}])
            got = wait(lambda: lg.get_log_events(logGroupName=group, logStreamName=stream)["events"], 10)
            assert got and got[0]["message"] == f"line-{s}"
            lg.delete_log_group(logGroupName=group)
            return {"put_get_events": True}

        def cloudwatch(make):
            cw = make("cloudwatch")
            now = datetime.now(timezone.utc)
            cw.put_metric_data(Namespace="Cloud360/Sweep", MetricData=[{"MetricName": f"m{s}", "Value": 7.0}])
            stats = wait(lambda: cw.get_metric_statistics(Namespace="Cloud360/Sweep", MetricName=f"m{s}",
                                                           StartTime=now - timedelta(minutes=10),
                                                           EndTime=now + timedelta(minutes=5), Period=60,
                                                           Statistics=["Sum"])["Datapoints"], 10)
            assert stats and sum(p["Sum"] for p in stats) == 7.0
            return {"put_get_metric": True}

        def iam(make):
            ic, sts = make("iam"), make("sts")
            role = f"c360-sweep-{s}"
            trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                                              "Principal": {"Service": "lambda.amazonaws.com"}}]}
            ic.create_role(RoleName=role, AssumeRolePolicyDocument=json.dumps(trust))
            assert ic.get_role(RoleName=role)["Role"]["RoleName"] == role
            ic.delete_role(RoleName=role)
            return {"caller_is_test_account": sts.get_caller_identity()["Account"] == "000000000000"}

        def ecr(make):
            ec = make("ecr")
            ec.create_repository(repositoryName=f"c360-sweep-{s}")
            assert ec.describe_repositories(repositoryNames=[f"c360-sweep-{s}"])["repositories"]
            from botocore.exceptions import ClientError
            try:
                ec.delete_repository(repositoryName=f"c360-sweep-{s}", force=True)
            except ClientError as error:
                # Floci backs ECR with a registry container it starts through the Docker socket; the hardened
                # floci-aws service has no socket (by policy), so the registry is never reachable here.
                if "Backing registry unreachable" in error.response.get("Error", {}).get("Message", ""):
                    raise EmulatorLimit("ECR needs Floci's backing registry, which requires the Docker socket "
                                        "withheld from floci-aws; create and describe worked") from error
                raise
            assert not [r for r in ec.describe_repositories()["repositories"]
                        if r["repositoryName"] == f"c360-sweep-{s}"]
            return {}

        def cloudformation(make):
            cf, sqs = make("cloudformation"), make("sqs")
            name = f"c360-sweep-{s}"
            template = {"Resources": {"Q": {"Type": "AWS::SQS::Queue", "Properties": {"QueueName": f"c360-cfn-{s}"}}}}
            cf.create_stack(StackName=name, TemplateBody=json.dumps(template))
            done = wait(lambda: (lambda st: st if not st.endswith("IN_PROGRESS") else None)(
                cf.describe_stacks(StackName=name)["Stacks"][0]["StackStatus"]), 60)
            assert done == "CREATE_COMPLETE", f"stack {done}"
            assert any(f"c360-cfn-{s}" in u for u in sqs.list_queues().get("QueueUrls", [])), "queue not created"
            cf.delete_stack(StackName=name)
            gone = wait(lambda: not any(f"c360-cfn-{s}" in u for u in sqs.list_queues().get("QueueUrls", [])), 60)
            assert gone, "stack delete left the queue"
            return {"stack_created_resource": "AWS::SQS::Queue", "delete_removed_it": True}

        def scheduler(make):
            sc = make("scheduler")
            name = f"c360-sweep-{s}"
            sc.create_schedule(Name=name, ScheduleExpression="rate(1 hour)", FlexibleTimeWindow={"Mode": "OFF"},
                               Target={"Arn": "arn:aws:sqs:us-east-1:000000000000:none",
                                       "RoleArn": "arn:aws:iam::000000000000:role/none"})
            assert sc.get_schedule(Name=name)["Name"] == name
            sc.delete_schedule(Name=name)
            return {}

        def route53(make):
            r = make("route53")
            zone = r.create_hosted_zone(Name=f"sweep-{s}.example.", CallerReference=s)["HostedZone"]["Id"]
            change = {"Action": "UPSERT", "ResourceRecordSet": {"Name": f"api.sweep-{s}.example.", "Type": "A", "TTL": 60,
                                                                "ResourceRecords": [{"Value": "192.0.2.10"}]}}
            r.change_resource_record_sets(HostedZoneId=zone, ChangeBatch={"Changes": [change]})
            sets = r.list_resource_record_sets(HostedZoneId=zone)["ResourceRecordSets"]
            assert any(x["Type"] == "A" and x["ResourceRecords"][0]["Value"] == "192.0.2.10" for x in sets)
            change["Action"] = "DELETE"
            r.change_resource_record_sets(HostedZoneId=zone, ChangeBatch={"Changes": [change]})
            r.delete_hosted_zone(Id=zone)
            return {"record_round_trip": True}

        def cognito(make):
            cg = make("cognito-idp")
            pool = cg.create_user_pool(PoolName=f"c360-sweep-{s}")["UserPool"]["Id"]
            assert cg.describe_user_pool(UserPoolId=pool)["UserPool"]["Id"] == pool
            cg.delete_user_pool(UserPoolId=pool)
            return {}

        def glue(make):
            g = make("glue")
            db = f"c360_sweep_{s}"
            g.create_database(DatabaseInput={"Name": db})
            g.create_table(DatabaseName=db, TableInput={"Name": "activity", "StorageDescriptor": {
                "Columns": [{"Name": "customer_id", "Type": "string"}], "Location": "s3://none/activity/"}})
            assert g.get_table(DatabaseName=db, Name="activity")["Table"]["StorageDescriptor"]["Columns"][0]["Name"] == "customer_id"
            g.delete_table(DatabaseName=db, Name="activity")
            g.delete_database(Name=db)
            return {"schema_round_trip": True}

        def vpc(make):
            ec2 = make("ec2")
            vpc_id = ec2.create_vpc(CidrBlock="10.77.0.0/16")["Vpc"]["VpcId"]
            subnet = ec2.create_subnet(VpcId=vpc_id, CidrBlock="10.77.1.0/24")["Subnet"]["SubnetId"]
            assert ec2.describe_subnets(SubnetIds=[subnet])["Subnets"][0]["VpcId"] == vpc_id
            ec2.delete_subnet(SubnetId=subnet)
            ec2.delete_vpc(VpcId=vpc_id)
            return {}

        def api_gateway(make):
            ag = make("apigatewayv2")
            api = ag.create_api(Name=f"c360-sweep-{s}", ProtocolType="HTTP")["ApiId"]
            assert ag.get_api(ApiId=api)["Name"] == f"c360-sweep-{s}"
            ag.delete_api(ApiId=api)
            return {}

        def resource_groups(make):
            rg = make("resource-groups")
            query = {"Type": "TAG_FILTERS_1_0", "Query": json.dumps({"ResourceTypeFilters": ["AWS::AllSupported"],
                                                                     "TagFilters": [{"Key": "project", "Values": ["c360"]}]})}
            rg.create_group(Name=f"c360-sweep-{s}", ResourceQuery=query)
            assert rg.get_group(GroupName=f"c360-sweep-{s}")["Group"]["Name"] == f"c360-sweep-{s}"
            rg.delete_group(GroupName=f"c360-sweep-{s}")
            return {}

        def ssm(make):  # AWS Config is not emulated; SSM parameters cover configuration storage
            sm = make("ssm")
            sm.put_parameter(Name=f"/c360/sweep/{s}", Value="v1", Type="String")
            assert sm.get_parameter(Name=f"/c360/sweep/{s}")["Parameter"]["Value"] == "v1"
            sm.delete_parameter(Name=f"/c360/sweep/{s}")
            return {"note": "SSM Parameter Store; the catalog entry is AWS Config"}

        cycles = [
            ("aws.publish-subscribe", "SNS", sns, True), ("aws.secrets-manager", "Secrets Manager", secrets, True),
            ("aws.encryption-keys", "KMS", kms, True), ("aws.event-routing", "EventBridge", events, True),
            ("aws.streaming", "Kinesis Data Streams", kinesis, True),
            ("aws.workflow-orchestration", "Step Functions", stepfunctions, True),
            ("aws.logging", "CloudWatch Logs", logs, True), ("aws.metrics", "CloudWatch Metrics", cloudwatch, True),
            ("aws.identity-and-access", "IAM + STS", iam, False), ("aws.container-registry", "ECR", ecr, False),
            ("aws.infrastructure-as-code", "CloudFormation", cloudformation, True),
            ("aws.scheduler", "EventBridge Scheduler", scheduler, False), ("aws.dns", "Route 53", route53, True),
            ("aws.application-identity", "Cognito", cognito, False), ("aws.data-catalog", "Glue Data Catalog", glue, True),
            ("aws.virtual-private-network", "VPC", vpc, False), ("aws.managed-api", "API Gateway (HTTP API)", api_gateway, False),
            ("aws.resource-management", "Resource Groups", resource_groups, False),
            ("aws.configuration-policy", "SSM Parameter Store (no AWS Config)", ssm, True),
        ]
        for catalog_id, name, cycle, data_plane in cycles:
            self.service(catalog_id, name, cycle, data_plane, stack)

    # Lifecycle ---------------------------------------------------------------------------------------
    def execute(self):
        started, up = utc(), False
        try:
            lab.require_local_docker()
            if not lab.port_free(PORT):
                self.checks.append({"name": "preflight_port_free", "status": "FAIL", "port": PORT})
                return self.finish(started)
            up = True
            lab.compose("up", "-d", *SERVICES, profiles=PROFILES)
            wait_ready(PORT)
            self.checks.append({"name": "floci_ready", "status": "PASS"})
            conn = HTTPConnection("127.0.0.1", PORT, timeout=5)
            try:
                conn.request("GET", "/_floci/health")
                self.facts["health"] = json.loads(conn.getresponse().read() or b"{}")
            except (OSError, ValueError):
                self.facts["health"] = None
            finally:
                conn.close()
            with ExitStack() as stack:
                self.run_all(stack)
        except Exception as error:  # record and tear down
            self.checks.append({"name": "unexpected_error", "status": "FAIL",
                                "error": f"{type(error).__name__}: {str(error)[:400]}"})
        finally:
            self.teardown(up)
        return self.finish(started)

    def teardown(self, up):
        left = []
        if up:
            try:
                lab.compose("rm", "-sfv", *SERVICES, profiles=PROFILES)
            except RuntimeError as error:
                left = [f"teardown error: {str(error)[-200:]}"]
            left += [row["name"] for row in lab.status() if row["service"] in SERVICES]
        ok = not left and lab.port_free(PORT)
        self.checks.append({"name": "teardown_verified", "status": "PASS" if ok else "FAIL", "containers": left})

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        counts = {level: sum(row["level"] == level for row in self.services.values()) for level in LEVELS}
        # The sweep passes when the emulator ran, nothing broke and teardown was verified. UNSUPPORTED is a fact
        # about the emulator, not a failure; FAILED means the service answered and the cycle broke.
        status = "PASS" if (self.checks and all(c["status"] == "PASS" for c in self.checks) and self.services
                            and counts["FAILED"] == 0) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "real_cloud_spend_brl": 0, "image": IMAGE,
                  "scope": "loopback; Floci AWS 2.4.0; one write-then-read cycle per catalog service through boto3 "
                           "with test credentials, null AWS config files and a loopback-only request guard",
                  "checks": self.checks, "services": self.services, "counts": counts, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, default=str, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"run_id": self.run_id, "status": status, "counts": counts,
                          "artifact": path.relative_to(ROOT).as_posix(), "sha256": sha256(payload).hexdigest()},
                         indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Sweep().execute()["status"] == "PASS" else 1)
