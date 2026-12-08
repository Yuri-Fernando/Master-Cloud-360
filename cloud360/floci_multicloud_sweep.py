"""Service sweep on Floci Azure, GCP and OCI: one write-then-read cycle per catalog service (R$ 0).

  py -3.10 -B -m cloud360.floci_multicloud_sweep [--provider azure|gcp|oci]

The AWS sweep (cloud360.floci_sweep_proof) does this for Floci AWS through boto3. This one does it for the three
other emulators already pinned in the lab (floci-az 0.17.0, floci-gcp 0.13.0, floci-oci 0.8.0) over their REST
APIs, with plain HTTP to the loopback origin of the run and no SDK, no credential file and no cloud account.
For every catalog service the emulator documents, it runs the smallest cycle that shows the service works and
records one level:
  DATA_PLANE     the functional effect was observed: data written was read back unchanged, a ciphertext
                 decrypted to the plaintext, a query returned the row, a policy refused the request it must
                 refuse, a gateway routed a call to its backend, a published message reached its subscriber;
  CONTROL_PLANE  only create, read and delete of the resource worked (the emulator keeps state; nothing runs);
  UNSUPPORTED    the emulator answered that it does not implement it, or it needs what this lab withholds
                 (the Docker socket); the reason is kept;
  FAILED         it answered and the cycle broke.
Services are never credited across products: a cycle proves the service it names and nothing else.
Evidence: _private/cloud360/evidence/floci_multicloud/<run_id>.json.
"""

import argparse
import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time
from uuid import uuid4
import warnings

warnings.filterwarnings("ignore", category=FutureWarning, module="google")  # Python 3.10 support notice

from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/floci_multicloud"
EMULATORS = {  # provider: (compose service, loopback port, image, health path)
    "azure": ("floci-azure", 14577, "floci/floci-az:0.17.0", "/_floci/health"),
    "gcp": ("floci-gcp", 14588, "floci/floci-gcp:0.13.0", "/"),
    "oci": ("floci-oci", 14599, "floci/floci-oci:0.8.0", "/_floci/health"),
}
LEVELS = ("DATA_PLANE", "CONTROL_PLANE", "UNSUPPORTED", "FAILED")
DOCKER_HINT = ("docker", "sidecar", "container runtime", "containerstartfailed")


class HttpError(Exception):
    def __init__(self, status, body, path, first):
        super().__init__(f"HTTP {status} on {path}: {body}")
        self.status, self.body, self.first = status, body, first


class EmulatorLimit(Exception):
    """The emulator, as configured for this lab, cannot run this cycle (the reason is kept)."""


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def b64(data):
    return base64.b64encode(data).decode()


