"""PR-31 · SQS and DynamoDB data plane on Floci AWS, operation by operation, through boto3.

  py -3.10 -B -m cloud360.aws_data_proof

Fail-closed: fixed test credentials, AWS config and credential files pointed at the null device
(no real profile is ever read), and an event hook that refuses any request whose URL is not the
loopback origin of this run. An operation the emulator does not implement is recorded as SKIP
with the error code, never as PASS. Nothing talks to a cloud account.
"""

from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import md5, sha256
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4

from cloud360.sandbox import wait_ready
from cloud360.storage import require_local_url
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr31"
PORT = 14566
PROFILES = ("floci-aws",)
SERVICES = ("floci-aws",)
UNSUPPORTED = {"UnknownOperationException", "NotImplemented", "NotImplementedException", "InvalidAction",
               "UnsupportedOperation", "InternalFailure"}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def client(service, stack):
    import boto3
    from botocore.config import Config

    os.environ["AWS_CONFIG_FILE"] = os.devnull
    os.environ["AWS_SHARED_CREDENTIALS_FILE"] = os.devnull
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
        os.environ.pop(name, None)
    session = boto3.session.Session(aws_access_key_id="test", aws_secret_access_key="test", region_name="us-east-1")
    result = session.client(service, endpoint_url=f"http://127.0.0.1:{PORT}",
                            config=Config(proxies={}, ignore_configured_endpoint_urls=True, connect_timeout=3,
                                          read_timeout=15, retries={"total_max_attempts": 1}))
    result.meta.events.register_first(f"before-send.{result.meta.service_model.endpoint_prefix}",
                                      lambda request, **_: require_local_url(request.url, PORT))
    stack.callback(result.close)
    return result


