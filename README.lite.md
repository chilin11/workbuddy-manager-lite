# WorkBuddy Manager Lite

这是基于 `v2.12.8`、集成 PR #541 的轻 Fork：保留 OAuth、国际版每日签到、API Key、OpenAI/Responses/Anthropic 反代和基础日志；`WB_LITE_MODE=true` 时关闭独立 renew 强刷及外围后台任务。

## 启动

```sh
cp .env.lite.example .env.lite
python3 -m venv .venv
.venv/bin/pip install -r server/requirements.lite.txt
WB_LITE_MODE=true WB2API_MODE=native scripts/start_lite.sh
```

管理端默认监听 `0.0.0.0:7864`，可在 `.env.lite` 改回 `127.0.0.1`；Go 内部网关始终严格监听 `127.0.0.1:7863`，不会暴露到局域网。使用 `scripts/stop_lite.sh` 停止。launchd 只提供模板，**不会自动安装**。

局域网使用前请立即修改首次启动生成的管理员密码，并在「API 密钥」中创建有明确权限/限额的 API Key；不要把管理端口暴露到互联网。反代请求必须携带 API Key，管理 API 必须登录。

基础状态接口：`GET /api/healthz`，返回 `{"ok":true,"service":"workbuddy-manager","lite_mode":true,"default_realm":"global"}`。

管理员登录后可调用 `GET /api/lite/network` 获取局域网接入地址：
`{"listen_host":"0.0.0.0","port":7864,"lan_enabled":true,"lan_urls":["http://192.168.1.20:7864"]}`。
该接口只返回本机检测到的 RFC1918 私有 IPv4 地址，不会向未登录请求泄露内网拓扑。

首次迁移只用一个测试账号：启动后在账号页面完成 OAuth，验证余额、手动签到、`/v1/models`、Chat、Responses、Anthropic，再停用旧系统中该账号并观察一个完整日周期；成功后再逐个迁移其他账号。不要让旧签到与本服务同时刷新同一账号。
