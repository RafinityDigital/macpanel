#!/bin/bash
MP="${MACPANEL_HOME:-$HOME/MacPanel}"
# Add/remove a dev website in nginx. Domain <name>.<TLD> (TLD from ~/MacPanel/server/tld).
#   addsite.sh api 3000                  -> https://api.lab     -> reverse proxy 127.0.0.1:3000 (websocket OK)
#   addsite.sh landing ~/MacPanel/wwwroot/x/y   -> https://landing.lab -> static files from the directory
#   addsite.sh app ~/MacPanel/wwwroot/x/y/public --php 8.4  -> PHP/Laravel site (FPM version 8.3|8.4|8.5, front controller index.php)
#   addsite.sh blog ~/MacPanel/wwwroot/x --apache [--php 8.4]  -> served by Apache (.htaccess) on 127.0.0.1:8080, nginx is only the TLS proxy
#   ... --wildcard                       -> server_name <name>.lab and *.<name>.lab (multi-tenant); mkcert certificate for both
#   addsite.sh --remove <name>           -> remove the site + its certificate (the wildcard too, one conf one certificate)
#   addsite.sh --list                    -> list the sites
# The certificate of each site is made by mkcert. The config is tested (nginx -t); on failure everything is undone automatically.
set -euo pipefail
B="${MACPANEL_BREW_PREFIX:-/opt/homebrew}"   # only the tests change it
export PATH="$B/bin:$PATH"
W="$MP/server"; N="$W/nginx"; C="$B/etc/nginx/certs"
TLD=$(tr -d '[:space:]' < "$W/tld")
LAB="$W/scripts/macpanel"; [ -e "$LAB" ] || LAB="$W/scripts/lab"   # this script can be newer than that link, for a moment during an update from 1.9.x

stop() { echo "$1"; exit 1; }

valid_name() { [[ "$1" =~ ^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$ ]] || stop "nama situs tidak valid: huruf kecil, angka, tanda hubung, 1-40 karakter"; }

# Reload nginx if it is running; the result for the caller to print is in $NOTE.
reload() {
  NOTE="catatan: nginx belum jalan (brew services start nginx)"
  if pgrep -f 'nginx: master' >/dev/null; then nginx -s reload || return 1; NOTE="OK, nginx reload"; fi
}

# Test the whole config; the reason why nginx refuses it is in $WHY.
nginx_ok() {
  WHY=$(nginx -t -c "$N/nginx.conf" 2>&1) && return 0
  WHY=$(printf '%s\n' "$WHY" | grep -iE 'emerg|error' | head -3) || true
  return 1
}

# The real path of a folder. It is written without quotes in the `root` directive, so characters that are special to nginx are refused here.
folder() {
  local d special="[[:space:];{}\"'\\\$#]"
  d=$(cd "${1/#\~/$HOME}" 2>/dev/null && pwd) || { echo "folder tidak ada: $1"; return 1; }
  [[ ! "$d" =~ $special ]] || { echo "jalur folder memuat spasi atau karakter khusus, ganti nama foldernya dulu: $d"; return 1; }
  echo "$d"
}

case "${1:-}" in
  --list)
    for f in "$N"/sites/*.conf "$N"/sites/*.conf.disabled; do
      [ -f "$f" ] || continue
      f="${f##*/}"; case "$f" in *.disabled) echo "${f%.conf.disabled}.$TLD (dijeda)";; *) echo "${f%.conf}.$TLD";; esac
    done | sort
    exit 0;;
  --remove)
    valid_name "${2:-}"
    FOUND=0
    for f in "$N/sites/$2.conf" "$N/sites/$2.conf.disabled" "$C/$2.$TLD.pem" "$C/$2.$TLD-key.pem" "$W/apache/sites/$2.conf"; do
      if [ -e "$f" ]; then FOUND=1; fi
    done
    [ "$FOUND" = 1 ] || stop "situs '$2' tidak ada"
    rm -f "$N/sites/$2.conf" "$N/sites/$2.conf.disabled" "$C/$2.$TLD.pem" "$C/$2.$TLD-key.pem"
    "$LAB" apache site-remove "$2" >/dev/null 2>&1 || true
    echo "dihapus: $2.$TLD"
    nginx_ok || stop "nginx BELUM dimuat ulang karena config lain tidak valid: $WHY"
    reload || stop "nginx BELUM dimuat ulang (reload gagal); ulangi: macpanel nginx reload"
    echo "$NOTE"; exit 0;;
esac

