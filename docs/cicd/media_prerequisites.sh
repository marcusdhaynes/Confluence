#!/usr/bin/env bash
set -euo pipefail
packages=(ffmpeg libopus0 mpv)
installed() {
  local package
  for package in "${packages[@]}"; do
    dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -qx 'install ok installed' || return 1
  done
  command -v ffmpeg >/dev/null && command -v mpv >/dev/null
}
if ! installed; then
  apt_options=(-o Acquire::Retries=2 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20)
  sudo apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update
  sudo env DEBIAN_FRONTEND=noninteractive apt-get "${apt_options[@]}" install -y "${packages[@]}"
fi
installed
ffmpeg -version
mpv --version
dpkg-query -W "${packages[@]}"
