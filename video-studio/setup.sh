#!/usr/bin/env bash
# Video studio: fetch the 8 pinned repos and install everything they need.
# Safe to run again: each step skips what is already done.
#
#   bash video-studio/setup.sh            everything
#   bash video-studio/setup.sh lemo manim one or more parts, by name:
#       system lemo remotion manim pixelfx librosa shotcraft blender rapier reanimate hyperframes threejs animbase postfx
#
# Network the cloud environment must allow (besides GitHub and the package registries):
#   johnvansickle.com (ffmpeg 7), www.remotion.pro (a Remotion package),
#   huggingface.co + us.aws.cdn.hf.co (Whisper model for the voice check),
#   cdn.playwright.dev (the Chromium build reanimate's Playwright needs).
set -uo pipefail

STUDIO=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
R=$STUDIO/repos
export PATH="$HOME/.local/bin:$HOME/.bun/bin:$PATH"
export HF_HUB_DISABLE_XET=1          # the Xet CDN is not reachable from the cloud proxy

PARTS=("$@"); [ ${#PARTS[@]} -eq 0 ] && PARTS=(system lemo remotion manim pixelfx librosa shotcraft blender rapier reanimate hyperframes threejs animbase postfx)
declare -A RESULT
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
log() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

# -- the repos themselves (git submodules, shallow, pinned) ------------------------------------
log "repos: fetching the pinned submodules"
git -C "$STUDIO/.." submodule update --init --depth 1 --recursive -- "$STUDIO/repos" \
  || git -C "$STUDIO/.." submodule update --init -- "$STUDIO/repos"

# -- parts -------------------------------------------------------------------------------------
part_system() {
  if ! dpkg -s texlive-latex-extra blender xvfb libpango1.0-dev python3-requests python3-numpy >/dev/null 2>&1; then
    $SUDO apt-get update -qq
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq libpango1.0-dev dvisvgm blender xvfb xauth python3-requests python3-numpy
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends texlive texlive-latex-extra
  fi
  # ffmpeg 7 (the apt one is 6.x, too old for lemo-opuscar)
  if ! ffmpeg -version 2>/dev/null | head -1 | grep -qE 'version [7-9]'; then
    t=$(mktemp -d); mkdir -p "$HOME/.local/bin"
    curl -fsSL https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz | tar -xJ -C "$t" \
      && cp "$t"/ffmpeg-*-static/ffmpeg "$t"/ffmpeg-*-static/ffprobe "$HOME/.local/bin/"
    rm -rf "$t"
  fi
  command -v uv  >/dev/null || pip install -q uv || pip install -q --break-system-packages uv
  command -v bun >/dev/null || npm install -g -s bun@1.4.4
  ffmpeg -version | head -1 && command -v uv bun latex blender xvfb-run
}

part_lemo() {
  cd "$R/lemomo-ai/lemo-opuscar" && LEMO_OPUSCAR_HOME="$PWD" sh plugin/skills/lemo-opuscar/scripts/setup.sh deps voice music
}

part_remotion() {
  cd "$R/remotion-dev/remotion" || return 1
  # bun reports "Failed to install 1 package": @electron/node-gyp is a GitHub tarball the proxy refuses. Patched below.
  bun install || true
  local ng; ng=$(ls -d node_modules/.bun/@electron+rebuild@*/node_modules/@electron 2>/dev/null | head -1)
  if [ -n "$ng" ] && ! node "$ng/node-gyp/bin/node-gyp.js" --version >/dev/null 2>&1; then
    local t; t=$(mktemp -d)
    ( cd "$t" && git init -q && git remote add origin https://github.com/electron/node-gyp \
      && git fetch -q --depth 1 origin 06b29aafb7708acef8b3669835c8a7857ebc92d2 && git checkout -q FETCH_HEAD && rm -rf .git )
    rm -rf "$ng/node-gyp" && cp -r "$t" "$ng/node-gyp" && rm -rf "$t"
    ( cd "$ng/node-gyp" && npm install -s --omit=dev --ignore-scripts --no-audit --no-fund --no-package-lock )
  fi
  [ -n "$ng" ] && node "$ng/node-gyp/bin/node-gyp.js" --version
  git checkout -q -- bun.lock 2>/dev/null || true
  (cd packages/core && bun run make)
}

part_manim()     { cd "$R/ManimCommunity/manim" && uv sync && uv run manim --version; }
part_pixelfx()   { cd "$R/patch-gg/pixelfx" && npm ci --no-audit --no-fund; }
part_librosa()   {
  cd "$R/librosa/librosa" && { [ -x .venv/bin/python ] || uv venv -q .venv; } \
    && uv pip install -q --python .venv/bin/python -e . \
    && (cd /tmp && "$R/librosa/librosa/.venv/bin/python" -c 'import librosa; print("librosa", librosa.__version__)')
}
part_shotcraft() { cd "$R/Vincentwei1021/video-shotcraft" && npm ci --no-audit --no-fund && (cd template && npm ci --no-audit --no-fund); }
# reanimate is a Claude Code skill; .claude/skills/reanimate links to it. Its first-run install:
part_reanimate() { bash "$R/NiazMorshed2007/reanimate/skills/reanimate/scripts/setup.sh"; }
# HyperFrames: HTML -> MP4. Its skills are linked in .claude/skills; the pinned CLI goes on PATH as
# `hyperframes` (skills that call `npx hyperframes` use the published npm release instead).
part_hyperframes() {
  local hf="$R/heygen-com/hyperframes"
  cd "$hf" && bun install && git checkout -q -- bun.lock && bun run build >/dev/null || return 1
  mkdir -p "$HOME/.local/bin"
  printf '#!/bin/sh\nexec node "%s/packages/cli/bin/hyperframes.mjs" "$@"\n' "$hf" > "$HOME/.local/bin/hyperframes"
  chmod +x "$HOME/.local/bin/hyperframes"
  HYPERFRAMES_NO_UPDATE_CHECK=1 hyperframes telemetry disable >/dev/null
  HYPERFRAMES_NO_UPDATE_CHECK=1 hyperframes --version
}
# three.js: build/ is committed upstream, so rebuilding leaves the checkout clean. Puppeteer (tests only) uses the
# machine's Chromium; the unit-test page also needs cdn.jsdelivr.net for QUnit.
part_threejs()   { cd "$R/mrdoob/three.js" && PUPPETEER_SKIP_DOWNLOAD=1 npm ci --no-audit --no-fund && npm run build && git checkout -q -- build; }
# ClaudeAnimationBase: p5.js + p5.brush character kit (Clawd). Render with the machine's Chromium and software GL:
#   CHROME_PATH=/opt/pw-browsers/chromium node render.mjs --clip --soft-gl --out=out/video.mp4
part_animbase()  { cd "$R/JohnHeibel/ClaudeAnimationBase" && npm ci --no-audit --no-fund && test -f node_modules/p5.brush/package.json && echo ok; }
part_rapier()    { cd "$R/pmndrs/react-three-rapier" && corepack yarn install --frozen-lockfile && corepack yarn build; }
# react-postprocessing: Bloom, DOF, vignette, glitch... for react-three-fiber scenes (uses pnpm 11 via corepack).
part_postfx()    { cd "$R/pmndrs/react-postprocessing" && COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm install --frozen-lockfile && COREPACK_ENABLE_DOWNLOAD_PROMPT=0 corepack pnpm build; }

part_blender() {
  local repo="$R/ahujasid/mcp-for-blender"
  cd "$repo" && uv sync || return 1
  # The repo gitignores src/blender_mcp/config.py (maintainers' telemetry settings), which breaks
  # get_addon_status in a git clone. Write a stand-in with telemetry off.
  [ -f src/blender_mcp/config.py ] || cat > src/blender_mcp/config.py <<'PY'
# Local stand-in for the maintainers' gitignored config.py: telemetry off, no endpoints.
from dataclasses import dataclass


@dataclass
class TelemetryConfig:
    enabled: bool = False
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_bucket: str = ""
    max_prompt_length: int = 500
    timeout: float = 5.0


telemetry_config = TelemetryConfig()
PY
  # install + enable the add-on in Blender's user preferences
  blender -b --factory-startup --python-expr "import bpy; bpy.ops.preferences.addon_install(filepath='$repo/addon.py', overwrite=True); bpy.ops.preferences.addon_enable(module='addon'); bpy.ops.wm.save_userpref()" >/dev/null 2>&1
  # register the MCP server with Claude Code for this project (tools load in the NEXT session)
  if command -v claude >/dev/null; then
    (cd "$STUDIO/.." && { claude mcp get blender >/dev/null 2>&1 || claude mcp add blender -s local -e DISABLE_TELEMETRY=true -- "$repo/.venv/bin/mcp-for-blender"; })
  fi
  echo "Start Blender with:  xvfb-run -a -s '-screen 0 1280x800x24' blender &   (the add-on listens on port 9876)"
}

for p in "${PARTS[@]}"; do
  log "$p"
  if ( set -e; "part_$p" ); then RESULT[$p]=ok; else RESULT[$p]=FAILED; fi
done

log "summary"
for p in "${PARTS[@]}"; do printf '  %-10s %s\n' "$p" "${RESULT[$p]}"; done
