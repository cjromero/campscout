#!/usr/bin/env bash
set -euo pipefail

# Run all offline mocked unit tests inside an ephemeral container (keeps camply-portal slim).
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${CAMPLY_IMAGE:-camply-colorado-portal:latest}"

docker run --rm \
  -v "${REPO_DIR}:/src:ro" \
  -w /src \
  -e PYTHONPATH=/src \
  "${IMAGE}" \
  bash -c "pip install -q --no-cache-dir pytest freezegun pytest-vcr pytest-mock && pytest -p no:cacheprovider -o addopts=\"-v\" \
    tests/search_providers/test_western_reserve_america.py \
    tests/search_providers/test_western_usedirect.py \
    tests/search_providers/test_canada_and_wa_goingtocamp.py \
    tests/test_web_portal.py \
    tests/test_home_assistant_notifications.py"
