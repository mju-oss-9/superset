# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

"""Read-only host/runtime diagnostics. Does not change Docker, drivers or environments."""

import argparse
from datetime import datetime, timezone
import os
import importlib.util
from pathlib import Path
import platform
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from vision_workbench.io import write_json


def run(command):
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=15)
        return {"command": command, "exit_code": completed.returncode,
                "stdout": completed.stdout.strip(), "stderr": completed.stderr.strip()}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": command, "exit_code": None, "error": str(exc)}


def collect():
    root = Path(__file__).resolve().parents[2]
    configured_source = os.environ.get("SUPERSET_SOURCE_DIR")
    source = Path(configured_source) if configured_source else root
    if not configured_source and not (source / "docker-compose-image-tag.yml").is_file():
        source = root / "superset-src"
    commands = [["git", "status", "--short"], ["git", "--version"],
                ["docker", "--version"], ["docker", "compose", "version"],
                ["docker", "ps", "--format", "{{.Names}}\t{{.Status}}\t{{.Ports}}"],
                ["free", "-h"], ["df", "-h", str(root)], ["nvidia-smi", "-L"],
                ["node", "--version"], ["npm", "--version"], ["ss", "-ltn"]]
    driver = Path("/proc/driver/nvidia/version")
    report = {"captured_at": datetime.now(timezone.utc).isoformat(), "cwd": str(Path.cwd()),
              "platform": platform.platform(), "python": sys.version, "executable": sys.executable,
              "isolated": sys.prefix != sys.base_prefix, "prefix": sys.prefix,
              "base_prefix": sys.base_prefix, "conda": shutil.which("conda"),
              "nvidia_devices": [str(p) for p in Path("/dev").glob("nvidia*")],
              "nvidia_driver": driver.read_text().strip() if driver.exists() else None,
              "superset_checkout_present": (source / "superset-frontend/package.json").exists(),
              "checks": [run(cmd) for cmd in commands]}
    if importlib.util.find_spec("torch"):
        report["torch_probe"] = run([sys.executable, "-c", "import torch; print(torch.__version__); "
                                      "print(torch.version.cuda); print(torch.cuda.is_available()); "
                                      "print(torch.cuda.device_count())"])
    else:
        report["torch_probe"] = {"status": "not installed in this environment"}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "artifacts/environment.json")
    args = parser.parse_args()
    write_json(args.output, collect())
    print("Environment report: " + str(args.output))
