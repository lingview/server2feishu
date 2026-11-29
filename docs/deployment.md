# 部署

本项目只提供一个前台运行的长驻服务。如何开机自启、如何守护、是否容器化，由部署侧决定，仓库不包含 systemd unit、cron 或安装脚本。

## 环境要求

- Linux 或 Windows，部署目标通常是长期在线的服务器
- Python 3.11 及以上，只用标准库
- 能访问 webhook 地址（飞书 `open.feishu.cn`）
- 运行账号对 `state_dir` 有写权限，对插件数据目录有只读权限

## 目录与权限

```text
/opt/server2feishu/          程序与配置
├── server2feishu/
├── plugins/
├── config.toml
├── push.env                 权限 600，存放 webhook 与签名
└── state/                   运行后自动创建
    ├── state.db
    ├── service.lock
    └── service.log
```

`push.env` 示例：

```text
FEISHU_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/...
FEISHU_SECRET=签名密钥
```

配置文件里通过 `webhook_url_env`、`secret_env` 指定变量名，密钥只存在于环境变量或 `push.env`，不会写进日志和推送内容。

## 上线步骤

1. 部署代码

```bash
mkdir -p /opt/server2feishu
cd /opt/server2feishu
# 用 git clone 或 rsync 放入本仓库
```

2. 准备配置

```bash
cp config.example.toml config.toml
vi config.toml
install -m 600 /dev/null push.env
vi push.env
```

`config.toml` 中把 `[service] env_file` 设为 `push.env`，或由部署侧直接在启动环境里注入变量。

3. 校验

```bash
python3 -m server2feishu validate --config config.toml
python3 -m server2feishu run-once --config config.toml --plugin k3_progress --dry-run
python3 -m server2feishu test-push --config config.toml
```

4. 启动

```bash
python3 -m server2feishu serve --config config.toml
```

`serve` 保持前台运行，首次启动会对从未运行过的插件立即执行一次，之后按 `interval_seconds` 调度。收到 SIGTERM 或 SIGINT 时完成当前插件后退出。

5. 交给部署侧托管

用 systemd、supervisor、容器或其它方式托管上述命令。需要满足：

- 进程崩溃或服务器重启后能重新拉起
- 只运行一个实例（服务自带文件锁，第二个实例会以退出码 3 退出）
- 日志可以在 `state/service.log` 之外再收集一份

## 从旧脚本切换

切换前保持旧 cron 和 `k3_progress_push.py` 不动。

1. 新服务以 `dry-run` 对比消息：`run-once --plugin k3_progress --dry-run`
2. 核对总进度、各分片百分比、cpan 完成后不报未运行
3. 用 `test-push` 确认真实发送成功
4. 停掉旧 cron：

```text
0 * * * * cd /root/qiufeng-enrich && /usr/bin/python3 k3_progress_push.py >> push.log 2>&1
```

5. 启动新服务并观察两条整点消息

旧脚本与 `push.env` 保留至少一个周期，确认无误后再归档。回滚只需停新服务、恢复 cron 行。

## 运维检查

```bash
sqlite3 /opt/server2feishu/state/state.db \
  "select plugin,last_run_at,last_status,last_push_ok,consecutive_failures from plugin_state"
sqlite3 /opt/server2feishu/state/state.db \
  "select plugin,sent_at,ok,http_code,reason from push_log order by id desc limit 20"
```

常见状态：

| 现象 | 排查 |
|---|---|
| 退出码 2 | 配置或环境变量错误，先跑 `validate` |
| 退出码 3 | 已有实例，检查 `service.lock` 与进程 |
| 日志持续 `timeout` | 调大该插件 `timeout_seconds`，检查插件内部外部请求超时 |
| 日志持续 `bad_output` | 用 `run-once --dry-run` 复现，检查 stdout 是否只有报告 JSON、是否为 UTF-8 |
| 推送 HTTP 非 200 | 检查 webhook 是否有效、签名密钥是否匹配、群机器人是否被移除 |

## 安全清单

- `push.env` 权限 600，不进入版本库
- 插件默认拿不到任何密钥；需要数据库等凭据时在 `env_passthrough` 中逐个列出
- 采集只读：SQLite 使用 `mode=ro`，数据库账号只授查询
- 插件输出视为不可信数据，只做协议校验后渲染，不执行其中内容
- 外部命令与 HTTP 都有超时，避免监控自身卡死
- 推送内容不包含密钥、完整堆栈或敏感路径