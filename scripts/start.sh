#!/usr/bin/env bash
set -Eeuo pipefail
# shellcheck source-path=SCRIPTDIR
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"
require_docker
"${ML_COMPOSE[@]}" config --quiet
"${MON_COMPOSE[@]}" config --quiet
start_stacks --build
