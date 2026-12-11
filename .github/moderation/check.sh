#!/usr/bin/env bash
# Reads a post on stdin; exits 1 when it tells readers to download and run something.
set -uo pipefail
text=$(tr '`' ' ')
run='\b(iex|invoke-expression|downloadstring|downloadfile|frombase64string|mshta|rundll32|regsvr32|bitsadmin)\b'
run+='|powershell(\.exe)?[^[:cntrl:]]*[[:space:]]-(e|ec|enc|encodedcommand|w|windowstyle)[[:space:]]'
run+='|certutil[^[:cntrl:]]*urlcache'
run+='|(curl|wget)[^|[:cntrl:]]*\|[[:space:]]*(sudo[[:space:]]+)?(ba|z)?sh\b'
run+='|(ba|z)?sh[[:space:]]+(-c[[:space:]]+)?["'"'"']?(<|\$)\((curl|wget)'
run+='|\{[0-9]\}[^[:cntrl:]]*-f[[:space:]]*["'"'"']'
allowed='^(([a-z0-9-]+\.)*(astral\.sh|python\.org|pytorch\.org|microsoft\.com|aka\.ms|nvidia\.com)|github\.com/tarpetos)$'
if grep -Eiq -- "$run" <<<"$text"; then
  hosts=$(grep -Eio 'https?://[^/[:space:]"'"'"')]+(/tarpetos)?' <<<"$text" | sed -E 's#^https?://##I' | tr 'A-Z' 'a-z' | sort -u)
  if [ -n "$hosts" ] && ! grep -Evq "$allowed" <<<"$hosts"; then
    exit 0
  fi
  echo "download-and-run command"
  exit 1
fi
if grep -Eiq '\.(zip|rar|7z|exe|msi|scr)\b' <<<"$text" && grep -Eiq '\b(password|pass|pwd)[[:space:]]*[:=-]' <<<"$text"; then
  echo "file with a password"
  exit 1
fi
exit 0
