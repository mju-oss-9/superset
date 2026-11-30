#!/usr/bin/env bash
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

set -euo pipefail

workbench_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
project_dir=$(cd -- "$workbench_dir/.." && pwd)
python_bin=${VISION_PYTHON:-"$workbench_dir/.venv-inference/bin/python"}
config="$workbench_dir/configs/smoke.yaml"
mode=${1:-all}

if [[ "$mode" != all && "$mode" != data-only ]]; then
  echo 'Usage: run_smoke_host.sh [all|data-only]' >&2
  exit 2
fi
if [[ ! -x "$python_bin" ]]; then
  echo "Inference Python not found: $python_bin" >&2
  exit 2
fi
if ! "$python_bin" - "$mode" <<'PY'
import importlib.util
import sys

required = ("numpy", "PIL", "torch", "torchvision", "ultralytics")
if len(sys.argv) > 1 and sys.argv[1] == "all":
    required += ("psycopg",)
missing = [name for name in required if importlib.util.find_spec(name) is None]
if missing:
    print("Missing inference packages: " + ", ".join(missing), file=sys.stderr)
    raise SystemExit(2)
PY
then
  echo 'Install dependencies in the isolated inference venv; see docs/coco-20-run.md' >&2
  exit 2
fi

cd -- "$project_dir"
"$python_bin" "$workbench_dir/scripts/preflight.py" \
  --output "$workbench_dir/artifacts/smoke/preflight.json"
"$python_bin" "$workbench_dir/scripts/prepare_data.py" --config "$config"
"$python_bin" "$workbench_dir/scripts/run_inference.py" --config "$config"
"$python_bin" "$workbench_dir/scripts/evaluate.py" --config "$config"

lock_file="$workbench_dir/requirements.lock.txt"
if [[ ! -e "$lock_file" ]]; then
  lock_temp=$(mktemp "$workbench_dir/.requirements.lock.txt.XXXXXX")
  if ! "$python_bin" -m pip freeze --local > "$lock_temp"; then
    rm -f -- "$lock_temp"
    exit 1
  fi
  mv -n -- "$lock_temp" "$lock_file"
  rm -f -- "$lock_temp"
  echo "Inference environment lock: $lock_file"
else
  echo "Existing inference lock preserved: $lock_file"
fi

if [[ "$mode" == data-only ]]; then
  exit 0
fi

env_file="$workbench_dir/.env.local"
if [[ ! -f "$env_file" ]]; then
  echo "Analysis DB settings not found: $env_file" >&2
  exit 2
fi
set -a
source "$env_file"
set +a
: "${VISION_DB_NAME:?}"
: "${VISION_DB_USER:?}"
: "${VISION_DB_PASSWORD:?}"
: "${VISION_DB_PORT:?}"

VISION_DATABASE_URL=$("$python_bin" - <<'PY'
import os
from urllib.parse import quote

user = quote(os.environ["VISION_DB_USER"], safe="")
password = quote(os.environ["VISION_DB_PASSWORD"], safe="")
database = quote(os.environ["VISION_DB_NAME"], safe="")
port = int(os.environ["VISION_DB_PORT"])
print(f"postgresql://{user}:{password}@127.0.0.1:{port}/{database}")
PY
)
export VISION_DATABASE_URL

if [[ ${VISION_SKIP_DB_START:-0} != 1 ]]; then
  bash "$workbench_dir/scripts/compose.sh" image up -d --wait --wait-timeout 120 vision-db
fi
first_load=$("$python_bin" "$workbench_dir/scripts/load_database.py" --config "$config")
second_load=$("$python_bin" "$workbench_dir/scripts/load_database.py" --config "$config")
if [[ "$first_load" != "$second_load" ]]; then
  echo 'First and second DB load results differ' >&2
  exit 1
fi
printf 'DB load (twice, same result): %s\n' "$second_load"
"$python_bin" "$workbench_dir/scripts/verify_pipeline.py" --config "$config"
