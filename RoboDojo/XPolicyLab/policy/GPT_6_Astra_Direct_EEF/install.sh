#!/usr/bin/env bash
# GPT_6_Astra_Direct_EEF holds no VLA checkpoint. Install the client-side
# provider dependencies into the Python that runs the RoboDojo client.
set -euo pipefail

if [[ $# -lt 1 ]]; then
    echo "[INSTALL][ERROR] usage: bash install.sh /path/to/python" >&2
    exit 1
fi

python_bin=$1
if [[ ! -x "${python_bin}" ]]; then
    if ! command -v "${python_bin}" >/dev/null 2>&1; then
        echo "[INSTALL][ERROR] Python not found: ${python_bin}" >&2
        exit 1
    fi
    python_bin="$(command -v "${python_bin}")"
fi

# pip, not uv: on an environment layered over a shared one, uv ignores the shared
# packages and installs second copies of their dependencies in other versions.
"${python_bin}" -m pip install "openai==3.8.0" "pillow==12.3.0" "anthropic==2.24.0"

echo "[INSTALL] GPT_6_Astra_Direct_EEF uses openai==3.8.0, pillow==12.3.0 and anthropic==2.24.0 in the eval client."
echo "[INSTALL] Set ANTHROPIC_API_KEY before evaluating. L4_INSPECT_PLANNER defaults to sonnet (claude-sonnet-5-6); fable is claude-fable-5-2."
