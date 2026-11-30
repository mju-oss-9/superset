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

"""Run the local package without installing into any existing environment."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vision_workbench.io import canonical, load_config  # noqa: E402


def main(operation):
    parser = argparse.ArgumentParser(description=operation.__doc__)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    try:
        result = operation(load_config(args.config))
    except Exception as exc:
        print("ERROR [{}]: {}".format(type(exc).__name__, exc), file=sys.stderr)
        return 1
    print(canonical(result))
    return 0
