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

network=${VISION_DOCKER_NETWORK:-superset-coco_default}
workbench_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
docker network inspect "$network" >/dev/null

for container in superset_app superset_worker; do
  docker inspect "$container" >/dev/null
  if docker inspect --format '{{json .NetworkSettings.Networks}}' "$container" |
    NETWORK_NAME="$network" python3 -c 'import json, os, sys; sys.exit(0 if os.environ["NETWORK_NAME"] in json.load(sys.stdin) else 1)'; then
    echo "$container is already attached to $network"
  else
    docker network connect "$network" "$container"
    echo "Attached $container to $network"
  fi
  docker exec "$container" python -c \
    'import socket; socket.create_connection(("vision-db", 5432), timeout=5).close(); print("vision-db:5432 reachable")'
done

docker exec superset_app python -c 'import psycopg2; print("Superset PostgreSQL driver available")'

# Send credentials through stdin, never through docker command arguments or logs.
set -a
source "$workbench_dir/.env.local"
set +a
export VISION_ACTIVE_EVAL_FILE="$workbench_dir/artifacts/smoke/active-eval.json"
export VISION_ACTIVE_SUMMARY_DIR="$workbench_dir/artifacts/smoke/evaluations"
python3 -c '
import json, os
from pathlib import Path
eval_id = json.loads(Path(os.environ["VISION_ACTIVE_EVAL_FILE"]).read_text())["eval_id"]
overall = json.loads((Path(os.environ["VISION_ACTIVE_SUMMARY_DIR"]) / eval_id / "summary.json").read_text())["overall"]
print(json.dumps({"dbname": os.environ["VISION_DB_NAME"],
                  "user": os.environ["VISION_DB_USER"],
                  "password": os.environ["VISION_DB_PASSWORD"],
                  "eval_id": eval_id,
                  "expected": [overall[key] for key in ("image_count", "tp", "fp", "fn")]}))
' | docker exec -i superset_app python -c '
import json, sys, psycopg2
settings = json.load(sys.stdin)
eval_id = settings.pop("eval_id")
expected = tuple(settings.pop("expected"))
try:
    with psycopg2.connect(host="vision-db", port=5432, connect_timeout=5, **settings) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as cursor:
            cursor.execute("SELECT image_count,tp,fp,fn FROM vision.v_overall_metrics WHERE eval_id=%s", (eval_id,))
            actual = cursor.fetchone()
    if actual != expected:
        raise ValueError("active evaluation view does not match local summary")
except psycopg2.OperationalError:
    print("Superset app analysis DB connection failed; check network and credentials", file=sys.stderr)
    sys.exit(1)
except psycopg2.Error as exc:
    print("Superset app analysis DB SQL failed: SQLSTATE " + str(exc.pgcode), file=sys.stderr)
    sys.exit(1)
except ValueError as exc:
    print("Superset app analysis DB SQL check failed: " + str(exc), file=sys.stderr)
    sys.exit(1)
print("Superset app analysis DB SQL verified: image_count=%d tp=%d fp=%d fn=%d" % actual)
'
