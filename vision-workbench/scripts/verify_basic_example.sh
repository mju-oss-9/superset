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
project_dir=$(dirname -- "$workbench_dir")
source_dir=${SUPERSET_SOURCE_DIR:-"$project_dir/superset-src"}
if [[ -z "${SUPERSET_SOURCE_DIR:-}" && -f "$project_dir/docker-compose-image-tag.yml" ]]; then
  source_dir="$project_dir"
fi
sql_file="$workbench_dir/sql/basic_births_by_state.sql"

cd -- "$source_dir"
export TAG=6.1.0-dev

echo 'Compose containers:'
docker compose -f docker-compose-image-tag.yml ps -a

echo 'Loaded example columns, row count, and top 10 states:'
docker compose -f docker-compose-image-tag.yml exec -T db sh -lc \
  'PGPASSWORD="$EXAMPLES_PASSWORD" psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -U "$EXAMPLES_USER" -d "$EXAMPLES_DB"' \
  < "$sql_file"

echo 'Superset health HTTP status:'
curl --silent --show-error --output /dev/null --write-out '%{http_code}\n' \
  http://127.0.0.1:8088/health
