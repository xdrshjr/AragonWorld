#!/usr/bin/env bash
# 单源 HTTPS 网关安装脚本：把 deploy/gateway.conf 渲染后装进宿主机 nginx，
# 必要时先用 ACME webroot 申请 Let's Encrypt 证书，再 nginx -t 并 reload。
#
# 用法：
#   sudo bash deploy/gateway.sh              # 安装/更新网关
#   bash deploy/gateway.sh --check-only      # 只校验依赖与环境，不改任何文件
#
# 前提：域名 A 记录已指向本机；已按 deploy/README.md 起好七个容器；
# 80/443 已放行；本机已装 nginx 与 certbot（apt install nginx certbot）。

set -euo pipefail

# ==================== 可配置参数（改这里即可） ====================

# ---- 域名与证书 ----
DOMAIN="${DOMAIN:-aragonworld.online}"          # 主域名
WWW_DOMAIN="${WWW_DOMAIN:-www.$DOMAIN}"         # www 域名，留空则不分流
CERTBOT_EMAIL="${CERTBOT_EMAIL:-admin@$DOMAIN}" # 证书到期提醒邮箱
CERT_NAME="${CERT_NAME:-$DOMAIN}"               # /etc/letsencrypt/live/<CERT_NAME>
WEBROOT="${WEBROOT:-/var/www/certbot}"          # ACME 校验目录

# ---- 网关配置来源 ----
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF_SRC="${CONF_SRC:-$SCRIPT_DIR/gateway.conf}"
SITE_AVAILABLE="${SITE_AVAILABLE:-/etc/nginx/sites-available}"
SITE_ENABLED="${SITE_ENABLED:-/etc/nginx/sites-enabled}"
SITE_NAME="${SITE_NAME:-$DOMAIN}"

# ---- 上游（compose 发布到宿主机的回环端口） ----
UPSTREAM="${UPSTREAM:-127.0.0.1}"
PLAY_PORT="${PLAY_PORT:-18080}"
ADMIN_PORT="${ADMIN_PORT:-18081}"
API_PORT="${API_PORT:-18082}"
GAME_PORT="${GAME_PORT:-18083}"
ASSETS_PORT="${ASSETS_PORT:-18084}"

# ---- 模式开关 ----
CHECK_ONLY=0

for arg in "$@"; do
  case "$arg" in
    --check-only) CHECK_ONLY=1 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "未知参数: $arg（可用: --check-only, --help）" >&2; exit 2 ;;
  esac
done

# ==================== 启动横幅 ====================
echo "== 单源 HTTPS 网关 =="
echo "域名        : $DOMAIN"
echo "www         : ${WWW_DOMAIN:-（不分流）}"
echo "证书        : /etc/letsencrypt/live/$CERT_NAME"
echo "ACME webroot: $WEBROOT"
echo "配置来源    : $CONF_SRC"
echo "站点文件    : $SITE_AVAILABLE/$SITE_NAME"
echo "上游        : $UPSTREAM play=$PLAY_PORT admin=$ADMIN_PORT api=$API_PORT game=$GAME_PORT assets=$ASSETS_PORT"
echo "模式        : $([ "$CHECK_ONLY" = 1 ] && echo '只校验（--check-only）' || echo '安装/更新')"

# ==================== 环境校验 ====================
for tool in nginx certbot; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "缺少 $tool：先 apt-get install -y nginx certbot" >&2
    exit 1
  }
done
[ -f "$CONF_SRC" ] || { echo "找不到配置模板: $CONF_SRC" >&2; exit 1; }

if [ "$CHECK_ONLY" = 0 ] && [ "$(id -u)" != 0 ]; then
  echo "需要 root 运行（或用 --check-only）" >&2
  exit 1
fi

# ==================== 渲染配置 ====================
SHARD_PORTS="${SHARD_PORTS:-shard-2:18093,shard-3:18103}"
BAY_ROOMS="${BAY_ROOMS:-}"

# 生成每条分线（非主线路）的 location 块；房间名白名单 ^[a-z0-9-]{1,32}$。
# 端口优先取 SHARD_PORTS（room:port,...），未登记的从 18093 起顺序推算。
shard_blocks() {
  python3 - "$BAY_ROOMS" "$SHARD_PORTS" "$UPSTREAM" "$CONF_SRC" <<'PY'
import re, sys
rooms, ports, upstream, conf = sys.argv[1:5]
port_map = {}
for item in ports.split(','):
    if ':' in item:
        name, port = item.split(':', 1)
        port_map[name.strip()] = port.strip()
blocks = []
names = [r.split(':', 1)[0].strip() for r in rooms.split(',') if r.strip()]
for idx, room in enumerate(names):
    if idx == 0:
        continue  # 主线路走 /ws/ 块
    if not re.match(r'^[a-z0-9-]{1,32}$', room):
        sys.stderr.write('非法线路名: ' + room + '\n')
        sys.exit(1)
    port = port_map.get(room) or str(18093 + idx - 1)
    blocks.append('    location /ws/town/' + room + ' {\n'
        '        proxy_pass http://' + upstream + ':' + port + ';\n'
        '        proxy_http_version 1.1;\n'
        '        proxy_set_header Host $host;\n'
        '        proxy_set_header X-Real-IP $remote_addr;\n'
        '        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n'
        '        proxy_set_header X-Forwarded-Proto $scheme;\n'
        '        proxy_set_header Upgrade $http_upgrade;\n'
        '        proxy_set_header Connection "upgrade";\n'
        '        proxy_connect_timeout 5s;\n'
        '        # WebSocket 长连接：必须显式 1h，且不依赖默认值\n'
        '        proxy_read_timeout 1h;\n'
        '        proxy_send_timeout 1h;\n'
        '        proxy_buffering off;\n'
        '    }')
text = open(conf, encoding='utf-8').read()
if '__GAME_SHARD_LOCATIONS__' not in text:
    sys.stderr.write('模板缺少 __GAME_SHARD_LOCATIONS__ 占位符\n')
    sys.exit(1)
print('\n'.join(blocks) if blocks else '    # no shard locations', end='')
PY
}

