# WorkBuddy Manager Lite

这是基于 `v2.12.8`、集成 PR #541 的轻 Fork：保留 OAuth、国际版每日签到、API Key、OpenAI/Responses/Anthropic 反代和基础日志；`WB_LITE_MODE=true` 时关闭独立 renew 强刷及外围后台任务。

## DSH / 国际版出站加固

默认自举配置包含：
- **真实客户端头与传输层**：`device_headers: "off"`、`http2: false`、`tls_mimic: true`（uTLS 无 ALPN 纯 HTTP/1.1，严格校验证书）、`chat_profile: "dsh5125"`（国际版 5.12.5 / 国内版 5.13.1 CLI 头 + OpenAI Node SDK `x-stainless-*`，移除 Chat 网页来源与伪设备头；macOS 不加载会死锁的 `turing_sdk.node`）。
- **DSH `11128` 清洗与阶梯自愈**：语义清洗 DSH 身份句、Web GUI 句与 `@` 文件引用整段（覆盖 `system`/`assistant`/工具参数与描述，不用零宽字符），自动在 `tool -> user` 间插入过渡消息防 `11153`，命中 `11128` 同号自动降级 `MoveSystemToUser` 并按 `system` 哈希记入有界 LRU。
- **多账号轮转 + 自动新会话隔离 + `11140` 防连坐**：`account_scoped_sessions: true` 按账号 UID 派生独立 `X-Conversation-ID`（换号重试自动生成新 `X-Conversation-Request-ID`，避免跨号关联）；配合 `large_request_budget: 6` 平滑多账号轮转；账号级 `11140` 就地停手不换号，15 分钟内 `>=2` 个不同账号触发 `11140` 自动触发全池熔断 30 分钟；`14003`/`14024` 仅短冷单模型 2 分钟，`6020–6022` 排队不罚账号。

## 启动

```sh
cp .env.lite.example .env.lite
python3 -m venv .venv
.venv/bin/pip install -r server/requirements.lite.txt
WB_LITE_MODE=true WB2API_MODE=native scripts/start_lite.sh
```

管理端默认监听 `0.0.0.0:7864`，可在 `.env.lite` 改回 `127.0.0.1`；Go 内部网关始终严格监听 `127.0.0.1:7863`，不会暴露到局域网。使用 `scripts/stop_lite.sh` 停止。

## macOS 顶部状态栏伴侣

提供独立只读观测 + 托管动作菜单栏应用 `scripts/wb_lite_menubar.py`（基于 `rumps`），不直接持有或刷新 `refreshToken`，所有签到与余额刷新均经由本服务和跨进程 `flock` 锁执行：
- 顶部显示在线状态、健康账号数与今日签到状态（如 `WB ✅ 4/4`）；
- 下拉逐行展示各账号邮箱/备注、实时积分、今日签到与增量（`+25` 等）及二级详情；
- 一键刷新余额、立即签到、打开管理面板、复制局域网 OpenAI/Anthropic 接入地址、重启服务与查看日志。

> macOS 提示：如使用 `launchd` 开机自启，请将运行副本放在 `~/Applications/workbuddy-manager-lite`（避开 `~/Documents` 的 macOS TCC 权限限制）。

局域网使用前请立即修改首次启动生成的管理员密码，并在「API 密钥」中创建有明确权限/限额的 API Key；不要把管理端口暴露到互联网。反代请求必须携带 API Key，管理 API 必须登录。

基础状态接口：`GET /api/healthz`，返回 `{"ok":true,"service":"workbuddy-manager","lite_mode":true,"default_realm":"global"}`。

管理员登录后可调用 `GET /api/lite/network` 获取局域网接入地址：
`{"listen_host":"0.0.0.0","port":7864,"lan_enabled":true,"lan_urls":["http://192.168.1.20:7864"]}`。
该接口只返回本机检测到的 RFC1918 私有 IPv4 地址，不会向未登录请求泄露内网拓扑。

首次迁移只用一个测试账号：启动后在账号页面完成 OAuth，验证余额、手动签到、`/v1/models`、Chat、Responses、Anthropic，再停用旧系统中该账号并观察一个完整日周期；成功后再逐个迁移其他账号。不要让旧签到与本服务同时刷新同一账号。
