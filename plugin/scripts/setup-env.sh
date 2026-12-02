#!/bin/bash
# AgentEDA environment: the tools `agenteda` and the repos' scripts need. Idempotent; Debian/Ubuntu as root (a cloud
# environment's setup script, a container, CI-like hosts). `agenteda doctor` checks the result and prints this path
# when something is missing. Pins come from the repos' own CI (PCB_VERSION, KICAD_IMAGE_TAG), never retyped here:
# AgentEDA-Blocks gives `pcb`, AgentEDA-Parts gives `pcb-<version>`; the defaults below apply when a repo is absent.
set -euo pipefail
if [ "$(id -u)" != 0 ] || ! command -v apt-get >/dev/null; then
  echo "setup-env.sh needs root on Debian/Ubuntu. Elsewhere install: python3.12, zsh, poppler (pdftoppm), rsync, the" >&2
  echo "pinned pcb (see .github/scripts/install-pcb.sh in the repos) and KiCad 10 (or docker)." >&2
  exit 1
fi
export DEBIAN_FRONTEND=noninteractive
# the directory that holds the AgentEDA* checkouts: the current one (a cloud setup script starts there), else this
# script's own checkout's parent
repos=$PWD
if [ ! -d "$repos/AgentEDA-Blocks" ] && [ ! -d "$repos/AgentEDA-Parts" ] && [ -n "${BASH_SOURCE[0]:-}" ]; then
  repos=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." 2>/dev/null && pwd || echo "$PWD")
fi
pin() {  # pin <repo> <KEY> <default>: the value CI pins in <repo>/.github/workflows/verify.yml
  local v
  v=$(sed -n "s/^ *$2: *//p" "$repos/$1/.github/workflows/verify.yml" 2>/dev/null | head -1 || true)
  echo "${v:-$3}"
}
blocks_pcb=$(pin AgentEDA-Blocks PCB_VERSION v0.4.105)
parts_pcb=$(pin AgentEDA-Parts PCB_VERSION v0.4.102)
kicad_tag=$(pin AgentEDA-Blocks KICAD_IMAGE_TAG 10.0.8)

apt-get update -q >/dev/null
apt-get install -y -q --no-install-recommends -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
  zstd rsync zsh poppler-utils >/dev/null

# pcb: sha256-checked release binary plus stdlib, as .github/scripts/install-pcb.sh
for v in "$blocks_pcb" "$parts_pcb"; do
  d=/opt/pcb/$v; b=https://github.com/diodeinc/pcb/releases/download/$v
  if [ ! -x "$d/pcb" ]; then
    mkdir -p "$d/lib/std"
    for a in pcbc-x86_64-unknown-linux-musl stdlib.tar.zst; do
      curl -fsSL --retry 3 "$b/$a" -o "$d/$a"
      echo "$(curl -fsSL --retry 3 "$b/$a.sha256" | awk '{print $1}')  $d/$a" | sha256sum -c - >/dev/null
    done
    mv "$d/pcbc-x86_64-unknown-linux-musl" "$d/pcb" && chmod +x "$d/pcb"
    zstd -q -dc "$d/stdlib.tar.zst" | tar -x -C "$d/lib/std"
  fi
done
printf '#!/bin/sh\nexec /opt/pcb/%s/pcb "$@"\n' "$blocks_pcb" > /usr/local/bin/pcb
printf '#!/bin/sh\nexec /opt/pcb/%s/pcb "$@"\n' "$parts_pcb" > "/usr/local/bin/pcb-${parts_pcb#v}"
chmod +x /usr/local/bin/pcb "/usr/local/bin/pcb-${parts_pcb#v}"

# Python 3.12 (CI and stamp hashes) with matplotlib
python3.12 -m pip install -q --break-system-packages matplotlib

# Chromium for analysis/md_pdf.py refuses to run as root without --no-sandbox (a cloud image ships one)
c=$(ls /opt/pw-browsers/chromium-*/real/chrome-linux64/chrome 2>/dev/null | head -1 || true)
if [ -n "$c" ]; then
  printf '#!/bin/sh\nexec %s --no-sandbox "$@"\n' "$c" > /usr/local/bin/chrome-nosandbox
  chmod +x /usr/local/bin/chrome-nosandbox
fi

# KiCad for `agenteda show` through the repos' docker wrapper: start dockerd, cache the CI-pinned image, stop dockerd.
# Best effort: a failed pull is only a note, and `agenteda show` starts and pulls on first use anyway.
if command -v dockerd >/dev/null; then
  (dockerd >/tmp/dockerd-setup.log 2>&1 &)
  for _ in $(seq 40); do docker info >/dev/null 2>&1 && break; sleep 1; done
  docker image inspect "kicad/kicad:$kicad_tag" >/dev/null 2>&1 \
    || docker pull -q "kicad/kicad:$kicad_tag" >/dev/null || echo "kicad image pull skipped"
  pkill dockerd || true
  for _ in $(seq 30); do pgrep -x dockerd >/dev/null || break; sleep 1; done
fi

pcb --version; "pcb-${parts_pcb#v}" --version
python3.12 -c "import matplotlib; print('matplotlib', matplotlib.__version__)"
