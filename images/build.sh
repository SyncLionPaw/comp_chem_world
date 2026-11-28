#!/bin/bash
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"
FORCE=false
CLAUDE_CODE_VERSION="${CLAUDE_CODE_VERSION:-2.1.317}"
CODEX_VERSION="${CODEX_VERSION:-0.172.0}"

while getopts "f" opt; do
    case $opt in
        f) FORCE=true ;;
        *) echo "Usage: $0 [-f]" >&2; exit 1 ;;
    esac
done

ensure_uv() {
    local uv_arch
    case "$(uname -m)" in
        x86_64) uv_arch="x86_64" ;;
        arm64 | aarch64) uv_arch="aarch64" ;;
        *) echo "unsupported host arch for uv: $(uname -m)" >&2; exit 1 ;;
    esac
    if [ -x "$DIR/base/uv" ] && [ "$(cat "$DIR/base/uv.arch" 2>/dev/null || true)" = "$uv_arch" ]; then
        return
    fi
    echo "=== Downloading uv (${uv_arch}) into base/ ==="
    tmp="$(mktemp -d)"
    curl -LsSf "https://github.com/astral-sh/uv/releases/latest/download/uv-${uv_arch}-unknown-linux-gnu.tar.gz" \
        | tar -xz -C "$tmp"
    mv "$tmp"/uv-${uv_arch}-unknown-linux-gnu/uv "$DIR/base/uv"
    chmod +x "$DIR/base/uv"
    echo "$uv_arch" > "$DIR/base/uv.arch"
    rm -rf "$tmp"
}

ensure_codex() {
    local asset stamp
    case "$(uname -m)" in
        x86_64) asset="codex-x86_64-unknown-linux-musl.tar.gz" ;;
        arm64 | aarch64) asset="codex-aarch64-unknown-linux-musl.tar.gz" ;;
        *) echo "unsupported host arch for codex: $(uname -m)" >&2; exit 1 ;;
    esac
    stamp="${CODEX_VERSION}:${asset}"
    if [ -f "$DIR/base/codex.tgz" ] && [ "$(cat "$DIR/base/codex.stamp" 2>/dev/null || true)" = "$stamp" ]; then
        return
    fi
    echo "=== Downloading Codex ${CODEX_VERSION} (${asset}) into base/ ==="
    # Prefer a GitHub release mirror when direct githubusercontent is slow.
    local url="https://github.com/openai/codex/releases/download/rust-v${CODEX_VERSION}/${asset}"
    local mirror="${CODEX_DOWNLOAD_MIRROR:-https://ghfast.top/}${url}"
    if ! curl -fL --retry 3 --retry-delay 2 "$mirror" -o "$DIR/base/codex.tgz"; then
        echo "mirror failed; trying GitHub directly" >&2
        curl -fL --retry 5 --retry-delay 2 "$url" -o "$DIR/base/codex.tgz"
    fi
    echo "$stamp" > "$DIR/base/codex.stamp"
}

ensure_python_standalone() {
    local host_arch release_arch manifest stamp_file stamp line ver tag fname url dest
    case "$(uname -m)" in
        x86_64) host_arch="x86_64"; release_arch="x86_64" ;;
        arm64 | aarch64) host_arch="aarch64"; release_arch="aarch64" ;;
        *) echo "unsupported host arch for python-standalone: $(uname -m)" >&2; exit 1 ;;
    esac
    manifest="$DIR/base/python-standalone.manifest"
    stamp_file="$DIR/base/python-standalone.stamp"
    stamp="${host_arch}:$(sha256sum "$manifest" | awk '{print $1}')"
    if [ -f "$stamp_file" ] && [ "$(cat "$stamp_file")" = "$stamp" ] \
        && [ -d "$DIR/base/python-standalone" ]; then
        return
    fi
    echo "=== Fetching python-build-standalone (${host_arch}) into base/python-standalone/ ==="
    rm -rf "$DIR/base/python-standalone"
    mkdir -p "$DIR/base/python-standalone"
    while read -r line; do
        case "$line" in
            '' | \#*) continue ;;
        esac
        ver="${line%% *}"
        tag="${line##* }"
        fname="cpython-${ver}+${tag}-${release_arch}-unknown-linux-gnu-install_only_stripped.tar.gz"
        dest="$DIR/base/python-standalone/${tag}/${fname}"
        mkdir -p "$(dirname "$dest")"
        url="https://github.com/astral-sh/python-build-standalone/releases/download/${tag}/${fname}"
        echo "  <- ${fname}"
        if [ -n "${CCW_PYTHON_MIRROR_DIR:-}" ] && [ -f "${CCW_PYTHON_MIRROR_DIR}/${tag}/${fname}" ]; then
            cp -a "${CCW_PYTHON_MIRROR_DIR}/${tag}/${fname}" "$dest"
            continue
        fi
        if ! curl -fL --retry 5 --retry-delay 2 "$url" -o "$dest"; then
            local ghfast="${CODEX_DOWNLOAD_MIRROR:-https://ghfast.top/}${url}"
            curl -fL --retry 5 --retry-delay 2 "$ghfast" -o "$dest"
        fi
    done <"$manifest"
    echo "$stamp" >"$stamp_file"
}

docker_build() {
    local tag="$1"
    local context="$2"
    shift 2
    local args=(--network=host)
    if [ -n "${http_proxy:-}${HTTP_PROXY:-}" ]; then
        local hp="${http_proxy:-$HTTP_PROXY}"
        local hsp="${https_proxy:-${HTTPS_PROXY:-$hp}}"
        # Clash on the host listens on 127.0.0.1; --network=host makes that reachable.
        args+=(--build-arg "HTTP_PROXY=$hp")
        args+=(--build-arg "HTTPS_PROXY=$hsp")
        args+=(--build-arg "http_proxy=$hp")
        args+=(--build-arg "https_proxy=$hsp")
    fi
    args+=("$@")
    docker build "${args[@]}" -t "$tag" "$context"
}

build() {
    ensure_uv
    ensure_codex
    ensure_python_standalone

    echo "=== Current comp-chem-world images ==="
    docker images | grep -E "comp-chem-world|REPOSITORY" || true
    echo ""

    if [ "$FORCE" = true ]; then
        echo "=== Removing old images ==="
        docker rmi -f comp-chem-world-base-chem 2>/dev/null || true
        docker rmi -f comp-chem-world-base 2>/dev/null || true
        echo ""
    fi

    echo "=== Building comp-chem-world-base (CLAUDE_CODE_VERSION=${CLAUDE_CODE_VERSION}, CODEX_VERSION=${CODEX_VERSION}) ==="
    docker_build comp-chem-world-base "$DIR/base" \
        --build-arg "CLAUDE_CODE_VERSION=${CLAUDE_CODE_VERSION}" \
        --build-arg "CODEX_VERSION=${CODEX_VERSION}"

    echo ""
    echo "=== Building comp-chem-world-base-chem ==="
    docker_build comp-chem-world-base-chem "$DIR/chem"

    echo ""
    echo "=== Done ==="
    docker images | grep comp-chem-world-base
}

build
