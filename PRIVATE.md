# 本机 Docker 部署

此部署使用独立目录和 compose.loopback.yaml。保留旧预览、历史和原有私密配置。请勿用默认 compose.yaml 启动，默认配置会绑定公网端口。

先检查代码和离线测试。FLEX_CONFIG 指向已有的单账户 JSON 配置，包含字符串 query 和 token。不要在命令行写 Token。使用全新的 runtime/daily 目录，避免混入预览数据。已有状态会从上次成功对账的日期续传。

```sh
export FLEX_CONFIG=/absolute/path/to/private/flex.json
sh run-private.sh test
sh run-private.sh verify
sh run-private.sh backfill
sh run-private.sh start
sh run-private.sh status
```

verify 用明确日期取近期单日 XML，核对净值、持仓、MTM 并试渲染，成功时显示 DAILY_OK。也可离线运行 python3.12 app/preflight.py /path/to/single-day.xml。若原有查询的交易区段输出了非执行级别的 Trade，改用仅执行。保留仓位总结和 MTM 的逐标的字段。

账户有股票赠与时，在同一份查询里选择「股票赠与活动」全部字段，保留现金报告的本位币汇总、净值变动的 grantActivity、持仓合约 ID 和 MTM 的前收与收盘数量。程序把 Stock Award Grant 单独计入持仓变动，计算回报时扣除赠与价值。对于已计入期初仓位的股票，Stock Award Vesting 和 Withholding 需按合约、授予日及归属日配对，只将代扣数量和价值计入变动，避免重复增加持仓。若赠与明细缺失、同一合约有多笔无法区分的赠与，或数量、金额与账单不符，回填会暂停核查。

外汇成交可能在下一交易日入账。请保留 Statement of Funds 的明细和 Cash Report 的本位币汇总。对于跨日入账，支持上一交易日成交，以及美东时间周日 17 点起成交、周一入账的记录，即使该周一美股休市。每笔都必须按交易编号、账户、合约、方向、数量和价格唯一匹配资金流水。核对期初和期末现金后，保留原成交时间，按账单日入账。出现疑似重复成交或更正时暂停核查。

backfill 在美东已到期交易日向前取 365 个日历日，逐工作日拉取，保存至 runtime/daily/private。第一份账单日终作为期初，收益、成交从下一个报表日累计。若起点为休市日，从窗口内首个交易日开始。默认只从 IBKR 取数，不请求外部行情。首次回填可能需要一小时以上。退出码 2 表示最近日报尚未发布，稍后再次运行。若中间有缺失或对账不通过，保留进度，先排查缺失日期或公司行动。不得跳过交易日或修改真实账面余额来通过检查。

start 在回填通过后启动定时更新，首页 http://127.0.0.1:8792/ 直接进入买卖与持仓回放，旧地址 /charts.html 指向同一内容。若端口被预览占用，可先用 REVIEW_PORT=18793 sh run-private.sh start 测试新实例，确认后再切换。旧服务可通过 sh run-private.sh stop 停止新实例后复原。仅回传状态、起止日期和脱敏错误，不外发私密账单或账户信息。

在私有 flex.json 中设置 `"quotes": "replay"` 后重新创建 updater 可启用 Yahoo Finance 日 K。服务器仅用公开标的代码（含汇率、期权对应正股和基准 QQQ）请求固定 2 年日线，不发送账户、持仓数量或成交明细。Yahoo 可以看到请求的代码及服务器 IP。关闭时设置 `"quotes": false`，保留已缓存行情。正式账单未到时每 15 分钟重试，行情不会改变 IBKR 对账余额。

离岸人民币 USDCNH 的 Yahoo 历史数据不足时，replay 模式使用新浪财经公开的 USD/CNH 日线。该请求只包含固定的汇率代码。

## 通过 SSH 发布已有的 Docker 实例

在已配置专用 SSH 别名 `tradereport-mini` 的电脑上，从项目根目录运行以下命令。

- `./ops/deploy status` 查看服务器版本、健康状态、账单日与行情覆盖数。
- `./ops/deploy` 手动发布已推送到 GitHub 的 main。工作区须干净，客户端和服务器都会验证提交号。推送本身不触发部署。