def wait(predicate, timeout=20, step=0.5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(step)
    return None


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


class Http:
    """requests session pinned to one loopback port: no proxies, no redirects, fixed origin."""

    def __init__(self, port):
        from requests import Session
        self.session = Session()
        self.session.trust_env = False
        self.session.max_redirects = 0
        self.base = f"http://127.0.0.1:{port}"
        self.calls = 0

    def __call__(self, method, path, ok=(200, 201, 202, 204), **kwargs):
        if not path.startswith("/") or path.startswith("//") or "://" in path:
            raise ValueError("only paths on the loopback origin of this run")
        self.calls += 1
        response = self.session.request(method, self.base + path, timeout=30, allow_redirects=False, **kwargs)
        if response.status_code not in ok:
            raise HttpError(response.status_code, response.text[:300], path.split("?")[0], self.calls == 1)
        return response

    def json(self, method, path, **kwargs):
        response = self(method, path, **kwargs)
        return response.json() if response.content else {}


def local_path(url):
    """Path part of an endpoint URL the emulator hands back, so the call stays on the run's loopback origin."""
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


class Sweep:
    def __init__(self, providers):
        self.run_id = f"cloud360-floci-multicloud-{uuid4().hex[:12]}"
        self.s = uuid4().hex[:8]
        self.providers = providers
        self.services, self.checks, self.facts = {}, [], {}

    def service(self, catalog_id, name, cycle, data_plane, http):
        started = time.perf_counter()
        http.calls = 0
        try:
            facts = cycle(http) or {}
            control_only = facts.pop("_control_only", False)  # the cycle saw only the control plane work
            level, detail = ("DATA_PLANE" if data_plane and not control_only else "CONTROL_PLANE"), facts
        except EmulatorLimit as error:
            level, detail = "UNSUPPORTED", {"error_code": "EMULATOR_LIMIT", "error": str(error)[:300]}
        except HttpError as error:
            text = error.body.lower()
            unsupported = (error.first and error.status in (404, 405, 501)) or error.status == 501 or \
                "not implemented" in text or "not supported" in text or "unsupported" in text
            needs_docker = any(hint in text for hint in DOCKER_HINT)
            level = "UNSUPPORTED" if unsupported or needs_docker else "FAILED"
            detail = {"error_code": "NEEDS_DOCKER" if needs_docker else str(error.status), "error": str(error)[:300]}
        except Exception as error:  # record and continue with the next service
            level, detail = "FAILED", {"error": f"{type(error).__name__}: {str(error)[:300]}"}
        row = {"catalog_id": catalog_id, "service": name, "level": level,
               "ms": round((time.perf_counter() - started) * 1000, 1), **detail}
        self.services[catalog_id] = row
        print(f"[{level}] {catalog_id} ({name}) {detail.get('error', '')[:160]}", flush=True)

    # ------------------------------------------------------------------------------------------- Azure
    def azure(self, http):
        s = self.s
        sub = http.json("GET", "/subscriptions?api-version=2022-12-01")["value"][0]["subscriptionId"]
        rg = f"c360-sweep-{s}"
        arm = f"/subscriptions/{sub}/resourceGroups/{rg}/providers"
        http("PUT", f"/subscriptions/{sub}/resourcegroups/{rg}?api-version=2021-04-01",
             json={"location": "eastus", "tags": {"project": "cloud360", "sweep": s}})
        kv = "/devstoreaccount1-keyvault"
        # Data-plane calls carry a bearer token the emulator's own Entra issued, as a client would.
        tenant = http.json("GET", "/subscriptions?api-version=2022-12-01")["value"][0]["tenantId"]
        issued = http.json("POST", f"/{tenant}/oauth2/v2.0/token", data={
            "grant_type": "client_credentials", "client_id": f"c360-{s}", "client_secret": "not-a-real-secret",
            "scope": "https://vault.azure.net/.default"})["access_token"]
        http.session.headers["Authorization"] = f"Bearer {issued}"

        def key_vault_secrets(h):
            value = f"not-a-real-secret-{s}"
            h("PUT", f"{kv}/secrets/sec-{s}?api-version=7.4", json={"value": value})
            expect(h.json("GET", f"{kv}/secrets/sec-{s}?api-version=7.4")["value"] == value, "secret differs")
            h("PUT", f"{kv}/secrets/sec-{s}?api-version=7.4", json={"value": value + "-v2"})
            versions = h.json("GET", f"{kv}/secrets/sec-{s}/versions?api-version=7.4")["value"]
            h("DELETE", f"{kv}/secrets/sec-{s}?api-version=7.4")
            h("GET", f"{kv}/secrets/sec-{s}?api-version=7.4", ok=(404,))
            return {"round_trip": True, "versions": len(versions), "deleted": True}

        def key_vault_keys(h):
            kid = h.json("POST", f"{kv}/keys/key-{s}/create?api-version=7.4",
                         json={"kty": "RSA", "key_size": 2048})["key"]["kid"]
            path = local_path(kid).replace("/keys/", f"{kv}/keys/", 1) if not local_path(kid).startswith(kv) \
                else local_path(kid)
            plain = base64.urlsafe_b64encode(f"cloud360-{s}".encode()).decode().rstrip("=")
            cipher = h.json("POST", f"{path}/encrypt?api-version=7.4", json={"alg": "RSA-OAEP", "value": plain})["value"]
            expect(cipher != plain, "ciphertext equals plaintext")
            back = h.json("POST", f"{path}/decrypt?api-version=7.4", json={"alg": "RSA-OAEP", "value": cipher})["value"]
            expect(back.rstrip("=") == plain, "decrypt did not return the plaintext")
            h("DELETE", f"{kv}/keys/key-{s}?api-version=7.4")
            return {"encrypt_decrypt": "RSA-OAEP"}

        def cosmos(h):
            base = "/devstoreaccount1-cosmos"
            db = f"db{s}"
            h("POST", f"{base}/dbs", json={"id": db})
            h("POST", f"{base}/dbs/{db}/colls", json={"id": "c", "partitionKey": {"paths": ["/pk"], "kind": "Hash"}})
            doc = {"id": "1", "pk": "a", "value": s}
            h("POST", f"{base}/dbs/{db}/colls/c/docs", json=doc, headers={"x-ms-documentdb-partitionkey": '["a"]'})
            got = h.json("GET", f"{base}/dbs/{db}/colls/c/docs/1", headers={"x-ms-documentdb-partitionkey": '["a"]'})
            expect(got["value"] == s, "document differs")
            rows = h.json("POST", f"{base}/dbs/{db}/colls/c/docs",
                          data=json.dumps({"query": "SELECT * FROM c WHERE c.value = @v",
                                           "parameters": [{"name": "@v", "value": s}]}),
                          headers={"Content-Type": "application/query+json", "x-ms-documentdb-isquery": "true",
                                   "x-ms-documentdb-query-enablecrosspartition": "true"})["Documents"]
            expect(len(rows) == 1 and rows[0]["id"] == "1", "SQL query did not return the document")
            h("DELETE", f"{base}/dbs/{db}")
            return {"document_round_trip": True, "sql_query_rows": len(rows)}

        def atom(kind, body=""):
            return (f"<entry xmlns='http://www.w3.org/2005/Atom'><content type='application/xml'><{kind} "
                    f"xmlns='http://schemas.microsoft.com/netservices/2010/10/servicebus/connect'>{body}</{kind}>"
                    "</content></entry>")

        sb = "/devstoreaccount1-servicebus"
        xml = {"Content-Type": "application/atom+xml"}

        def service_bus_queue(h):
            h("PUT", f"{sb}/q-{s}", data=atom("QueueDescription", "<MaxDeliveryCount>3</MaxDeliveryCount>"),
              headers=xml)
            expect(f"q-{s}" in h("GET", f"{sb}/q-{s}").text, "queue not readable")
            h("DELETE", f"{sb}/q-{s}")
            h("GET", f"{sb}/q-{s}", ok=(404,))
            return {"note": "entity management only; the AMQP data plane needs the Artemis sidecar (Docker)"}

        def service_bus_topics(h):
            h("PUT", f"{sb}/t-{s}", data=atom("TopicDescription"), headers=xml)
            h("PUT", f"{sb}/t-{s}/subscriptions/sub1", data=atom("SubscriptionDescription"), headers=xml)
            expect("sub1" in h("GET", f"{sb}/t-{s}/subscriptions/sub1").text, "subscription not readable")
            h("DELETE", f"{sb}/t-{s}")
            return {"note": "topic and subscription management only; AMQP data plane needs Docker"}

        def resource_graph(h):
            rows = h.json("POST", f"/subscriptions/{sub}/providers/Microsoft.ResourceGraph/resources"
                                  "?api-version=2021-03-01",
                          json={"subscriptions": [sub],
                                "query": f"resourcecontainers | where name == '{rg}' | project name, tags"})["data"]
            rows = rows if isinstance(rows, list) else rows.get("rows", [])
            expect(rows and (rows[0].get("tags") or {}).get("sweep") == s, "KQL query did not find the group")
            return {"kql_rows": len(rows), "found_by_tag": True}

        def azure_policy(h):
            definition = f"/subscriptions/{sub}/providers/Microsoft.Authorization/policyDefinitions/c360-loc-{s}"
            rule = {"if": {"field": "location", "notEquals": "eastus"}, "then": {"effect": "deny"}}
            h("PUT", f"{definition}?api-version=2021-06-01",
              json={"properties": {"policyType": "Custom", "mode": "All", "policyRule": rule}})
            assignment = f"/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.Authorization/" \
                         f"policyAssignments/c360-loc-{s}"
            h("PUT", f"{assignment}?api-version=2021-06-01", json={"properties": {"policyDefinitionId": definition}})
            net = f"{arm}/Microsoft.Network/virtualNetworks"
            body = {"properties": {"addressSpace": {"addressPrefixes": ["10.70.0.0/16"]}}}
            refused = h("PUT", f"{net}/west-{s}?api-version=2023-09-01", json={"location": "westus", **body},
                        ok=(403, 400, 409))
            expect("RequestDisallowedByPolicy" in refused.text, "deny policy did not refuse the westus network")
            h("PUT", f"{net}/east-{s}?api-version=2023-09-01", json={"location": "eastus", **body})
            h("DELETE", f"{net}/east-{s}?api-version=2023-09-01")
            h("DELETE", f"{assignment}?api-version=2021-06-01")
            h("DELETE", f"{definition}?api-version=2021-06-01")
            return {"deny_enforced": "RequestDisallowedByPolicy", "allowed_location_created": True}

        def management_groups(h):
            path = f"/providers/Microsoft.Management/managementGroups/c360-{s}?api-version=2021-04-01"
            h("PUT", path, json={"properties": {"displayName": f"Cloud 360 {s}"}})
            got = wait(lambda: h("GET", path, ok=(200, 404)).json().get("properties", {}).get("displayName"), 10)
            expect(got == f"Cloud 360 {s}", "management group not readable")
            h("DELETE", path)
            return {}

        def entra_rbac(h):
            tenant = h.json("GET", "/subscriptions?api-version=2022-12-01")["value"][0]["tenantId"]
            token = h.json("POST", f"/{tenant}/oauth2/v2.0/token",
                           data={"grant_type": "client_credentials", "client_id": f"c360-{s}",
                                 "client_secret": "not-a-real-secret",
                                 "scope": "https://management.azure.com/.default"})["access_token"]
            config = h.json("GET", f"/{tenant}/v2.0/.well-known/openid-configuration")
            jwks = h.json("GET", local_path(config["jwks_uri"]))
            import jwt
            header = jwt.get_unverified_header(token)
            key = next(k for k in jwks["keys"] if k.get("kid") == header.get("kid"))
            claims = jwt.decode(token, jwt.PyJWK(key).key, algorithms=["RS256"], options={"verify_aud": False})
            expect(claims.get("tid") == tenant, "token tenant differs")
            scope = f"/subscriptions/{sub}/resourceGroups/{rg}"
            reader = h.json("GET", f"{scope}/providers/Microsoft.Authorization/roleDefinitions?api-version=2022-04-01"
                                   "&$filter=roleName eq 'Reader'")["value"][0]["id"]
            name = str(uuid4())
            path = f"{scope}/providers/Microsoft.Authorization/roleAssignments/{name}?api-version=2022-04-01"
            h("PUT", path, json={"properties": {"roleDefinitionId": reader, "principalId": str(uuid4())}})
            expect(h.json("GET", path)["properties"]["roleDefinitionId"] == reader, "role assignment differs")
            h("DELETE", path)
            return {"token_rs256_verified_with_jwks": True, "rbac": "assignment stored, not enforced"}

        def api_management(h):
            svc = f"c360apim{s}"
            base = f"{arm}/Microsoft.ApiManagement/service/{svc}"
            h("PUT", f"{base}?api-version=2022-08-01",
              json={"location": "eastus", "sku": {"name": "Developer", "capacity": 1},
                    "properties": {"publisherEmail": "lab@example.invalid", "publisherName": "Cloud 360"}})
            h("PUT", f"{base}/apis/echo?api-version=2022-08-01",
              json={"properties": {"path": "echo", "displayName": "echo", "protocols": ["http"],
                                   "serviceUrl": "http://localhost:4577/devstoreaccount1-appconfig",
                                   "subscriptionRequired": False}})
            h("PUT", f"{base}/apis/echo/operations/kv?api-version=2022-08-01",
              json={"properties": {"method": "GET", "urlTemplate": "/kv", "displayName": "kv"}})
            direct = h.json("GET", "/devstoreaccount1-appconfig/kv?api-version=1.0")
            routed = h.json("GET", f"/devstoreaccount1-apim/{svc}/echo/kv?api-version=1.0")
            expect(routed == direct, "gateway response differs from the backend")
            h("DELETE", f"{base}?api-version=2022-08-01")
            return {"gateway_routed_to_backend": True}

        def ai_search(h):
            name = f"c360srch{s}"
            h("PUT", f"{arm}/Microsoft.Search/searchServices/{name}?api-version=2023-11-01",
              json={"location": "eastus", "sku": {"name": "basic"}})
            data = f"/{name}-search/indexes"
            h("PUT", f"{data}/idx?api-version=2023-11-01",
              json={"name": "idx", "fields": [{"name": "id", "type": "Edm.String", "key": True},
                                              {"name": "text", "type": "Edm.String", "searchable": True}]})
            h("POST", f"{data}/idx/docs/index?api-version=2023-11-01",
              json={"value": [{"@search.action": "upload", "id": "1", "text": f"cloud360 {s}"}]})
            got = h.json("GET", f"{data}/idx/docs/1?api-version=2023-11-01")
            expect(got.get("text") == f"cloud360 {s}", "document lookup differs")
            count = h("GET", f"{data}/idx/docs/$count?api-version=2023-11-01").text.strip().lstrip("﻿")
            expect(count == "1", f"document count {count}")
            h("DELETE", f"{arm}/Microsoft.Search/searchServices/{name}?api-version=2023-11-01")
            return {"document_upload_lookup_count": True, "note": "no search queries in this emulator version"}

        def log_analytics(h):
            ws = f"{arm}/Microsoft.OperationalInsights/workspaces/c360-{s}"
            customer = h.json("PUT", f"{ws}?api-version=2022-10-01", json={"location": "eastus"})["properties"][
                "customerId"]
            dcr = h.json("PUT", f"{arm}/Microsoft.Insights/dataCollectionRules/c360-{s}?api-version=2023-03-11", json={
                "location": "eastus", "properties": {
                    "streamDeclarations": {"Custom-C360_CL": {"columns": [
                        {"name": "TimeGenerated", "type": "datetime"}, {"name": "msg", "type": "string"}]}},
                    "destinations": {"logAnalytics": [{"name": "la", "workspaceResourceId": ws.split("?")[0]}]},
                    "dataFlows": [{"streams": ["Custom-C360_CL"], "destinations": ["la"],
                                   "outputStream": "Custom-C360_CL"}]}})
            immutable = dcr["properties"]["immutableId"]
            h("POST", f"/dataCollectionRules/{immutable}/streams/Custom-C360_CL?api-version=2023-01-01",
              json=[{"TimeGenerated": utc(), "msg": f"line-{s}"}])
            query = f"C360_CL | where msg == 'line-{s}' | project msg"
            result = wait(lambda: h.json("POST", f"/v1/workspaces/{customer}/query",
                                         json={"query": query, "timespan": "PT1H"})["tables"][0]["rows"], 15)
            expect(result and result[0][0] == f"line-{s}", "ingested line not returned by the KQL query")
            h("DELETE", f"{ws}?api-version=2022-10-01")
            return {"logs_ingestion_then_kql": True}

        def arm_deployment(h):
            template = {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
                        "contentVersion": "1.0.0.0", "resources": [{
                            "type": "Microsoft.Network/virtualNetworks", "apiVersion": "2023-09-01",
                            "name": f"arm-{s}", "location": "eastus",
                            "properties": {"addressSpace": {"addressPrefixes": ["10.71.0.0/16"]}}}]}
            deployment = f"/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.Resources/deployments/d-{s}"
            h("PUT", f"{deployment}?api-version=2021-04-01",
              json={"properties": {"mode": "Incremental", "template": template}})
            state = wait(lambda: (lambda st: st if st not in ("Accepted", "Running", "Created") else None)(
                h.json("GET", f"{deployment}?api-version=2021-04-01")["properties"]["provisioningState"]), 30)
            expect(state == "Succeeded", f"deployment {state}")
            net = h.json("GET", f"{arm}/Microsoft.Network/virtualNetworks/arm-{s}?api-version=2023-09-01")
            expect(net["name"] == f"arm-{s}", "deployment did not create the network")
            h("DELETE", f"{arm}/Microsoft.Network/virtualNetworks/arm-{s}?api-version=2023-09-01")
            return {"template_created_resource": "Microsoft.Network/virtualNetworks"}

        def arm_crud(provider_path, api, body, extra=None):
            def cycle(h):
                path = f"{arm}/{provider_path}?api-version={api}"
                h("PUT", path, json=body)
                got = wait(lambda: h("GET", path, ok=(200, 404)).json().get("name"), 15)
                expect(got, "resource not readable")
                facts = extra(h, path) if extra else {}
                h("DELETE", path, ok=(200, 202, 204))
                return facts
            return cycle

        net_body = {"location": "eastus", "properties": {
            "addressSpace": {"addressPrefixes": ["10.72.0.0/16"]},
            "subnets": [{"name": "app", "properties": {"addressPrefix": "10.72.1.0/24"}}]}}

        def vnet_extra(h, path):
            subnets = h.json("GET", path.replace("?", "/subnets?"))["value"]
            expect([x for x in subnets if x["name"] == "app"], "subnet not listed under the network")
            return {"subnets": len(subnets)}

        def private_endpoint(h):
            vnet = f"{arm}/Microsoft.Network/virtualNetworks/pe-{s}?api-version=2023-09-01"
            h("PUT", vnet, json=net_body)
            subnet = h.json("GET", vnet)["properties"]["subnets"][0]["id"]
            path = f"{arm}/Microsoft.Network/privateEndpoints/pe-{s}?api-version=2023-09-01"
            target = f"/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.KeyVault/vaults/kv{s}"
            h("PUT", path, json={"location": "eastus", "properties": {"subnet": {"id": subnet},
                                 "privateLinkServiceConnections": [{"name": "kv", "properties": {
                                     "privateLinkServiceId": target, "groupIds": ["vault"]}}]}})
            got = h.json("GET", path)
            expect(got["properties"]["subnet"]["id"] == subnet, "endpoint subnet differs")
            h("DELETE", path)
            h("DELETE", vnet)
            return {}

        def private_dns(h):
            zone = f"{arm}/Microsoft.Network/privateDnsZones/sweep-{s}.internal"
            h("PUT", f"{zone}?api-version=2020-06-01", json={"location": "global"})
            record = f"{zone}/A/api?api-version=2020-06-01"
            h("PUT", record, json={"properties": {"ttl": 60, "aRecords": [{"ipv4Address": "10.72.1.10"}]}})
            got = h.json("GET", record)["properties"]["aRecords"][0]["ipv4Address"]
            expect(got == "10.72.1.10", "record differs")
            h("DELETE", record)
            h("DELETE", f"{zone}?api-version=2020-06-01")
            return {"record_round_trip": True, "zone_type": "private DNS zone"}

        def vm_extra(h, path):
            h("POST", path.replace("?", "/powerOff?"), ok=(200, 202))
            view = h.json("GET", path.replace("?", "/instanceView?"))
            states = [x.get("code") for x in view.get("statuses", [])]
            expect(any("PowerState/stopped" in str(c) for c in states), f"power state {states}")
            return {"power_state_after_poweroff": "stopped"}

        def keys_extra(h, path):
            keys = h.json("POST", path.replace("?", "/listKeys?"))
            expect(keys, "listKeys returned nothing")
            return {"list_keys": True}

        def acr_extra(h, path):
            creds = h.json("POST", path.replace("?", "/listCredentials?"))
            expect(creds.get("username"), "listCredentials returned no user")
            return {"list_credentials": True}

        def event_grid(h):
            topic = f"{arm}/Microsoft.EventGrid/topics/eg-{s}?api-version=2022-06-15"
            row = h.json("PUT", topic, json={"location": "eastus"})
            keys = h.json("POST", topic.replace("?", "/listKeys?"))
            expect(keys.get("key1") and keys.get("key2"), "listKeys returned no keys")
            regenerated = h.json("POST", topic.replace("?", "/regenerateKey?"), json={"keyName": "key1"})
            expect(regenerated.get("key1") != keys["key1"], "key1 not regenerated")
            expect(h.json("GET", topic)["name"] == f"eg-{s}", "topic not readable")
            h("DELETE", topic)
            return {"topic_keys_and_rotation": True, "endpoint_published": bool(row.get("properties", {}).get(
                "endpoint")), "note": "webhook delivery needs a subscriber endpoint the container can reach; "
                                      "not exercised"}

        cycles = [
            ("azure.event-routing", "Event Grid", event_grid, False),
            ("azure.secrets-manager", "Key Vault (secrets)", key_vault_secrets, True),
            ("azure.encryption-keys", "Key Vault Keys", key_vault_keys, True),
            ("azure.document-nosql", "Cosmos DB (NoSQL)", cosmos, True),
            ("azure.queue", "Service Bus (queues)", service_bus_queue, False),
            ("azure.publish-subscribe", "Service Bus Topics", service_bus_topics, False),
            ("azure.asset-inventory", "Azure Resource Graph", resource_graph, True),
            ("azure.configuration-policy", "Azure Policy", azure_policy, True),
            ("azure.resource-management", "Management Groups", management_groups, False),
            ("azure.identity-and-access", "Microsoft Entra ID + Azure RBAC", entra_rbac, True),
            ("azure.managed-api", "API Management", api_management, True),
            ("azure.search-engine", "Azure AI Search", ai_search, True),
            ("azure.logging", "Azure Monitor Logs (Log Analytics)", log_analytics, True),
            ("azure.infrastructure-as-code", "ARM template deployment", arm_deployment, True),
            ("azure.virtual-private-network", "Virtual Network",
             arm_crud(f"Microsoft.Network/virtualNetworks/vnet-{s}", "2023-09-01", net_body, vnet_extra), False),
            ("azure.private-networking-endpoint", "Private Endpoint", private_endpoint, False),
            ("azure.dns", "Azure DNS (private zone)", private_dns, False),
            ("azure.virtual-machine", "Virtual Machines (mocked)",
             arm_crud(f"Microsoft.Compute/virtualMachines/vm-{s}", "2023-09-01",
                      {"location": "eastus", "properties": {"hardwareProfile": {"vmSize": "Standard_B1s"}}},
                      vm_extra), False),
            ("azure.in-memory-cache", "Azure Cache for Redis (mocked)",
             arm_crud(f"Microsoft.Cache/redis/redis{s}", "2023-08-01",
                      {"location": "eastus", "properties": {"sku": {"name": "Basic", "family": "C", "capacity": 0}}},
                      keys_extra), False),
            ("azure.container-registry", "Azure Container Registry",
             arm_crud(f"Microsoft.ContainerRegistry/registries/acr{s}", "2023-07-01",
                      {"location": "eastus", "sku": {"name": "Basic"}, "properties": {"adminUserEnabled": True}},
                      acr_extra), False),
            ("azure.container-runtime", "Container Apps",
             arm_crud(f"Microsoft.App/managedEnvironments/env-{s}", "2023-05-01",
                      {"location": "eastus", "properties": {}}), False),
            ("azure.managed-container-jobs", "Container Apps Jobs",
             arm_crud(f"Microsoft.App/jobs/job-{s}", "2023-05-01",
                      {"location": "eastus", "properties": {"configuration": {"triggerType": "Manual",
                                                                               "replicaTimeout": 60},
                                                            "template": {"containers": [
                                                                {"name": "c", "image": "busybox"}]}}}), False),
            ("azure.relational-mysql", "Azure Database for MySQL (mocked)",
             arm_crud(f"Microsoft.DBforMySQL/flexibleServers/mysql{s}", "2023-06-30",
                      {"location": "eastus", "sku": {"name": "Standard_B1ms", "tier": "Burstable"},
                       "properties": {"administratorLogin": "c360", "administratorLoginPassword": f"Lab-{s}-not-real",
                                      "version": "8.0.21"}}), False),
            ("azure.iot-message-ingestion", "Azure IoT Hub (management plane)",
             arm_crud(f"Microsoft.Devices/IotHubs/iot{s}", "2023-06-30",
                      {"location": "eastus", "sku": {"name": "F1", "capacity": 1}}), False),
        ]
        try:
            for catalog_id, name, cycle, data_plane in cycles:
                self.service(catalog_id, name, cycle, data_plane, http)
        finally:
            http("DELETE", f"/subscriptions/{sub}/resourcegroups/{rg}?api-version=2021-04-01", ok=(200, 202, 204, 404))

    # --------------------------------------------------------------------------------------------- GCP
    def gcp(self, http):
        s, p = self.s, "floci-local"
        loc = f"projects/{p}/locations/us-central1"

        def secret_manager(h):
            h("POST", f"/v1/projects/{p}/secrets?secretId=sec-{s}", json={"replication": {"automatic": {}}})
            value = f"not-a-real-secret-{s}".encode()
            h("POST", f"/v1/projects/{p}/secrets/sec-{s}:addVersion", json={"payload": {"data": b64(value)}})
            got = h.json("GET", f"/v1/projects/{p}/secrets/sec-{s}/versions/latest:access")["payload"]["data"]
            expect(base64.b64decode(got) == value, "secret payload differs")
            h("DELETE", f"/v1/projects/{p}/secrets/sec-{s}")
            return {"round_trip": True}

        def cloud_kms(h):
            ring = f"/v1/projects/{p}/locations/global/keyRings"
            h("POST", f"{ring}?keyRingId=ring-{s}", json={})
            key = f"{ring}/ring-{s}/cryptoKeys"
            h("POST", f"{key}?cryptoKeyId=k", json={"purpose": "ENCRYPT_DECRYPT"})
            plain = f"cloud360-{s}".encode()
            cipher = h.json("POST", f"{key}/k:encrypt", json={"plaintext": b64(plain)})["ciphertext"]
            expect(base64.b64decode(cipher) != plain, "ciphertext equals plaintext")
            back = h.json("POST", f"{key}/k:decrypt", json={"ciphertext": cipher})["plaintext"]
            expect(base64.b64decode(back) == plain, "decrypt did not return the plaintext")
            return {"encrypt_decrypt": True, "note": "Cloud KMS keys are never deleted, only versions destroyed"}

        def grpc_channel():
            import grpc
            return grpc.insecure_channel(f"127.0.0.1:{EMULATORS['gcp'][1]}")  # loopback origin of this run

        def firestore(h):  # gRPC only in floci-gcp: the official client on an insecure loopback channel
            from google.auth.credentials import AnonymousCredentials
            from google.cloud import firestore as fs
            from google.cloud.firestore_v1.services.firestore.transports import FirestoreGrpcTransport
            from google.cloud.firestore_v1.services.firestore import FirestoreClient
            client = fs.Client(project=p, credentials=AnonymousCredentials())
            client._firestore_api_internal = FirestoreClient(transport=FirestoreGrpcTransport(channel=grpc_channel()))
            ref = client.collection("c360").document(f"d-{s}")
            ref.set({"value": s, "n": 1})
            expect(ref.get().to_dict() == {"value": s, "n": 1}, "document differs")
            ref.update({"n": 2})
            found = [d.id for d in client.collection("c360").where(filter=fs.FieldFilter("value", "==", s)).stream()]
            expect(found == [f"d-{s}"], f"query returned {found}")
            expect(ref.get().to_dict()["n"] == 2, "update not read back")
            ref.delete()
            expect(not ref.get().exists, "document still exists")
            return {"document_round_trip": True, "update": True, "query_rows": len(found), "transport": "gRPC"}

        def pubsub_pair(h, topic, subscription):
            h("PUT", f"/v1/projects/{p}/topics/{topic}", json={})
            h("PUT", f"/v1/projects/{p}/subscriptions/{subscription}",
              json={"topic": f"projects/{p}/topics/{topic}"})

        def pull(h, subscription, needle, timeout=20):
            def once():
                got = h.json("POST", f"/v1/projects/{p}/subscriptions/{subscription}:pull",
                             json={"maxMessages": 10}).get("receivedMessages", [])
                return [m for m in got if needle in base64.b64decode(m["message"].get("data", "")).decode(
                    "utf-8", "replace")]
            return wait(once, timeout)

        def cloud_scheduler(h):
            pubsub_pair(h, f"sched-{s}", f"sched-sub-{s}")
            job = f"/v1/{loc}/jobs"
            h("POST", job, json={"name": f"{loc}/jobs/j-{s}", "schedule": "0 0 1 1 *", "timeZone": "UTC",
                                 "pubsubTarget": {"topicName": f"projects/{p}/topics/sched-{s}",
                                                  "data": b64(f"tick-{s}".encode())}})
            expect(h.json("GET", f"{job}/j-{s}")["schedule"] == "0 0 1 1 *", "job differs")
            h("POST", f"{job}/j-{s}:run", json={})
            delivered = pull(h, f"sched-sub-{s}", f"tick-{s}")
            expect(delivered, "forced run did not publish to Pub/Sub")
            h("DELETE", f"{job}/j-{s}")
            h("DELETE", f"/v1/projects/{p}/subscriptions/sched-sub-{s}")
            h("DELETE", f"/v1/projects/{p}/topics/sched-{s}")
            return {"forced_run_published_to_pubsub": True}

        def cloud_tasks(h):  # gRPC only in floci-gcp
            from google.cloud import tasks_v2
            from google.cloud.tasks_v2.services.cloud_tasks.transports import CloudTasksGrpcTransport
            client = tasks_v2.CloudTasksClient(transport=CloudTasksGrpcTransport(channel=grpc_channel()))
            parent = f"projects/{p}/locations/us-central1"
            queue = client.create_queue(parent=parent, queue={"name": f"{parent}/queues/q-{s}"}).name
            # The task targets the emulator's own Secret Manager: if it is dispatched, a version appears.
            h("POST", f"/v1/projects/{p}/secrets?secretId=task-{s}", json={"replication": {"automatic": {}}})
            body = json.dumps({"payload": {"data": b64(f"dispatched-{s}".encode())}}).encode()
            task = client.create_task(parent=queue, task={"http_request": {
                "http_method": tasks_v2.HttpMethod.POST, "body": body, "headers": {"Content-Type": "application/json"},
                "url": f"http://localhost:4588/v1/projects/{p}/secrets/task-{s}:addVersion"}})
            stored = client.get_task(request={"name": task.name, "response_view": tasks_v2.Task.View.FULL})
            expect(stored.http_request.body == body, "task body differs")

            def dispatched():
                r = h("GET", f"/v1/projects/{p}/secrets/task-{s}/versions/latest:access", ok=(200, 404))
                return r.status_code == 200 and base64.b64decode(r.json()["payload"]["data"]) == f"dispatched-{s}".encode()
            ran = wait(dispatched, 20)
            h("DELETE", f"/v1/projects/{p}/secrets/task-{s}")
            client.delete_queue(name=queue)
            facts = {"task_round_trip": True, "dispatched_http_target": bool(ran), "transport": "gRPC",
                     "note": "floci-gcp stores tasks and counts RunTask without an HTTP dispatch "
                             "(CloudTasksService.runTask in the upstream source)"}
            if not ran:
                facts["_control_only"] = True
            return facts

        def cloud_iam(h):
            account = h.json("POST", f"/v1/projects/{p}/serviceAccounts",
                             json={"accountId": f"c360-{s}", "serviceAccount": {"displayName": "c360"}})
            email = account["email"]
            resource = f"/v1/projects/{p}/serviceAccounts/{email}"
            policy = {"bindings": [{"role": "roles/iam.serviceAccountUser",
                                    "members": [f"serviceAccount:{email}"]}]}
            h("POST", f"{resource}:setIamPolicy", json={"policy": policy})
            got = h.json("POST", f"{resource}:getIamPolicy", json={})
            expect(any(b["role"] == "roles/iam.serviceAccountUser" for b in got.get("bindings", [])),
                   "binding not read back")
            h("DELETE", resource)
            return {"policy_binding_round_trip": True, "note": "stored, not enforced"}

        def identity_platform(h):
            email, password = f"c360-{s}@example.invalid", f"Lab-{s}-pass"
            base = "/identitytoolkit.googleapis.com/v1"
            up = h.json("POST", f"{base}/accounts:signUp?key=fake",
                        json={"email": email, "password": password, "returnSecureToken": True})
            expect(up.get("idToken"), "sign-up returned no token")
            signed = h.json("POST", f"{base}/accounts:signInWithPassword?key=fake",
                            json={"email": email, "password": password, "returnSecureToken": True})
            h("POST", f"{base}/accounts:signInWithPassword?key=fake",
              json={"email": email, "password": "wrong", "returnSecureToken": True}, ok=(400,))
            looked = h.json("POST", f"{base}/accounts:lookup?key=fake", json={"idToken": signed["idToken"]})
            expect(looked["users"][0]["email"] == email, "lookup differs")
            h("POST", f"{base}/accounts:delete?key=fake", json={"idToken": signed["idToken"]})
            return {"sign_up_sign_in_lookup": True, "wrong_password_refused": True}

        def cloud_logging(h):
            log = f"projects/{p}/logs/c360-{s}"
            h("POST", "/v2/entries:write", json={"entries": [{"logName": log, "resource": {"type": "global"},
                                                               "textPayload": f"line-{s}"}]})
            entries = wait(lambda: h.json("POST", "/v2/entries:list", json={
                "resourceNames": [f"projects/{p}"], "filter": f'logName="{log}"'}).get("entries"), 15)
            expect(entries and entries[0].get("textPayload") == f"line-{s}", "entry not listed")
            h("DELETE", f"/v2/{log.replace('/', '%2F', 0)}", ok=(200, 204, 404))
            return {"write_then_list": True}

        def cloud_monitoring(h):
            metric = f"custom.googleapis.com/c360_{s}"
            now = utc().replace("+00:00", "Z")
            h("POST", f"/v3/projects/{p}/timeSeries", json={"timeSeries": [{
                "metric": {"type": metric}, "resource": {"type": "global", "labels": {"project_id": p}},
                "points": [{"interval": {"endTime": now}, "value": {"doubleValue": 7.0}}]}]})
            series = wait(lambda: h.json("GET", f"/v3/projects/{p}/timeSeries", params={
                "filter": f'metric.type="{metric}"', "interval.startTime": "2000-01-01T00:00:00Z",
                "interval.endTime": "2099-01-01T00:00:00Z"}).get("timeSeries"), 15)
            expect(series and series[0]["points"][0]["value"]["doubleValue"] == 7.0, "point not read back")
            return {"write_then_read_point": 7.0}

        def bigquery(h):
            base = f"/bigquery/v2/projects/{p}"
            ds = f"c360_{s}"
            h("POST", f"{base}/datasets", json={"datasetReference": {"projectId": p, "datasetId": ds}})
            h("POST", f"{base}/datasets/{ds}/tables", json={
                "tableReference": {"projectId": p, "datasetId": ds, "tableId": "activity"},
                "schema": {"fields": [{"name": "customer_id", "type": "STRING"}, {"name": "amount", "type": "INT64"}]}})
            h("POST", f"{base}/datasets/{ds}/tables/activity/insertAll", json={"rows": [
                {"json": {"customer_id": "a", "amount": 3}}, {"json": {"customer_id": "a", "amount": 4}}]})
            rows = wait(lambda: h.json("GET", f"{base}/datasets/{ds}/tables/activity/data").get("rows"), 15)
            values = sorted(int(r["f"][1]["v"]) for r in rows or [])
            expect(values == [3, 4], f"rows read back {values}")
            h("POST", f"{base}/queries", json={"query": f"SELECT 1 FROM `{p}.{ds}.activity`", "useLegacySql": False},
              ok=(500,))  # SQL runs on a DuckDB container the emulator starts through the Docker socket
            h("DELETE", f"{base}/datasets/{ds}?deleteContents=true")
            return {"insert_all_then_tabledata_list": [3, 4],
                    "note": "SQL queries need the DuckDB container (Docker socket withheld): not exercised"}

        def crud(create, path, body, read=None):
            def cycle(h):
                h("POST", create, json=body)
                got = wait(lambda: h("GET", path, ok=(200, 404)).json().get("name"), 15)
                expect(got, "resource not readable")
                facts = read(h) if read else {}
                h("DELETE", path, ok=(200, 202, 204))
                return facts
            return cycle

        compute = f"/compute/v1/projects/{p}"

        def eventarc(h):
            pubsub_pair(h, f"ev-{s}", f"ev-sub-{s}")
            path = f"/v1/{loc}/triggers/t-{s}"
            h("POST", f"/v1/{loc}/triggers?triggerId=t-{s}", json={
                "eventFilters": [{"attribute": "type", "value": "google.cloud.pubsub.topic.v1.messagePublished"}],
                "transport": {"pubsub": {"topic": f"projects/{p}/topics/ev-{s}"}},
                "destination": {"cloudRun": {"service": "none", "region": "us-central1"}}})
            got = wait(lambda: h("GET", path, ok=(200, 404)).json().get("name"), 15)
            expect(got, "trigger not readable")
            h("DELETE", path, ok=(200, 202, 204))
            h("DELETE", f"/v1/projects/{p}/subscriptions/ev-sub-{s}")
            h("DELETE", f"/v1/projects/{p}/topics/ev-{s}")
            return {"note": "trigger management only; delivery needs a Cloud Run container (Docker)"}

        def ready(h, path, timeout=30):
            return wait(lambda: (lambda r: r if r.get("status") in ("READY", "RUNNING", "DONE") else None)(
                h("GET", path, ok=(200, 404)).json()), timeout)

        def compute_vm(h):
            h("POST", f"{compute}/global/networks", json={"name": f"vmnet-{s}", "autoCreateSubnetworks": False})
            ready(h, f"{compute}/global/networks/vmnet-{s}") or wait(
                lambda: h("GET", f"{compute}/global/networks/vmnet-{s}", ok=(200, 404)).status_code == 200, 15)
            subnet = f"{compute}/regions/us-central1/subnetworks"
            h("POST", subnet, json={"name": f"vmsub-{s}", "network": f"projects/{p}/global/networks/vmnet-{s}",
                                    "ipCidrRange": "10.74.1.0/24"})
            wait(lambda: h("GET", f"{subnet}/vmsub-{s}", ok=(200, 404)).status_code == 200, 15)
            vm = f"{compute}/zones/us-central1-a/instances"
            h("POST", vm, json={"name": f"vm-{s}", "machineType": "zones/us-central1-a/machineTypes/e2-micro",
                                "disks": [{"boot": True, "autoDelete": True, "initializeParams": {
                                    "sourceImage": "projects/debian-cloud/global/images/family/debian-12"}}],
                                "networkInterfaces": [{"subnetwork": f"projects/{p}/regions/us-central1/"
                                                                     f"subnetworks/vmsub-{s}"}]})
            got = ready(h, f"{vm}/vm-{s}")
            expect(got, "instance not running")
            h("POST", f"{vm}/vm-{s}/stop", json={})
            stopped = wait(lambda: h.json("GET", f"{vm}/vm-{s}").get("status") in ("TERMINATED", "STOPPED"), 20)
            expect(stopped, "stop did not change the status")
            h("DELETE", f"{vm}/vm-{s}")
            wait(lambda: h("GET", f"{vm}/vm-{s}", ok=(200, 404)).status_code == 404, 20)
            h("DELETE", f"{subnet}/vmsub-{s}")
            wait(lambda: h("GET", f"{subnet}/vmsub-{s}", ok=(200, 404)).status_code == 404, 20)
            h("DELETE", f"{compute}/global/networks/vmnet-{s}")
            return {"status_after_stop": "TERMINATED"}

        def persistent_disk(h):
            path = f"{compute}/zones/us-central1-a/disks"
            h("POST", path, json={"name": f"d-{s}", "sizeGb": "10"})
            expect(ready(h, f"{path}/d-{s}"), "disk not ready")
            h("POST", f"{path}/d-{s}/resize", json={"sizeGb": "20"})
            grown = wait(lambda: (lambda d: d.get("status") == "READY" and str(d.get("sizeGb")) == "20")(
                h.json("GET", f"{path}/d-{s}")), 20)
            expect(grown, "resize not read back")
            h("DELETE", f"{path}/d-{s}")
            return {"resize_read_back": "20 GB"}

        def budgets(h):
            accounts = h.json("GET", "/v1/billingAccounts").get("billingAccounts", [])
            expect(accounts, "no billing account")
            account = accounts[0]["name"]
            route = h("GET", f"/v1/{account}/budgets", ok=(200, 404))
            if route.status_code == 404:
                raise EmulatorLimit("billing accounts answer, but the budgets route is absent in floci-gcp 0.13.0")
            budget = h.json("POST", f"/v1/{account}/budgets", json={
                "displayName": f"c360-{s}", "amount": {"specifiedAmount": {"currencyCode": "BRL", "units": "1"}},
                "thresholdRules": [{"thresholdPercent": 0.5}, {"thresholdPercent": 1.0}]})
            got = h.json("GET", f"/v1/{budget['name']}")
            expect(got["amount"]["specifiedAmount"]["units"] == "1" and len(got["thresholdRules"]) == 2,
                   "budget differs")
            h("DELETE", f"/v1/{budget['name']}")
            return {"note": "budget and thresholds stored; no spend data to alert on"}

        cycles = [
            ("gcp.secrets-manager", "Secret Manager", secret_manager, True),
            ("gcp.encryption-keys", "Cloud KMS", cloud_kms, True),
            ("gcp.document-nosql", "Firestore", firestore, True),
            ("gcp.scheduler", "Cloud Scheduler", cloud_scheduler, True),
            ("gcp.queue", "Cloud Tasks", cloud_tasks, True),
            ("gcp.identity-and-access", "Cloud IAM", cloud_iam, False),
            ("gcp.application-identity", "Identity Platform (Firebase Auth)", identity_platform, True),
            ("gcp.logging", "Cloud Logging", cloud_logging, True),
            ("gcp.metrics", "Cloud Monitoring", cloud_monitoring, True),
            ("gcp.warehouse", "BigQuery", bigquery, True),
            ("gcp.event-routing", "Eventarc", eventarc, False),
            ("gcp.virtual-private-network", "VPC",
             crud(f"{compute}/global/networks", f"{compute}/global/networks/vpc-{s}",
                  {"name": f"vpc-{s}", "autoCreateSubnetworks": False}), False),
            ("gcp.virtual-machine", "Compute Engine (mocked control plane)", compute_vm, False),
            ("gcp.block-storage", "Persistent Disk", persistent_disk, False),
            ("gcp.budgets", "Cloud Billing Budgets", budgets, False),
            ("gcp.managed-container-jobs", "Cloud Run Jobs",
             crud(f"/v2/{loc}/jobs?jobId=job-{s}", f"/v2/{loc}/jobs/job-{s}",
                  {"template": {"template": {"containers": [{"image": "busybox"}]}}}), False),
            ("gcp.serverless-function", "Cloud Run functions (control plane)",
             crud(f"/v2/{loc}/functions?functionId=fn-{s}", f"/v2/{loc}/functions/fn-{s}",
                  {"buildConfig": {"runtime": "python312", "entryPoint": "main"}}), False),
            ("gcp.relational-mysql", "Cloud SQL for MySQL",
             crud(f"/v1/projects/{p}/instances", f"/v1/projects/{p}/instances/mysql-{s}",
                  {"name": f"mysql-{s}", "databaseVersion": "MYSQL_8_0", "region": "us-central1",
                   "settings": {"tier": "db-f1-micro"}}), False),
        ]
        for catalog_id, name, cycle, data_plane in cycles:
            self.service(catalog_id, name, cycle, data_plane, http)

    # --------------------------------------------------------------------------------------------- OCI
    def oci(self, http):
        from cloud360.storage import OCI_TENANCY as TENANCY
        s = self.s

        def work(response, done=("SUCCEEDED", "COMPLETED")):
            request_id = response.headers.get("opc-work-request-id")
            if not request_id:
                return response.json() if response.content else {}
            for api in ("/20200531", "/20190828", "/20190415", "/20220315", "/20190501", "/20210415", "/20210201",
                        "/20160918", "/20180418", "/20180222", ""):
                try:
                    row = wait(lambda: (lambda r: r if r.get("status") in (*done, "FAILED", "CANCELED") else None)(
                        http.json("GET", f"{api}/workRequests/{request_id}")), 20)
                except HttpError:
                    continue
                expect(row and row["status"] in done, f"work request {row and row.get('status')}")
                return row
            raise AssertionError("work request not found")

        def vault_pair(h):
            vault = h.json("POST", "/20180608/vaults", json={"compartmentId": TENANCY, "displayName": f"v-{s}",
                                                             "vaultType": "DEFAULT"})
            vault = wait(lambda: (lambda v: v if v.get("lifecycleState") == "ACTIVE" else None)(
                h.json("GET", f"/20180608/vaults/{vault['id']}")), 20)
            expect(vault, "vault not active")
            mgmt = local_path(vault["managementEndpoint"]).rstrip("/")
            key = h.json("POST", f"{mgmt}/20180608/keys", json={
                "compartmentId": TENANCY, "displayName": f"k-{s}", "keyShape": {"algorithm": "AES", "length": 32}})
            wait(lambda: h.json("GET", f"{mgmt}/20180608/keys/{key['id']}").get("lifecycleState") == "ENABLED", 20)
            return vault, key, mgmt

        state = {}

        def vault_kms(h):
            vault, key, _ = vault_pair(h)
            state.update(vault=vault, key=key)
            crypto = local_path(vault["cryptoEndpoint"]).rstrip("/")
            plain = f"cloud360-{s}".encode()
            cipher = h.json("POST", f"{crypto}/20180608/encrypt", json={"keyId": key["id"], "plaintext": b64(plain)})
            back = h.json("POST", f"{crypto}/20180608/decrypt", json={"keyId": key["id"],
                                                                     "ciphertext": cipher["ciphertext"]})
            expect(base64.b64decode(back["plaintext"]) == plain, "decrypt did not return the plaintext")
            return {"encrypt_decrypt": "AES-GCM"}

        def vault_secrets(h):
            if "vault" not in state:
                vault, key, _ = vault_pair(h)
                state.update(vault=vault, key=key)
            value = f"not-a-real-secret-{s}".encode()
            secret = h.json("POST", "/20180608/secrets", json={
                "compartmentId": TENANCY, "vaultId": state["vault"]["id"], "keyId": state["key"]["id"],
                "secretName": f"sec-{s}", "secretContent": {"contentType": "BASE64", "content": b64(value)}})
            bundle = wait(lambda: h.json("GET", f"/20190301/secretbundles/{secret['id']}", ok=(200, 404)).get(
                "secretBundleContent"), 15)
            expect(bundle and base64.b64decode(bundle["content"]) == value, "secret bundle differs")
            expect("secretContent" not in h.json("GET", f"/20180608/secrets/{secret['id']}"), "secret echoed content")
            h("POST", f"/20180608/secrets/{secret['id']}/actions/scheduleDeletion", json={}, ok=(200, 202, 204))
            return {"bundle_round_trip": True, "secret_shape_never_echoes_content": True}

        def identity(h):
            user = h.json("POST", "/20160918/users", json={"compartmentId": TENANCY, "name": f"u-{s}",
                                                          "description": "c360"})
            group = h.json("POST", "/20160918/groups", json={"compartmentId": TENANCY, "name": f"g-{s}",
                                                            "description": "c360"})
            member = h.json("POST", "/20160918/userGroupMemberships", json={
                "compartmentId": TENANCY, "userId": user["id"], "groupId": group["id"]})
            statement = f"Allow group g-{s} to read buckets in tenancy"
            policy = h.json("POST", "/20160918/policies", json={"compartmentId": TENANCY, "name": f"p-{s}",
                                                               "description": "c360", "statements": [statement]})
            expect(h.json("GET", f"/20160918/policies/{policy['id']}")["statements"] == [statement], "policy differs")
            for path in (f"policies/{policy['id']}", f"userGroupMemberships/{member['id']}",
                         f"groups/{group['id']}", f"users/{user['id']}"):
                h("DELETE", f"/20160918/{path}")
            return {"user_group_membership_policy": True, "note": "policies stored verbatim, not enforced"}

        def compartments(h):
            row = h.json("POST", "/20160918/compartments", json={"compartmentId": TENANCY, "name": f"c-{s}",
                                                                "description": "c360"})
            listed = h.json("GET", "/20160918/compartments", params={"compartmentId": TENANCY,
                                                                     "compartmentIdInSubtree": "true"})
            expect([c for c in listed if c["id"] == row["id"]], "compartment not listed in the subtree")
            work(h("DELETE", f"/20160918/compartments/{row['id']}"))
            return {"subtree_listing": True}

        def notifications(h):
            topic = h.json("POST", "/20181201/topics", json={"compartmentId": TENANCY, "name": f"t-{s}"})
            sub = h.json("POST", "/20181201/subscriptions", json={
                "compartmentId": TENANCY, "topicId": topic["topicId"], "protocol": "EMAIL",
                "endpoint": f"c360-{s}@example.invalid"})
            def recorded():
                return [m for m in h.json("GET", "/_floci-oci/notifications/messages")["messages"]
                        if m.get("subscriptionId") == sub["id"]]
            confirmation = wait(lambda: [m for m in recorded() if m.get("messageType") == "SubscriptionConfirmation"], 15)
            expect(confirmation, "no confirmation message for the subscriber")
            h("GET", local_path(confirmation[0]["confirmationUrl"]))  # the subscriber follows the link
            state = wait(lambda: h.json("GET", f"/20181201/subscriptions/{sub['id']}")["lifecycleState"] == "ACTIVE", 10)
            expect(state, "subscription not active after confirmation")
            h("POST", f"/20181201/topics/{topic['topicId']}/messages", json={"title": "c360", "body": f"msg-{s}"},
              headers={"messageType": "RAW_TEXT"})
            seen = wait(lambda: [m for m in recorded() if f"msg-{s}" in str(m.get("body"))], 15)
            expect(seen, "published message not recorded for the subscriber")
            h("DELETE", f"/20181201/subscriptions/{sub['id']}")
            h("DELETE", f"/20181201/topics/{topic['topicId']}")
            return {"confirmation_then_publish_reached_subscriber": True,
                    "note": "EMAIL captured by the emulator, no real delivery"}

        def streaming(h):
            stream = h.json("POST", "/20180418/streams", json={"compartmentId": TENANCY, "name": f"st-{s}",
                                                              "partitions": 1})
            stream = wait(lambda: (lambda x: x if x.get("lifecycleState") == "ACTIVE" else None)(
                h.json("GET", f"/20180418/streams/{stream['id']}")), 20)
            expect(stream, "stream not active")
            base = local_path(stream.get("messagesEndpoint", "")).rstrip("/") if stream.get("messagesEndpoint") else ""
            path = f"{base}/20180418/streams/{stream['id']}"
            h("POST", f"{path}/messages", json={"messages": [{"key": b64(b"k"), "value": b64(f"m-{s}".encode())}]})
            cursor = h.json("POST", f"{path}/cursors", json={"partition": "0", "type": "TRIM_HORIZON"})["value"]
            got = h.json("GET", f"{path}/messages", params={"cursor": cursor, "limit": 10})
            expect(got and base64.b64decode(got[0]["value"]) == f"m-{s}".encode(), "message differs")
            h("DELETE", f"/20180418/streams/{stream['id']}")
            return {"put_then_cursor_read": True}

        def logging(h):
            group = work(h("POST", "/20200531/logGroups", json={"compartmentId": TENANCY, "displayName": f"lg-{s}"}))
            groups = h.json("GET", "/20200531/logGroups", params={"compartmentId": TENANCY})
            group_id = next(g["id"] for g in groups if g["displayName"] == f"lg-{s}")
            work(h("POST", f"/20200531/logGroups/{group_id}/logs", json={"displayName": f"log-{s}",
                                                                          "logType": "CUSTOM"}))
            log_id = next(x["id"] for x in h.json("GET", f"/20200531/logGroups/{group_id}/logs")
                          if x["displayName"] == f"log-{s}")
            h("POST", f"/20200831/logs/{log_id}/actions/push", json={"specversion": "1.0", "logEntryBatches": [{
                "entries": [{"data": f"line-{s}", "id": "1", "time": utc()}], "source": "c360", "type": "c360",
                "defaultlogentrytime": utc()}]})
            found = wait(lambda: h.json("POST", "/20190909/search", json={
                "timeStart": "2000-01-01T00:00:00Z", "timeEnd": "2099-01-01T00:00:00Z",
                "searchQuery": f"search \"{TENANCY}/{group_id}/{log_id}\" | where data = 'line-{s}'"}).get(
                "results"), 15)
            expect(found, "pushed line not found by SearchLogs")
            work(h("DELETE", f"/20200531/logGroups/{group_id}/logs/{log_id}"))
            work(h("DELETE", f"/20200531/logGroups/{group_id}"))
            del group
            return {"put_logs_then_search": True}

        def monitoring(h):
            namespace = f"c360_{s}"
            h("POST", "/20180401/metrics", json={"metricData": [{
                "namespace": namespace, "compartmentId": TENANCY, "name": "latency",
                "dimensions": {"app": "c360"}, "datapoints": [{"timestamp": utc(), "value": 7.0}]}]})
            rows = wait(lambda: h.json("POST", "/20180401/metrics/actions/summarizeMetricsData",
                                       params={"compartmentId": TENANCY},
                                       json={"namespace": namespace, "query": "latency[1m].max()",
                                             "startTime": "2000-01-01T00:00:00Z",
                                             "endTime": "2099-01-01T00:00:00Z"}), 15)
            values = [p["value"] for r in rows or [] for p in r.get("aggregatedDatapoints", [])]
            expect(7.0 in values, f"MQL query returned {values}")
            return {"post_then_mql": 7.0}

        def nosql(h):
            name = f"t{s}"
            ddl = f"CREATE TABLE {name} (id STRING, value STRING, PRIMARY KEY (id))"
            work(h("POST", "/20190828/tables", json={"compartmentId": TENANCY, "name": name, "ddlStatement": ddl,
                                                    "tableLimits": {"maxReadUnits": 1, "maxWriteUnits": 1,
                                                                    "maxStorageInGBs": 1}}))
            wait(lambda: h.json("GET", f"/20190828/tables/{name}", params={"compartmentId": TENANCY}).get(
                "lifecycleState") == "ACTIVE", 20)
            h("PUT", f"/20190828/tables/{name}/rows", json={"compartmentId": TENANCY,
                                                            "value": {"id": "1", "value": s}})
            got = h.json("GET", f"/20190828/tables/{name}/rows", params={"compartmentId": TENANCY, "key": ["id:1"]})
            expect(got["value"]["value"] == s, "row differs")
            work(h("DELETE", f"/20190828/tables/{name}", params={"compartmentId": TENANCY}))
            return {"row_round_trip": True}

        def vcn_with(h, extra):
            vcn = work(h("POST", "/20160918/vcns", json={"compartmentId": TENANCY, "cidrBlocks": ["10.73.0.0/16"],
                                                        "displayName": f"vcn-{s}"}))
            vcn_id = vcn.get("id") or next(v["id"] for v in h.json("GET", "/20160918/vcns",
                                                                   params={"compartmentId": TENANCY})
                                           if v["displayName"] == f"vcn-{s}")
            try:
                return extra(h, vcn_id)
            finally:  # 409 here means a child is left; the emulator is removed at teardown, the cause is kept
                h("DELETE", f"/20160918/vcns/{vcn_id}", ok=(200, 202, 204, 409))

        def vcn(h):
            def extra(h, vcn_id):
                subnet = h.json("POST", "/20160918/subnets", json={"compartmentId": TENANCY, "vcnId": vcn_id,
                                                                  "cidrBlock": "10.73.1.0/24"})
                h("POST", "/20160918/subnets", json={"compartmentId": TENANCY, "vcnId": vcn_id,
                                                     "cidrBlock": "10.99.0.0/24"}, ok=(400, 409))
                h("DELETE", f"/20160918/subnets/{subnet['id']}")
                return {"subnet_outside_cidr_refused": True}
            return vcn_with(h, extra)

        def service_gateway(h):
            def extra(h, vcn_id):
                services = h.json("GET", "/20160918/services")
                gw = h.json("POST", "/20160918/serviceGateways", json={
                    "compartmentId": TENANCY, "vcnId": vcn_id, "services": [{"serviceId": services[0]["id"]}]})
                expect(h.json("GET", f"/20160918/serviceGateways/{gw['id']}")["vcnId"] == vcn_id, "gateway differs")
                h("DELETE", f"/20160918/serviceGateways/{gw['id']}")
                return {}
            return vcn_with(h, extra)

        def functions(h):
            def extra(h, vcn_id):
                subnet = h.json("POST", "/20160918/subnets", json={"compartmentId": TENANCY, "vcnId": vcn_id,
                                                                  "cidrBlock": "10.73.2.0/24"})
                app = h.json("POST", "/20181201/applications", json={"compartmentId": TENANCY,
                                                                    "displayName": f"app-{s}",
                                                                    "subnetIds": [subnet["id"]]})
                fn = h.json("POST", "/20181201/functions", json={"applicationId": app["id"], "displayName": f"fn-{s}",
                                                                "image": "fnproject/hello:latest",
                                                                "memoryInMBs": 128})
                expect(h.json("GET", f"/20181201/functions/{fn['id']}")["applicationId"] == app["id"], "fn differs")
                h("DELETE", f"/20181201/functions/{fn['id']}")
                h("DELETE", f"/20181201/applications/{app['id']}")
                h("DELETE", f"/20160918/subnets/{subnet['id']}")
                return {"note": "mock mode: invocation needs the Fn Project sidecar (Docker)"}
            return vcn_with(h, extra)

        def ocir(h):
            repo = h.json("POST", "/20160918/container/repositories", json={"compartmentId": TENANCY,
                                                                           "displayName": f"c360/sweep-{s}"})
            expect(h.json("GET", f"/20160918/container/repositories/{repo['id']}")["displayName"] ==
                   f"c360/sweep-{s}", "repository differs")
            h("DELETE", f"/20160918/container/repositories/{repo['id']}")
            return {"note": "mock mode: push/pull needs the registry:2 sidecar (Docker)"}

        def dns(h):
            zone = h.json("POST", "/20180115/zones", json={"compartmentId": TENANCY, "name": f"sweep-{s}.example",
                                                          "zoneType": "PRIMARY"})
            name = zone.get("name", f"sweep-{s}.example")
            h("PATCH", f"/20180115/zones/{name}/records/api.{name}/A", json={"items": [
                {"domain": f"api.{name}", "rtype": "A", "rdata": "192.0.2.10", "ttl": 60, "operation": "ADD"}]})
            got = h.json("GET", f"/20180115/zones/{name}/records/api.{name}/A")
            items = got.get("items", got if isinstance(got, list) else [])
            expect([x for x in items if x.get("rdata") == "192.0.2.10"], "record differs")
            h("DELETE", f"/20180115/zones/{name}")
            return {"record_round_trip": True}

        def subnet_in(h, vcn_id, cidr):
            return h.json("POST", "/20160918/subnets", json={"compartmentId": TENANCY, "vcnId": vcn_id,
                                                             "cidrBlock": cidr})["id"]

        def resource_cycle(create_path, get_path, body_of, delete=True, probe=None):
            """Create through a work request or a body, read back, delete; inside a VCN with a subnet."""
            def cycle(h):
                def extra(h, vcn_id):
                    subnet = subnet_in(h, vcn_id, "10.73.5.0/24")
                    try:
                        response = h("POST", create_path, json=body_of(subnet))
                        row = response.json() if response.content else {}
                        rid = row.get("id")
                        if not rid:
                            done = work(response)
                            rid = next(r["identifier"] for r in done.get("resources", [])
                                       if r.get("entityUri") or r.get("identifier"))
                        got = wait(lambda: h.json("GET", get_path.format(id=rid)), 20)
                        expect(got and got.get("id") == rid, "resource not readable")
                        facts = probe(h, rid, got) if probe else {}
                        if delete:
                            work(h("DELETE", get_path.format(id=rid)))
                        return facts
                    finally:
                        h("DELETE", f"/20160918/subnets/{subnet}", ok=(200, 202, 204, 404, 409))
                return vcn_with(h, extra)
            return cycle

        def availability_domain(h):
            return h.json("GET", "/20160918/availabilityDomains", params={"compartmentId": TENANCY})[0]["name"]

        def events(h):
            namespace = h("GET", "/n/").text.strip().strip('"')
            topic = h.json("POST", "/20181201/topics", json={"compartmentId": TENANCY, "name": f"ev-{s}"})
            sub = h.json("POST", "/20181201/subscriptions", json={
                "compartmentId": TENANCY, "topicId": topic["topicId"], "protocol": "EMAIL",
                "endpoint": f"events-{s}@example.invalid"})

            def recorded():
                return [m for m in h.json("GET", "/_floci-oci/notifications/messages")["messages"]
                        if m.get("subscriptionId") == sub["id"]]
            confirmation = wait(lambda: [m for m in recorded() if m.get("messageType") == "SubscriptionConfirmation"], 15)
            expect(confirmation, "no confirmation message")
            h("GET", local_path(confirmation[0]["confirmationUrl"]))
            rule = h.json("POST", "/20181201/rules", json={
                "compartmentId": TENANCY, "displayName": f"r-{s}", "isEnabled": True,
                "condition": json.dumps({"eventType": "com.oraclecloud.objectstorage.createobject",
                                         "data": {"additionalDetails": {"bucketName": f"ev-{s}"}}}),
                "actions": {"actions": [{"actionType": "ONS", "isEnabled": True, "topicId": topic["topicId"]}]}})
            h("POST", f"/n/{namespace}/b/", json={"name": f"ev-{s}", "compartmentId": TENANCY,
                                                  "objectEventsEnabled": True})
            h("PUT", f"/n/{namespace}/b/ev-{s}/o/hello-{s}.txt", data=b"cloud360")
            seen = wait(lambda: [m for m in recorded() if f"hello-{s}.txt" in str(m.get("body"))], 20)
            expect(seen, "object event not delivered to the Notifications topic")
            h("DELETE", f"/n/{namespace}/b/ev-{s}/o/hello-{s}.txt")
            h("DELETE", f"/n/{namespace}/b/ev-{s}/")
            h("DELETE", f"/20181201/rules/{rule['id']}")
            h("DELETE", f"/20181201/subscriptions/{sub['id']}")
            h("DELETE", f"/20181201/topics/{topic['topicId']}")
            return {"object_event_rule_to_notifications": True}

        def gateway_probe(h, gateway_id, gateway):
            deployment = h("POST", "/20190501/deployments", json={
                "gatewayId": gateway_id, "compartmentId": TENANCY, "pathPrefix": "/c360",
                "specification": {"routes": [{"path": "/ping", "methods": ["GET"], "backend": {
                    "type": "STOCK_RESPONSE_BACKEND", "status": 200, "body": f"pong-{s}"}}]}})
            row = deployment.json() if deployment.content else {}
            dep_id = row.get("id") or next(r["identifier"] for r in work(deployment).get("resources", []))
            dep = wait(lambda: h.json("GET", f"/20190501/deployments/{dep_id}"), 20)
            expect(dep and dep.get("pathPrefix") == "/c360", "deployment differs")
            work(h("DELETE", f"/20190501/deployments/{dep_id}"))
            return {"deployment_with_route": True}

        cycles = [
            ("oci.event-routing", "Events", events, True),
            ("oci.container-runtime", "Container Instances (mock mode)", resource_cycle(
                "/20210415/containerInstances", "/20210415/containerInstances/{id}", lambda subnet: {
                    "compartmentId": TENANCY, "availabilityDomain": state["ad"], "displayName": f"ci-{s}",
                    "shape": "CI.Standard.E4.Flex", "shapeConfig": {"ocpus": 1, "memoryInGBs": 1},
                    "containers": [{"imageUrl": "busybox:latest", "displayName": "app"}],
                    "vnics": [{"subnetId": subnet}]}), False),
            ("oci.relational-mysql", "HeatWave MySQL (mock mode)", resource_cycle(
                "/20190415/dbSystems", "/20190415/dbSystems/{id}", lambda subnet: {
                    "compartmentId": TENANCY, "displayName": f"mysql-{s}", "shapeName": "MySQL.Free",
                    "subnetId": subnet, "availabilityDomain": state["ad"], "adminUsername": "c360",
                    "adminPassword": f"Lab-{s}-NotReal1"}), False),
            ("oci.in-memory-cache", "OCI Cache (mock mode)", resource_cycle(
                "/20220315/redisClusters", "/20220315/redisClusters/{id}", lambda subnet: {
                    "compartmentId": TENANCY, "displayName": f"cache-{s}", "nodeCount": 1, "nodeMemoryInGBs": 2,
                    "softwareVersion": "V7_0_5", "subnetId": subnet}), False),
            ("oci.managed-api", "API Gateway", resource_cycle(
                "/20190501/gateways", "/20190501/gateways/{id}", lambda subnet: {
                    "compartmentId": TENANCY, "displayName": f"gw-{s}", "endpointType": "PUBLIC",
                    "subnetId": subnet}, probe=gateway_probe), False),
            ("oci.encryption-keys", "Vault Key Management", vault_kms, True),
            ("oci.secrets-manager", "Vault (secrets)", vault_secrets, True),
            ("oci.identity-and-access", "OCI IAM", identity, False),
            ("oci.resource-management", "Compartments", compartments, False),
            ("oci.publish-subscribe", "Notifications", notifications, True),
            ("oci.streaming", "Streaming", streaming, True),
            ("oci.logging", "Logging", logging, True),
            ("oci.metrics", "Monitoring", monitoring, True),
            ("oci.document-nosql", "NoSQL Database", nosql, True),
            ("oci.virtual-private-network", "Virtual Cloud Network", vcn, False),
            ("oci.private-networking-endpoint", "Service Gateway", service_gateway, False),
            ("oci.serverless-function", "Functions (mock mode)", functions, False),
            ("oci.container-registry", "OCIR (mock mode)", ocir, False),
            ("oci.dns", "DNS", dns, True),
        ]
        state["ad"] = availability_domain(http)
        for catalog_id, name, cycle, data_plane in cycles:
            self.service(catalog_id, name, cycle, data_plane, http)

    # -------------------------------------------------------------------------------------- Lifecycle
    def run_provider(self, provider):
        http = Http(EMULATORS[provider][1])
        try:
            getattr(self, provider)(http)
        finally:
            http.session.close()

    def execute(self, reuse=False):
        started, services = utc(), [EMULATORS[p][0] for p in self.providers]
        profiles = tuple(services)
        up = False
        try:
            lab.require_local_docker()
            if not reuse:
                busy = [EMULATORS[p][1] for p in self.providers if not lab.port_free(EMULATORS[p][1])]
                if busy:
                    self.checks.append({"name": "preflight_ports_free", "status": "FAIL", "ports": busy})
                    return self.finish(started)
                up = True
                lab.compose("up", "-d", *services, profiles=profiles)
            for provider in self.providers:
                port, health = EMULATORS[provider][1], EMULATORS[provider][3]
                http = Http(port)
                ready = wait(lambda: self._probe(http, health), 90, 1)
                http.session.close()
                self.checks.append({"name": f"{provider}_ready", "status": "PASS" if ready else "FAIL"})
                self.facts[f"{provider}_health"] = ready if isinstance(ready, dict) else None
                if ready:
                    self.run_provider(provider)
        except Exception as error:  # record and tear down
            self.checks.append({"name": "unexpected_error", "status": "FAIL",
                                "error": f"{type(error).__name__}: {str(error)[:400]}"})
        finally:
            if up or reuse:
                self.teardown(services, profiles)
        return self.finish(started)

    @staticmethod
    def _probe(http, path):
        try:
            response = http.session.get(http.base + path, timeout=3)
        except OSError:
            return None
        if response.status_code >= 500:
            return None
        try:
            body = response.json()
            return body if isinstance(body, dict) else True
        except ValueError:
            return True

    def teardown(self, services, profiles):
        left = []
        try:
            lab.compose("rm", "-sfv", *services, profiles=profiles)
        except RuntimeError as error:
            left = [f"teardown error: {str(error)[-200:]}"]
        left += [row["name"] for row in lab.status() if row["service"] in services]
        ok = not left and all(lab.port_free(EMULATORS[p][1]) for p in self.providers)
        self.checks.append({"name": "teardown_verified", "status": "PASS" if ok else "FAIL", "containers": left})

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        counts = {level: sum(row["level"] == level for row in self.services.values()) for level in LEVELS}
        by_provider = {p: {level: sum(r["level"] == level for k, r in self.services.items() if k.startswith(p + "."))
                           for level in LEVELS} for p in self.providers}
        status = "PASS" if (self.checks and all(c["status"] == "PASS" for c in self.checks) and self.services
                            and counts["FAILED"] == 0) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "real_cloud_spend_brl": 0,
                  "images": {p: EMULATORS[p][2] for p in self.providers},
                  "scope": "loopback; Floci Azure 0.17.0, GCP 0.13.0 and OCI 0.8.0 from the lab profiles, without "
                           "the Docker socket; one cycle per catalog service over the emulator's REST API with a "
                           "session pinned to the loopback origin, no proxies, no redirects, no cloud credentials",
                  "checks": self.checks, "services": self.services, "counts": counts, "by_provider": by_provider,
                  "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, default=str, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"run_id": self.run_id, "status": status, "counts": counts, "by_provider": by_provider,
                          "artifact": path.relative_to(ROOT).as_posix(), "sha256": sha256(payload).hexdigest()},
                         indent=2))
        return record


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=tuple(EMULATORS), action="append",
                        help="limit the sweep (repeatable); default: all three")
    parser.add_argument("--reuse", action="store_true",
                        help="use emulators already started by tools.lab (they are removed at the end)")
    args = parser.parse_args()
    record = Sweep(tuple(args.provider or EMULATORS)).execute(reuse=args.reuse)
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
