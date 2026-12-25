#!/bin/bash
# Gagalkan bila berkas rahasia atau data pribadi ikut ter-track di git. Jalan di make check, pre-commit, dan CI. Kredensial di seluruh riwayat
# diperiksa terpisah oleh gitleaks di CI (.github/gitleaks.toml).
# Kata pribadi Anda sendiri (nama situs, klien, host, IP) tulis satu per baris di .git/info/private-words: berkas itu tidak pernah ikut ter-commit.
cd "$(dirname "$0")/.."
bad=0
if git rev-parse --git-dir >/dev/null 2>&1; then
  files=$(git ls-files --cached --others --exclude-standard)  # termasuk berkas baru yang belum di-add
  words=$(git rev-parse --git-path info/private-words)
else
  files=$(find . -type f -not -path './ui/node_modules/*' -not -path './.git/*' | sed 's|^\./||')
  words=""
fi
hit=$(echo "$files" | grep -E '(^|/)(db\.env|\.env|\.coverage|\.DS_Store|.*\.(db|db-wal|db-shm|sqlite3?|pem|key|p12|age|pyc)|id_(rsa|ed25519|ecdsa)[^/]*)$|\.bak(\.|$)' || true)
[ -n "$hit" ] && { echo "tracked files that must not be in the repo:"; echo "$hit"; bad=1; }
# grep -a: berkas biner ikut dibaca (.coverage pernah lolos dengan ratusan path rumah). Gambar panduan memuat data tiruan, diperiksa mata.
scan=$(echo "$files" | grep -vE '^(ui/node_modules|ui/pnpm-lock|go\.sum|docs/screenshots/|scripts/check-secrets\.sh|\.pre-commit)')
pat='/Users/[A-Za-z0-9._-]+/|tail[0-9a-f]{4,}\.ts\.net|\b100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}\b|[A-Za-z0-9._%+-]+@(gmail|yahoo|outlook|hotmail|icloud|proton|protonmail)\.[a-z]+'
# yang dikecualikan adalah COCOKANNYA (IP contoh 100.64.0.x, batas atas rentang 100.127.255.254, path contoh), bukan seluruh barisnya
hit=$(echo "$scan" | xargs grep -noaE "$pat" /dev/null 2>/dev/null | grep -avE ':(100\.64\.0\.[0-9]+|100\.100\.[0-9]+\.[0-9]+|100\.127\.255\.254|/Users/(someuser|admin|example|user)/)$' | head -10 || true)
[ -n "$hit" ] && { echo "possible personal data (home path / tailnet host / tailnet IP / email):"; echo "$hit" | cut -c1-160; bad=1; }
if [ -s "$words" ]; then
  hit=$(echo "$scan" | xargs grep -noaiwFf "$words" /dev/null 2>/dev/null | head -10 || true)
  [ -n "$hit" ] && { echo "personal words from $words:"; echo "$hit" | cut -c1-160; bad=1; }
fi
[ $bad = 0 ] && echo "secrets: clean"
exit $bad