def digest(text):
    return sha256(text.encode()).hexdigest()


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr31-awsdata-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}
        self.suffix = uuid4().hex[:8]

    def check(self, name, action):
        """Run one operation; botocore errors for unimplemented operations become SKIP."""
        from botocore.exceptions import ClientError
        started = time.perf_counter()
        try:
            ok, detail = action()
            status = "PASS" if ok else "FAIL"
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "")
            status, detail = ("SKIP" if code in UNSUPPORTED else "FAIL"), {"error_code": code,
                                                                          "error": str(error)[:240]}
        except Exception as error:  # record and continue
            status, detail = "FAIL", {"error": f"{type(error).__name__}: {str(error)[:240]}"}
        row = {**(detail or {}), "name": name, "status": status,
               "ms": round((time.perf_counter() - started) * 1000, 1)}  # detail never overrides the verdict
        self.checks.append(row)
        print(f"[{status}] {name} {json.dumps(detail, default=str, ensure_ascii=False)[:240]}", flush=True)
        return status == "PASS"

    def execute(self):
        started, up = utc(), False
        try:
            lab.require_local_docker()
            if not self.check("preflight_port_free", lambda: (lab.port_free(PORT), {"port": PORT})):
                return self.finish(started)
            up = True
            lab.compose("up", "-d", *SERVICES, profiles=PROFILES)
            self.check("floci_ready", lambda: (wait_ready(PORT) is None, {}))  # raises on timeout
            with ExitStack() as stack:
                self.sqs(client("sqs", stack))
                self.dynamodb(client("dynamodb", stack))
        except Exception as error:  # record and tear down
            self.checks.append({"name": "unexpected_error", "status": "FAIL",
                                "error": f"{type(error).__name__}: {str(error)[:400]}"})
        finally:
            self.teardown(up)
        return self.finish(started)

    # SQS -----------------------------------------------------------------------------------------
    def sqs(self, sqs):
        names = {"dlq": f"c360-dlq-{self.suffix}", "main": f"c360-main-{self.suffix}",
                 "fifo": f"c360-orders-{self.suffix}.fifo"}
        urls = {}

        def create():
            urls["dlq"] = sqs.create_queue(QueueName=names["dlq"])["QueueUrl"]
            arn = sqs.get_queue_attributes(QueueUrl=urls["dlq"], AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
            urls["main"] = sqs.create_queue(QueueName=names["main"], Attributes={
                "VisibilityTimeout": "1", "RedrivePolicy": json.dumps({"deadLetterTargetArn": arn,
                                                                        "maxReceiveCount": "2"})})["QueueUrl"]
            listed = sqs.list_queues(QueueNamePrefix=f"c360-").get("QueueUrls", [])
            return all(u in listed for u in (urls["dlq"], urls["main"])), {"queues": len(listed)}

        if not self.check("sqs_create_queue_with_dlq_redrive", create):
            return
        bodies = [json.dumps({"tenant": f"t{i % 3}", "event": f"e{i}", "amount_minor": 100 + i}) for i in range(10)]

        def send_batch():
            response = sqs.send_message_batch(QueueUrl=urls["main"], Entries=[
                {"Id": str(i), "MessageBody": body, "MessageAttributes": {
                    "tenant": {"DataType": "String", "StringValue": json.loads(body)["tenant"]}}}
                for i, body in enumerate(bodies)])
            return len(response.get("Successful", [])) == 10 and not response.get("Failed"), {"sent": 10}

        self.check("sqs_send_message_batch_with_attributes", send_batch)

        def receive_all():
            seen, deadline = {}, time.time() + 20
            while len(seen) < 10 and time.time() < deadline:
                batch = sqs.receive_message(QueueUrl=urls["main"], MaxNumberOfMessages=10, WaitTimeSeconds=1,
                                            MessageAttributeNames=["All"]).get("Messages", [])
                for message in batch:
                    if md5(message["Body"].encode()).hexdigest() == message.get("MD5OfBody") and message["Body"] in bodies:
                        seen[message["MessageId"]] = message
                    sqs.delete_message(QueueUrl=urls["main"], ReceiptHandle=message["ReceiptHandle"])
            matched = sorted(digest(m["Body"]) for m in seen.values()) == sorted(digest(b) for b in bodies)
            tenants = all(m.get("MessageAttributes", {}).get("tenant", {}).get("StringValue") for m in seen.values())
            return matched and tenants, {"received": len(seen), "bodies_sha256_match": matched}

        self.check("sqs_long_poll_receive_and_delete_all", receive_all)

        def empty_after_delete():
            time.sleep(1.5)  # past the visibility timeout: a deleted message must not come back
            left = sqs.receive_message(QueueUrl=urls["main"], WaitTimeSeconds=1).get("Messages", [])
            return not left, {"redelivered": len(left)}

        self.check("sqs_deleted_messages_not_redelivered", empty_after_delete)

        def poison_to_dlq():
            sqs.send_message(QueueUrl=urls["main"], MessageBody="poison")
            receives, deadline = 0, time.time() + 25
            while time.time() < deadline:
                got = sqs.receive_message(QueueUrl=urls["main"], WaitTimeSeconds=1).get("Messages", [])
                receives += len(got)  # received and never deleted: a failing consumer
                dead = sqs.receive_message(QueueUrl=urls["dlq"], WaitTimeSeconds=1).get("Messages", [])
                if dead:
                    sqs.delete_message(QueueUrl=urls["dlq"], ReceiptHandle=dead[0]["ReceiptHandle"])
                    return dead[0]["Body"] == "poison" and receives >= 2, {"receives_before_dlq": receives}
                time.sleep(1.1)
            return False, {"receives_before_dlq": receives}

        self.check("sqs_poison_message_moves_to_dlq_after_max_receives", poison_to_dlq)

        def fifo():
            url = sqs.create_queue(QueueName=names["fifo"], Attributes={
                "FifoQueue": "true", "ContentBasedDeduplication": "true"})["QueueUrl"]
            urls["fifo"] = url
            for body in ("order-1", "order-1", "order-2", "order-3"):  # the repeated body is deduplicated
                sqs.send_message(QueueUrl=url, MessageBody=body, MessageGroupId="tenant-a")
            got, deadline = [], time.time() + 15
            while time.time() < deadline and len(got) < 4:
                batch = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1).get("Messages", [])
                for message in batch:
                    got.append(message["Body"])
                    sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
                if not batch and got:
                    break
            return got == ["order-1", "order-2", "order-3"], {"received_in_order": got}

        self.check("sqs_fifo_orders_within_group_and_deduplicates", fifo)

        def delete():
            for url in urls.values():
                sqs.delete_queue(QueueUrl=url)
            time.sleep(1)
            left = [u for u in sqs.list_queues(QueueNamePrefix="c360-").get("QueueUrls", []) if self.suffix in u]
            return not left, {"left": left}

        self.check("sqs_delete_queues_verified", delete)

    # DynamoDB ------------------------------------------------------------------------------------
    def dynamodb(self, ddb):
        table = f"c360-activity-{self.suffix}"
        key = lambda tenant, event: {"tenant_id": {"S": tenant}, "event_id": {"S": event}}  # noqa: E731

        def create():
            ddb.create_table(TableName=table, BillingMode="PAY_PER_REQUEST",
                             AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"}
                                                   for n in ("tenant_id", "event_id", "customer_id")],
                             KeySchema=[{"AttributeName": "tenant_id", "KeyType": "HASH"},
                                        {"AttributeName": "event_id", "KeyType": "RANGE"}],
                             GlobalSecondaryIndexes=[{"IndexName": "by_customer", "KeySchema": [
                                 {"AttributeName": "customer_id", "KeyType": "HASH"}],
                                 "Projection": {"ProjectionType": "ALL"}}])
            ddb.get_waiter("table_exists").wait(TableName=table, WaiterConfig={"Delay": 1, "MaxAttempts": 30})
            status = ddb.describe_table(TableName=table)["Table"]["TableStatus"]
            return status == "ACTIVE", {"table_status": status}

        if not self.check("dynamodb_create_table_with_gsi", create):
            return
        items = [{**key(f"tenant-{i % 3}", f"evt-{i:03}"), "customer_id": {"S": f"c-{i % 5}"},
                  "amount_minor": {"N": str(100 + i)}, "version": {"N": "1"}} for i in range(30)]

        def batch_write():
            for start in range(0, len(items), 25):
                pending = {table: [{"PutRequest": {"Item": item}} for item in items[start:start + 25]]}
                for _ in range(5):
                    pending = ddb.batch_write_item(RequestItems=pending).get("UnprocessedItems") or {}
                    if not pending:
                        break
            count = ddb.scan(TableName=table, Select="COUNT")["Count"]
            return count == 30 and not pending, {"items": count}

        self.check("dynamodb_batch_write_30_items", batch_write)

        def get_and_query():
            item = ddb.get_item(TableName=table, Key=key("tenant-1", "evt-001"), ConsistentRead=True)["Item"]
            query = ddb.query(TableName=table, KeyConditionExpression="tenant_id = :t AND begins_with(event_id, :p)",
                              ExpressionAttributeValues={":t": {"S": "tenant-0"}, ":p": {"S": "evt-"}})
            expected = sum(1 for i in range(30) if i % 3 == 0)
            return item["amount_minor"]["N"] == "101" and query["Count"] == expected, {
                "query_count": query["Count"], "expected": expected}

        self.check("dynamodb_get_item_and_query_by_partition", get_and_query)

        def gsi():
            result = ddb.query(TableName=table, IndexName="by_customer", KeyConditionExpression="customer_id = :c",
                               ExpressionAttributeValues={":c": {"S": "c-2"}})
            expected = sum(1 for i in range(30) if i % 5 == 2)
            return result["Count"] == expected, {"count": result["Count"], "expected": expected}

        self.check("dynamodb_query_global_secondary_index", gsi)

        def conditional_put():
            from botocore.exceptions import ClientError
            try:
                ddb.put_item(TableName=table, Item=items[0], ConditionExpression="attribute_not_exists(event_id)")
            except ClientError as error:
                code = error.response["Error"]["Code"]
                return code == "ConditionalCheckFailedException", {"refused_with": code}
            return False, {"refused_with": None}

        self.check("dynamodb_conditional_put_refuses_duplicate", conditional_put)

        def optimistic_lock():
            from botocore.exceptions import ClientError
            update = dict(TableName=table, Key=key("tenant-2", "evt-002"),
                          UpdateExpression="SET amount_minor = :a, version = version + :one",
                          ConditionExpression="version = :expected",
                          ExpressionAttributeValues={":a": {"N": "999"}, ":one": {"N": "1"}, ":expected": {"N": "1"}},
                          ReturnValues="ALL_NEW")
            first = ddb.update_item(**update)["Attributes"]
            try:
                ddb.update_item(**update)  # same expected version: a stale writer
                stale = "accepted"
            except ClientError as error:
                stale = error.response["Error"]["Code"]
            return first["version"]["N"] == "2" and stale == "ConditionalCheckFailedException", {
                "version_after": first["version"]["N"], "stale_writer": stale}

        self.check("dynamodb_optimistic_locking_rejects_stale_writer", optimistic_lock)

        def transaction():
            from botocore.exceptions import ClientError
            try:
                ddb.transact_write_items(TransactItems=[
                    {"Put": {"TableName": table, "Item": {**key("tenant-9", "evt-new"), "customer_id": {"S": "c-9"},
                                                          "amount_minor": {"N": "1"}, "version": {"N": "1"}}}},
                    {"ConditionCheck": {"TableName": table, "Key": key("tenant-0", "evt-000"),
                                        "ConditionExpression": "version = :v",
                                        "ExpressionAttributeValues": {":v": {"N": "42"}}}}])
                outcome = "committed"
            except ClientError as error:
                outcome = error.response["Error"]["Code"]
            leaked = "Item" in ddb.get_item(TableName=table, Key=key("tenant-9", "evt-new"), ConsistentRead=True)
            return outcome == "TransactionCanceledException" and not leaked, {"outcome": outcome,
                                                                              "partial_write_visible": leaked}

        self.check("dynamodb_transaction_is_all_or_nothing", transaction)

        def delete():
            ddb.delete_table(TableName=table)
            deadline = time.time() + 20
            while time.time() < deadline and table in ddb.list_tables().get("TableNames", []):
                time.sleep(1)
            return table not in ddb.list_tables().get("TableNames", []), {}

        self.check("dynamodb_delete_table_verified", delete)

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
        print(f"[{'PASS' if ok else 'FAIL'}] teardown_verified", flush=True)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(r["status"] in ("PASS", "SKIP") for r in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0, "image": "floci/floci:2.4.0",
                  "scope": "loopback; Floci AWS 2.4.0; SQS and DynamoDB through boto3 with test credentials, null AWS "
                           "config files and a loopback-only request guard",
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, default=str, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest(),
                          "passed": sum(r["status"] == "PASS" for r in self.checks),
                          "skipped": sum(r["status"] == "SKIP" for r in self.checks), "total": len(self.checks)},
                         indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
