# WorkBuddy Manager Lite

这是基于 `v2.12.8`、集成 PR #541 的轻 Fork：保留 OAuth、国际版每日签到、API Key、OpenAI/Responses/Anthropic 反代和基础日志；`WB_LITE_MODE=true` 时关闭独立 renew 强刷及外围后台任务。

## 启动

```sh
cp .env.lite.example .env.lite
python3 -m venv .venv
.venv/bin/pip install -r server/requirements.txt
WB_LITE_MODE=true WB2API_MODE=native scripts/start_lite.sh
```

服务严格监听 `127.0.0.1:7864`，Go 网关监听 `127.0.0.1:7863`。使用 `scripts/stop_lite.sh` 停止。launchd 只提供模板，**不会自动安装**。

基础状态接口：`GET /api/healthz`，返回 `{"ok":true,"service":"workbuddy-manager","lite_mode":true,"default_realm":"global"}`。

首次迁移只用一个测试账号：启动后在账号页面完成 OAuth，验证余额、手动签到、`/v1/models`、Chat、Responses、Anthropic，再停用旧系统中该账号并观察一个完整日周期；成功后再逐个迁移其他账号。不要让旧签到与本服务同时刷新同一账号。