render() {
  SHARD_BLOCKS="$(shard_blocks)"
  python3 - "$CONF_SRC" "$SHARD_BLOCKS" \
    "__DOMAIN__=$DOMAIN" \
    "__WWW_DOMAIN__=$WWW_DOMAIN" \
    "__WEBROOT__=$WEBROOT" \
    "__CERT_NAME__=$CERT_NAME" \
    "__UPSTREAM__=$UPSTREAM" \
    "__PLAY_PORT__=$PLAY_PORT" \
    "__ADMIN_PORT__=$ADMIN_PORT" \
    "__API_PORT__=$API_PORT" \
    "__GAME_PORT__=$GAME_PORT" \
    "__ASSETS_PORT__=$ASSETS_PORT" <<'PY'
import sys
text = open(sys.argv[1], encoding='utf-8').read()
text = text.replace('__GAME_SHARD_LOCATIONS__', sys.argv[2])
for pair in sys.argv[3:]:
    key, value = pair.split('=', 1)
    text = text.replace(key, value)
sys.stdout.write(text)
PY
}

# 占位符没替换干净就中止，避免把坏配置装进 nginx
RENDERED="$(render)"
LEFT="$(printf '%s\n' "$RENDERED" | grep -v '^\s*#' | grep -n '__[A-Z_]*__' || true)"
if [ -n "$LEFT" ]; then
  echo "渲染后仍有未替换的占位符：" >&2
  printf '%s\n' "$LEFT" >&2
  exit 1
fi

if [ "$CHECK_ONLY" = 1 ]; then
  echo "校验通过（未改动任何文件）。render 输出前 3 行："
  printf '%s\n' "$RENDERED" | sed -n '1,3p'
  ss -tlnp 2>/dev/null | grep -E ':(80|443)\b' \
    || echo "提示：80/443 当前没有监听（nginx 尚未启动或配置未装）"
  exit 0
fi

# ==================== 证书：不存在则先 bootstrap ====================
CERT_DIR="/etc/letsencrypt/live/$CERT_NAME"
if [ ! -f "$CERT_DIR/fullchain.pem" ]; then
  echo "== 证书不存在，先写入 ACME 校验用的临时配置 =="
  mkdir -p "$WEBROOT"
  cat > "$SITE_AVAILABLE/$SITE_NAME" <<CONF
server {
    listen 80;
    listen [::]:80;
    server_name $DOMAIN $WWW_DOMAIN;

    location /.well-known/acme-challenge/ {
        root $WEBROOT;
    }

    location / {
        return 200 "gateway bootstrap\n";
        add_header Content-Type text/plain;
    }
}
CONF
  ln -sf "$SITE_AVAILABLE/$SITE_NAME" "$SITE_ENABLED/$SITE_NAME"
  nginx -t
  systemctl reload nginx

  echo "== 申请 Let's Encrypt 证书 =="
  args=(certonly --webroot -w "$WEBROOT" -d "$DOMAIN"
        --agree-tos -m "$CERTBOT_EMAIL" --non-interactive
        --deploy-hook "systemctl reload nginx")
  [ -n "$WWW_DOMAIN" ] && args+=(-d "$WWW_DOMAIN")
  certbot "${args[@]}"
else
  echo "== 证书已存在，跳过签发 =="
fi

# ==================== 安装完整 HTTPS 配置 ====================
mkdir -p "$WEBROOT"
render > "$SITE_AVAILABLE/$SITE_NAME"
ln -sf "$SITE_AVAILABLE/$SITE_NAME" "$SITE_ENABLED/$SITE_NAME"
# Ubuntu 默认站点占 80 的 default_server，摘掉符号链接（保留原文件）
[ -L "$SITE_ENABLED/default" ] && rm -f "$SITE_ENABLED/default"

nginx -t
systemctl reload nginx

echo "== 完成 =="
ss -tlnp 2>/dev/null | grep -E ':(80|443)\b' || true
echo "验证："
echo "  curl -I https://$DOMAIN/"
echo "  curl -s https://$DOMAIN/api/health"
