#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
for file in seed/index.html seed/charts.html seed/account.sha256; do
  [[ -s "$file" ]] || { echo "缺少 $file。请先在仓库根目录解压私有 ibkr-seed.tar.gz。"; exit 1; }
done
docker compose version >/dev/null
test -f /usr/share/zoneinfo/Asia/Shanghai && test -f /usr/share/zoneinfo/America/New_York || { echo '请先安装 tzdata'; exit 1; }
mkdir -p private runtime/site
chmod 700 private runtime
chmod 755 runtime/site
printf 'OWNER_UID=%s\nOWNER_GID=%s\n' "$(id -u)" "$(id -g)" > .env
read -rp '复盘域名，例如 review.example.com（不带 https://）  ' domain
[[ "$domain" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}$ ]] || { echo '域名格式有误'; exit 1; }
read -rp 'IBKR Activity Flex Query ID  ' query
[[ "$query" =~ ^[0-9]+$ ]] || { echo 'ID 应为数字'; exit 1; }
read -rp 'Trade Confirmation Flex Query ID（可选，收盘后预览成交，回车跳过）  ' preview
[[ -z "$preview" || ( "$preview" =~ ^[0-9]+$ && "$preview" != "$query" ) ]] || { echo '请检查成交确认 ID'; exit 1; }
read -rsp 'Flex Token（输入隐藏）  ' token; echo
[[ "$token" =~ ^[A-Za-z0-9_-]+$ ]] || { echo '请检查 Token'; exit 1; }
read -rp '向 Yahoo 发送历史快照中的代码及统一周期，更新日线？[y/N]  ' quotes
flag=false
if [[ "$quotes" =~ ^[Yy] ]]; then flag=true; fi
read -rsp '网页独立密码（至少 16 位，勿用券商密码）  ' pw; echo
read -rsp '再次输入  ' confirm; echo
[[ "$pw" == "$confirm" ]] && (( $(printf %s "$pw" | wc -c) >= 16 && $(printf %s "$pw" | wc -c) <= 72 )) || { echo '密码不一致或长度须为 16 至 72 字节'; exit 1; }
hash=$(printf '%s' "$pw" | docker run --rm -i --network none caddy:2-alpine caddy hash-password)
unset pw confirm
[[ "$hash" == '$2'* ]] || { echo '密码加密失败'; exit 1; }
sed -e "s|__HOST__|$domain|g" -e "s|__HASH__|$hash|g" Caddyfile.template > private/Caddyfile.new
docker run --rm --network none -v "$PWD/private/Caddyfile.new:/etc/caddy/Caddyfile:ro" caddy:2-alpine caddy validate --config /etc/caddy/Caddyfile
printf '{"query":"%s","token":"%s","quotes":%s,"confirm":"%s"}\n' "$query" "$token" "$flag" "$preview" > private/flex.new
unset token
mv private/flex.new private/flex.json
mv private/Caddyfile.new private/Caddyfile
docker compose config -q
echo '以下为模拟日报自检，不会写入真实交易。'
docker compose run --rm --no-deps updater python -B test_sync.py
docker compose run --rm --no-deps updater python -B -c 'import service,report; s=service.load(); report.render(s,"自检"); print("已载入历史快照至",report.last(s))'
echo '自检已通过，开始启动正式服务。'
docker compose up -d --force-recreate
echo "访问 https://$domain/  用户名 review"
echo "查看首次同步进度  docker compose logs -f updater"