PHPV=""; WP=0; WC=0; AP=0; SPA=0; SOCK=""; RULES=""; ARGS=()
# --sock, --rules and --spa are for `macpanel preview`: the PHP of a test copy has a socket of its own, and the password and access list of its parent are in
# its config from the very first moment.
while [ $# -gt 0 ]; do case "$1" in --php) [ $# -gt 1 ] || stop "--php butuh versi, mis. 8.3"; PHPV="$2"; shift 2;; --wordpress) WP=1; shift;; --wildcard) WC=1; shift;; --apache) AP=1; shift;; --spa) SPA=1; shift;; --sock) [ $# -gt 1 ] || stop "--sock butuh jalur"; SOCK="$2"; shift 2;; --rules) { [ $# -gt 1 ] && [ -f "$2" ]; } || stop "--rules butuh berkas"; RULES=$(cat "$2"); shift 2;; *) ARGS+=("$1"); shift;; esac; done
set -- ${ARGS[@]+"${ARGS[@]}"}
if [ -n "$PHPV" ]; then
  [[ "$PHPV" =~ ^[0-9]{1,2}\.[0-9]{1,2}$ ]] || { echo "--php berformat mayor.minor, mis. 8.3"; exit 1; }
  if [ -z "$SOCK" ]; then SOCK="/opt/homebrew/var/run/php-fpm-dev-$PHPV.sock"
  else [[ "$SOCK" =~ ^/[A-Za-z0-9._/@-]+/php-fpm-dev-[0-9.]+\.sock$ ]] || stop "--sock tidak valid"; fi
  [ -S "$SOCK" ] || { echo "FPM $PHPV belum jalan (brew services start php@$PHPV)"; exit 1; }
fi
NAME="${1:-}"; TARGET="${2:-}"
valid_name "$NAME"
[ -n "$TARGET" ] || { echo "pakai: addsite.sh <nama> <port|direktori>"; exit 1; }
HOST="$NAME.$TLD"; F="$N/sites/$NAME.conf"
SN="$HOST"; MKNAMES=("$HOST")
if [ "$WC" = 1 ]; then SN="$HOST *.$HOST"; MKNAMES=("$HOST" "*.$HOST"); fi
[ -e "$F" ] && { echo "sudah ada: $F (hapus dulu dengan --remove $NAME)"; exit 1; }
[ -e "$F.disabled" ] && { echo "situs $HOST sedang dijeda ($F.disabled); aktifkan atau hapus dulu"; exit 1; }
# A name that is already an extra domain of another site: nginx only warns and then ignores the second block, so the new site would never open.
for f in "$N"/sites/*.conf "$N"/sites/*.conf.disabled; do
  [ -f "$f" ] || continue
  if sed -n 's/^[[:space:]]*server_name[[:space:]]*\([^;]*\);.*/\1/p' "$f" | tr -s '[:space:]' '\n' | grep -xF "$HOST" >/dev/null; then
    f=$(basename "$f"); stop "$HOST sudah dipakai sebagai domain tambahan situs ${f%%.conf*}; lepaskan dulu di sana"
  fi
done

# From here on files are written. Stopping anywhere before nginx has loaded the new config (refused, reload failed, mkcert failed, interrupted) removes
# everything this command created: a broken config left behind makes nginx refuse ALL later changes and keeps it from starting after a reboot.
DONE=0
undo() {
  local code=$?
  trap - EXIT
  if [ "$DONE" = 0 ]; then
    rm -f "$F" "$C/$HOST.pem" "$C/$HOST-key.pem"
    if [ "$AP" = 1 ]; then "$LAB" apache site-remove "$NAME" >/dev/null 2>&1 || true; fi
  fi
  exit "$code"
}
trap undo EXIT
trap 'exit 143' TERM HUP PIPE; trap 'exit 130' INT

if [ "$AP" = 1 ]; then
  [[ ! "$TARGET" =~ ^[0-9]+$ ]] || { echo "--apache butuh direktori, bukan port"; exit 1; }
  [ "$WP" = 0 ] || { echo "--apache tidak digabung dengan --wordpress (WordPress memakai nginx)"; exit 1; }
  [ -x /opt/homebrew/opt/httpd/bin/httpd ] || { echo "Apache belum terpasang (macpanel app install httpd)"; exit 1; }
  DIR=$(folder "$TARGET") || stop "$DIR"
  "$LAB" apache site-add "$NAME" "$HOST" "$DIR" ${PHPV:+--php "$PHPV"} || { echo "vhost Apache gagal"; exit 1; }
  LOC=$(printf 'client_max_body_size 64m;\n    location ~ /\\.(?!well-known) { return 404; }\n    location / {\n        include %s/snippets/proxy.conf;\n        proxy_pass http://127.0.0.1:8080;\n    }' "$N")
  pgrep -f 'httpd -f' >/dev/null || echo "catatan: Apache belum jalan (nyalakan dari Aplikasi atau: macpanel service start httpd)"
elif [ -n "$PHPV" ]; then
  [[ ! "$TARGET" =~ ^[0-9]+$ ]] || { echo "--php butuh direktori, bukan port"; exit 1; }
  DIR=$(folder "$TARGET") || stop "$DIR"
  if [ "$WP" = 1 ]; then
    LOC=$(printf 'root %s;\n    index index.php index.html;\n    client_max_body_size 64m;\n    location / { try_files $uri $uri/ /index.php?$args; }\n    location ~ /\\.(?!well-known) { return 404; }\n    location ~ \\.php$ {\n        try_files $uri =404;\n        fastcgi_split_path_info ^(.+\\.php)(/.+)$;\n        fastcgi_pass unix:%s;\n        include /opt/homebrew/etc/nginx/fastcgi_params;\n        fastcgi_param SCRIPT_FILENAME $realpath_root$fastcgi_script_name;\n        fastcgi_param PATH_INFO $fastcgi_path_info;\n        fastcgi_param HTTPS on;\n        fastcgi_read_timeout 120s;\n    }' "$DIR" "$SOCK")
  else
  LOC=$(printf 'root %s;\n    index index.php index.html;\n    client_max_body_size 64m;\n    location / { try_files $uri $uri/ /index.php?$query_string; }\n    location ~ /\\.(?!well-known) { return 404; }\n    location ~ ^/index\\.php(/|$) {\n        fastcgi_split_path_info ^(.+\\.php)(/.+)$;\n        fastcgi_pass unix:%s;\n        include /opt/homebrew/etc/nginx/fastcgi_params;\n        fastcgi_param SCRIPT_FILENAME $realpath_root$fastcgi_script_name;\n        fastcgi_param PATH_INFO $fastcgi_path_info;\n        fastcgi_param HTTPS on;\n        fastcgi_read_timeout 120s;\n    }\n    location ~ \\.php$ { return 404; }' "$DIR" "$SOCK")
  fi
elif [[ "$TARGET" =~ ^[0-9]+$ ]]; then
  PROXY=proxy.conf
  if [ "$NAME" = panel ] && [ -f "$N/snippets/panel_proxy.conf" ]; then PROXY=panel_proxy.conf; fi   # a longer timeout
  LOC=$(printf 'location / {\n        include %s/snippets/%s;\n        proxy_pass http://127.0.0.1:%s;\n    }' "$N" "$PROXY" "$TARGET")
else
  DIR=$(folder "$TARGET") || stop "$DIR"
  LOC=$(printf 'root %s;\n    index index.html;\n    location ~ /\\.(?!well-known) { return 404; }\n    location / { try_files $uri $uri/ %s; }' "$DIR" "$([ "$SPA" = 1 ] && echo /index.html || echo =404)")
fi

# The panel was reinstalled: the list of devices that may open it still exists, so it is used again. Without this every device on the tailnet could open it.
ALLOW=tailnet_only.conf
if [ "$NAME" = panel ] && [ -f "$N/snippets/panel_devices.conf" ]; then ALLOW=panel_devices.conf; fi

mkdir -p "$C"; chmod 700 "$C"   # new Mac: Homebrew does not create this folder
WHY=$( (cd "$C" && mkcert -cert-file "$HOST.pem" -key-file "$HOST-key.pem" "${MKNAMES[@]}") 2>&1 ) || stop "mkcert gagal: $(printf '%s' "$WHY" | tail -n 2 | tail -c 200)"
chmod 600 "$C/$HOST-key.pem"

cat > "$F" <<EOF
server {
    listen 80; listen [::]:80;
    server_name $SN;
    include $N/snippets/$ALLOW;
    return 301 https://\$host\$request_uri;
}
server {
    listen 443 ssl; listen [::]:443 ssl;
    http2 on;
    server_name $SN;
${RULES:+$RULES
}    include $N/snippets/$ALLOW;
    ssl_certificate     $C/$HOST.pem;
    ssl_certificate_key $C/$HOST-key.pem;
    $LOC
}
EOF

nginx_ok || { echo "config tidak valid, dibatalkan:"; stop "$WHY"; }
reload || stop "nginx tidak mau dimuat ulang, dibatalkan"
DONE=1
echo "$NOTE"; echo "https://$HOST"
