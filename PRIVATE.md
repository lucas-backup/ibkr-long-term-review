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