此入口适用于已经以只读目录挂载 app、另行保存账单且使用 detached HEAD 发布目录的 Mac。服务器须将审核过的 `ops/ssh_deploy.py` 单独安装在仓库外，仅允许专用公钥使用固定命令。命令参数依次为发布目录、宿主机上的 reports 目录和目标 updater 容器名。公钥配置示例（将占位符替换为本机绝对路径、容器名和公钥）如下。

```text
restrict,command="/usr/bin/python3 -I -B /path/to/ssh_deploy.py /path/to/release /path/to/reports updater-name" ssh-ed25519 PUBLIC_KEY
```

服务器在无网络的临时容器里测试目标提交，保留最近一次部署前的私有 state 快照，快进代码并重启原 updater。等待新页面发布并执行健康检查。Compose、网关和 loopback 服务的变更需单独发布。更改仓库中的 SSH 脚本不会替换仓库外的固定命令。撤销部署权限时仅移除这条专用公钥记录。

## 可选的币安账户

在运行 Docker 的服务器上创建专用的只读 HMAC Key，只开读取，关闭交易、划转和提现。请在服务器终端运行下列命令，参数为 updater 挂载到 /reports 的目录下的 private 子目录。脚本会检查 state.json，隐藏输入，并且不会覆盖已有文件。

```sh
python3 -I -B ops/set_binance_key.py /path/to/reports/private
```

也可在上述私有目录创建名为 binance.json 的 UTF-8 JSON 文件，权限 600，两个字段名为 api_key 和 api_secret。不要放进 site 目录，不要将文件、密钥或签名地址发到聊天或提交到仓库。移除该文件即可停止同步。已打开的页面需刷新才能看到变更。

长驻 updater 约每分钟检查一次配置变化，每 15 分钟从 api.binance.com 同步一次。先检查只读权限，再查询现货、Simple Earn 活期持仓、股票代币清单和钱包余额。除资金钱包只读查询使用币安规定的 POST /sapi/v1/asset/get-funding-asset 外，均为 GET。只纳入资金钱包中的股票和识别出的股票代币，不纳入其他资金钱包余额。没有下单、划转、申购或赎回操作。

同一资产合并后按 USDT 估值。活期用 totalAmount，跳过对应的未挂牌 LD 凭证。现货行情优先直接或逆向交易对，缺少时尝试经 BTC、USDC、BNB、ETH 折算。股票可用钱包返回的 BTC 估值乘以 BTCUSDT 行情。低于 5 USDT 的持仓计入净值，不输出明细。暂无报价的持仓单独折叠，未计入合计。页面会提示数据缺失或接口错误。

币安和 IBKR 在同一个受保护的报表内切换，访问者可查看两个账户。币安仅显示当前快照，不并入 IBKR 的净值、损益和历史。报告页面中不包含密钥、签名或原始响应。币安接口失败时继续正常处理 IBKR。

## 成交回放与盈亏

日线图支持滚轮、双指缩放及拖动平移。点「框选放大」后横向拖动，或按 Shift 拖动。Esc 取消选区，「撤销框选」返回上一次视野。框选不会改动账期或账户净值。配对虚线按同一合约先进先出，自动模式遇到密集交易会简化线条，仍可在时间线或图下切换配对。期权只标注日期，不按权利金缩放正股价格轴。

建议在 Activity Flex 的 Trades / Executions 中包含 Realized PNL。每日同步保留 fifoPnlRealized。已从日报启动且缺少该字段的旧记录，在启动时若账单已追平会尝试读取一段最多 365 天的报表。只有账号、日期范围和非外汇成交逐笔相符时才补充已实现盈亏，不使用整段报表更新仓位或资产。无法区分的重复成交不分配不同金额。缺少报表金额时，≈ 表示同合约税费前先进先出估算，缺失期初成本等情况显示待核对。

时间线顶部按所选标的或合约汇总。期间总盈亏为 IBKR 的期间 MTM 损益，期末未实现为最后一份账单的持仓浮盈亏，累计已实现仅汇总账期内的成交。三者口径不同，期初已有持仓或存在费用时不能直接相加对账。
