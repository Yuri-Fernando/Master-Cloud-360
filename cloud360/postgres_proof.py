"""Run the isolated PostgreSQL backup and migration proof."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

from tools.context_ingest import safe_tree_path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).with_suffix(".sh")
WSL = Path("C:/Program Files/WSL/wsl.exe")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", default="/usr/lib/postgresql/16/bin",
                        help="path to the PostgreSQL binaries in Linux")
    parser.add_argument("--bootstrap", action="store_true",
                        help="stage Ubuntu PostgreSQL packages in temporary memory")
    args = parser.parse_args()
    prefix = [str(WSL), "-d", "Ubuntu", "--cd", "/tmp", "--exec"] if os.name == "nt" else []
    args_list = ["bash", "-s", "--", args.bin, "bootstrap" if args.bootstrap else "installed"]
    script = SCRIPT.read_bytes()
    process = subprocess.run(prefix + args_list, input=script.replace(b"\r\n", b"\n"),
                             stdout=subprocess.PIPE, check=True, timeout=240)
    result = json.loads(process.stdout.decode("utf-8").splitlines()[-1])
    if result["status"] != "PASS":
        raise ValueError("PostgreSQL checks failed")
    result.update(utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  source_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                                        text=True, timeout=120).strip(),
                  method="isolated temporary PostgreSQL and private Unix socket",
                  real_cloud_spend_brl=0,
                  proof_script_sha256=sha256(script.replace(b"\r\n", b"\n")).hexdigest())
    out = ROOT / "_private/cloud360/evidence/pr14" / f"postgresql-{uuid4().hex[:12]}.json"
    if not safe_tree_path(out, ROOT):
        raise ValueError("linked proof path")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(out.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
