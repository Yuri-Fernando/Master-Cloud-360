"""Read-only resource observations made through the SDKs of owned Floci runs."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr04"
STORAGE_KIND = {"aws": "s3.bucket", "azure": "blob.container", "gcp": "gcs.bucket", "oci": "objectstorage.bucket"}


class InventoryRun:
    def __init__(self, provider, connection, observations):
        self.provider = provider
        self.connection = connection
        self.observations = observations

    def read(self, kind, listing):
        return [{"id": f"{self.connection}:{kind}:{name}", "connection": self.connection,
                 "provider": self.provider, "kind": kind, "name": name, "source": "sdk_list"}
                for name in sorted(set(listing()))]

    def observe(self, kind, listing, stage, expected=None):
        history = self.observations.setdefault(kind, [])
        previous = next((item for item in reversed(history) if item["status"] == "OBSERVED"), None)
        at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            resources = self.read(kind, listing)
            if stage == "visible":
                if expected not in {item["name"] for item in resources}:
                    raise ValueError(f"owned {kind} was not observed")
                if resources != self.read(kind, listing):
                    raise ValueError(f"{kind} changed across repeated read-only discovery")
            if stage == "after" and resources != history[0]["resources"]:
                raise ValueError(f"{kind} inventory differs from its baseline after cleanup")
        except Exception as error:
            history.append({"stage": stage, "status": "STALE", "observed_utc": at,
                            "last_good_stage": previous["stage"] if previous else None,
                            "error_type": type(error).__name__})
            raise
        old = {item["id"] for item in previous["resources"]} if previous else set()
        new = {item["id"] for item in resources}
        history.append({"stage": stage, "status": "OBSERVED", "observed_utc": at,
                        "resources": resources, "added": sorted(new - old), "removed": sorted(old - new),
                        **({"stable_on_repeat": True} if stage == "visible" else {})})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, choices=STORAGE_KIND)
    args = parser.parse_args()
    rows = [json.loads(path.read_text(encoding="utf-8"))
            for path in EVIDENCE.glob(f"cloud360-pr04-{args.provider}-*.json")]
    if not rows:
        parser.exit(2, f"no saved inventory run for {args.provider}\n")
    last = max(rows, key=lambda row: row["started_utc"])
    print(json.dumps({key: last[key] for key in (
        "run_id", "status", "provider", "started_utc", "finished_utc", "inventory")}, indent=2))


if __name__ == "__main__":
    main()
