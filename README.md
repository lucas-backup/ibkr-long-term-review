# IBKR 每日复盘 · 美股收盘后自动更新

本仓库基于 [free1ze/ibkr-long-term-review](https://github.com/free1ze/ibkr-long-term-review)，新增了无需历史快照的 [Docker 本机部署](PRIVATE.md)。首次运行先校验近期单日账单，再按过去 365 个日历日逐日回填。第一份通过校验的日终持仓和净值作为基准，后续累计成交和损益。中断后可从已对账日期继续。

本机版使用 `run-private.sh` 和 `compose.loopback.yaml`，只在 `127.0.0.1:8792` 提供页面。下方的 Windows 和公网服务器方案仍需私有历史包 `ibkr-seed.tar.gz`。请勿将 Token、账户信息、原始报表、历史包或生成的页面提交到 Git。

## 快速验证

在已安装 Python 3.12 和 IANA 时区数据的环境中执行以下命令。所有测试使用模拟数据，无需登录券商。

```bash
git clone https://github.com/lucas-backup/ibkr-long-term-review.git
cd ibkr-long-term-review
python -B app/test_sync.py
python -B app/test_daily.py
```

## Windows 本机部署（需要历史包）

先将历史包解压到本目录，确认存在 `seed/index.html`、`seed/charts.html` 和 `seed/account.sha256`。按下方说明在 IBKR 建立查询，再双击同目录的「设置自动更新.cmd」。依次填入正式账单 ID、可选的成交确认 ID 和 Token。设置完成自动尝试补拉，报告位于 `runtime/site/current/index.html` 和 `runtime/site/current/charts.html`。独立的历史 CSV 和风险复盘保留原样。

Windows 版使用当前账户的 Python 3.12、tzdata 和任务计划程序。凭据通过当前用户的 DPAPI 加密保存在 %LOCALAPPDATA%\IBKR-Daily\flex.dpapi。同步状态见同目录 status.json。任务 IBKR-Daily-AfterClose 每刻钟在本地判断是否到点，未配置时不发请求。电脑须开机且用户已登录，锁屏不影响。睡眠或关机错过后会在登录或下一次检查时补拉。重设凭据可重新运行配置入口，在任务计划程序中可以停用或删除任务。

## 一次性设置 IBKR

1. 登录 [IBKR 客户端门户](https://www.interactivebrokers.com/sso/Login) → Performance & Reports（或 Reporting）→ Flex Queries → Activity Flex Query 右侧的 ＋。只选原来有持仓的美元主账户，关闭账户别名，不过滤标的。
2. 给查询取名 DailyReview，选下面五个部分，每项勾选全部字段并保存。Trades 选择 Executions，Open Positions 选择 Summary。保留所有资产类型、行权和到期记录，不要只选股票。
   - Trades（交易）
   - Open Positions（未平仓头寸）
   - Change in NAV（净资产变动）
   - Net Asset Value (NAV) Summary in Base（本位币净资产摘要）
   - Mark-to-Market Performance Summary in Base（本位币按市值计价表现）
3. 选 XML。本机 Docker 版可保留 Last 365 Calendar Days，程序会按指定日期逐日请求。使用历史包的部署方式请选择 Last Business Day。日期 YYYYMMDD、时间 HHmmss，日期和时间用分号分隔，美东时间。Continue → Create。记下 Query ID。
4. 在同一页面点 Flex Web Service Configuration 的齿轮，启用并保存 Token。有固定公网出口 IP 时可限制为服务器出口 IP。Token 到期后需要更新。不要把 Token 发到聊天、邮件或命令行参数里。

5. 如需收盘后尽早看到成交，再建一个 Trade Confirmation Flex Query，选同一账户、Trade Confirmations 的 Executions 明细、全部字段和 XML，日期时间格式同上。选当日，程序会按交易日请求。只填 Activity ID 也能自动更新正式报告。[IBKR 的说明](https://www.interactivebrokers.com/support/faq/content/download-trade-confirmation-reports-43883490)指出，成交确认可在交易当天查看，正式账单在次日可用。

[官方查询设置](https://www.ibkrguides.com/clientportal/performanceandstatements/activityflex.htm) · [官方 Token 设置](https://www.interactivebrokers.com/docs/web-api/flex-web-service/client-portal-configuration/enable-and-create-access-token)

## 公网服务器部署（需要历史包）

时间轴下图默认展示现金与负债。历史快照末日取账单现金正负余额及已结算净现金，此前按各币种流水、汇率及账期内不变的期货分区美元余额估算。后续每日使用净资产摘要的 cashLong 和 cashShort，两者缺失或与 cash 无法核对时仅显示净额。现金负余额不代表实际计息借款，也不包含证券空头、应计利息等其他负项。

准备 Linux、Docker Compose v2、Bash、tzdata 和指向该服务器的独立域名。TCP 80 和 443 要能从公网访问，且这两个端口未被占用。已有反向代理请先协调端口和登录验证。将历史快照包放在服务器用户的主目录中。从独立目录开始执行以下命令。

```bash
umask 077
git clone https://github.com/lucas-backup/ibkr-long-term-review.git
cd ibkr-long-term-review
tar -xzf "$HOME/ibkr-seed.tar.gz"
bash install.sh
```

依次填写域名、Activity ID、可选成交确认 ID、Token、是否更新 Yahoo 日线、网页独立密码。密码用 16 至 72 字节的随机字符串。安装程序校验 Caddy 配置和 Compose 配置，运行离线测试，随后启动两个容器。终端出现测试日期属于模拟数据，页面以 IBKR 实际日期为准。

访问 https://你的域名/ ，用户名为 review。使用 HTTPS 和独立密码。先在无痕窗口确认未输入密码时无法看到数据。首次签发证书需要等待，若证书异常请勿输入密码。下列命令应分别返回 401 与 401，登录后才能查看。

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://你的域名/
curl -s -o /dev/null -w '%{http_code}\n' https://你的域名/charts.html
docker compose ps
docker compose logs --tail 30 updater
```

## 更新与维护

- 首次启动立即拉取最新已出具日报。之后按美东时间 16:15 检查，美股提前收盘日为 13:15。常规交易日对应北京时间次日夏令时 04:15、冬令时 05:15。按 [NYSE 交易日历](https://www.nyse.com/markets/hours-calendars) 跳过周末、休市日，已内置 2026 至 2028 年的常规假期与早收市安排。以后按周一至周五常规时间检查，需更新 app/market.py 的假期表。
- 正式账单未到或网络失败，通常每 15 分钟重试。未对账的成交只出现在顶部预览中，正式账单到达后自动替换。页面显示实际对账截止日。Docker 版在服务器上独立运行，不依赖本机或 Codex。
- 逐个工作日补拉，报告按美东日期归档。没有新日报时不重复入账。查询走 IBKR Flex v3，按指定日期补缺。只读取报表，不下单。遇到周末或假日，持仓和净值沿用最近一次已确认的记录。跨年保留累计历史。新记录按成交执行明细计数，历史部分仍按原账单计数。
- 每日核对主账户、期初与上日净值、成交还原数量与日终仓位、证券市值。异常时保留最后校验成功的快照，网页顶部提示。新增期权采用账单日终估值。股票和期权按 MTM 汇总，日损益按现金加证券市值的变化扣除外部资金流计算。收益率按每日资金流估算，可能与 IBKR 报表 TWR 有差异。
- 适配美元股票、ETF、标准 100 股期权和换汇。遇到账单更正、拆股、转仓、赠股、期权事件缺失或不支持的资产导致无法对账时，请先核对，不要手改金额跳过校验。不会重写初始快照的历史记录。重复日报若余额变化需人工复核。
- Yahoo 日线独立可选。配置 `quotes: true` 只请求初始快照中的代码。`"quotes": "replay"` 则按回放中的标的代码（期权取正股）、汇率代码和 QQQ 拉取统一的 2 年日线，不带账户和订单。新行情可以早于正式账单到达，持仓曲线以对账日为限。行情服务不可用时继续显示缓存，不会阻断账单同步。图表的匹配数和基准日期可核查行情是否更新。
- 配置和原始凭据仅保存在服务器 private/，网页只挂载 runtime/site。应限制服务器管理员权限，保护主机与备份。备份 seed、runtime/private 和 private 时使用加密存储。不要把项目目录设为静态网站目录。
- 手动重试用 docker compose restart updater。密钥过期或修改网站密码时重跑 bash install.sh（保留历史）。停止用 docker compose down。日志只输出日期、状态和错误类型。首次完整对账之前，或某次收盘检查后超过 24 小时仍未对账，容器健康检查会报告异常，无外部告警推送。
- 常见错误 1012 是 Token 过期，1013 是出口 IP 受限，1014 是 Query ID 无效，1015 是 Token 无效。看到 missing field 请确认五个部分的字段已经全选。需排查时只分享错误码，不发原始 XML 或 Token。
- [IBKR 报告生成](https://www.interactivebrokers.com/docs/web-api/flex-web-service/using-flex-web-service/generate-the-report) · [报告下载](https://www.interactivebrokers.com/docs/web-api/flex-web-service/using-flex-web-service/retrieve-the-report) · [Caddy HTTPS](https://caddyserver.com/docs/quick-starts/https) · [Caddy 登录验证](https://caddyserver.com/docs/caddyfile/directives/basic_auth)
