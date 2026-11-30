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

if (( $# < 2 )); then
  echo 'Usage: compose.sh image|dev <docker compose subcommand and arguments>' >&2
  exit 2
fi

mode=$1
shift
workbench_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
project_dir=$(dirname -- "$workbench_dir")
source_dir=${SUPERSET_SOURCE_DIR:-"$project_dir/superset-src"}
if [[ -z "${SUPERSET_SOURCE_DIR:-}" && -f "$project_dir/docker-compose-image-tag.yml" ]]; then
  source_dir="$project_dir"
fi
if [[ ! -d "$source_dir" ]]; then
  echo "Superset checkout not found: $source_dir" >&2
  exit 2
fi

case "$mode" in
  image) base_file="$source_dir/docker-compose-image-tag.yml" ;;
  dev) base_file="$source_dir/docker-compose.yml" ;;
  *) echo "Unknown mode: $mode" >&2; exit 2 ;;
esac
if [[ ! -f "$base_file" ]]; then
  echo "Compose file not found: $base_file" >&2
  exit 2
fi
if ! command -v docker >/dev/null 2>&1; then
  echo 'Docker command is unavailable in this execution environment' >&2
  exit 2
fi

env_file="$workbench_dir/.env.local"
if [[ ! -f "$env_file" ]]; then
  echo "Create $env_file from .env.example and set VISION_DB_PASSWORD" >&2
  exit 2
fi

# Compose resolves bind paths against the first file. Export an absolute path.
export VISION_IMAGE_DIR="$workbench_dir/data/coco/val2017"
mkdir -p -- "$VISION_IMAGE_DIR"
export TAG=${TAG:-6.1.0-dev}
exec docker compose --project-directory "$source_dir" --env-file "$env_file" \
  -p superset-coco -f "$base_file" -f "$workbench_dir/compose.vision.yml" "$@"
