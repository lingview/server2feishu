# server2feishu

可插拔的服务器监控报告推送服务。核心只负责调度、校验和推送，具体监控逻辑由外部可执行插件提供。

## 设计原则

- 核心不认识任何监控业务：磁盘、端口、K3 进度都在插件里
- 插件是独立进程，通过 stdin 收请求、stdout 返回报告，任何语言都能写
- 推送渠道与采集解耦：插件不知道飞书存在
- 只依赖 Python 3.11+ 标准库，服务器不需要额外安装依赖
- 启动和自启方式由部署侧决定，本仓库不包含 systemd/cron 安装逻辑

## 目录

```text
server2feishu/
├── server2feishu/          核心服务
│   ├── cli.py              serve / run-once / validate / test-push
│   ├── config.py           TOML 配置加载与校验
│   ├── protocol.py         请求与报告 schema
│   ├── runner.py           子进程调用、超时、输出上限
│   ├── engine.py           单次执行流程
│   ├── scheduler.py        到期调度、单实例锁、信号处理
│   ├── policy.py           推送策略与冷却
│   ├── render.py           文本渲染与截断
│   ├── state.py            SQLite 状态与历史
│   └── notifiers/          feishu、webhook
├── plugins/k3_progress/    K3 富化进度参考插件
├── tests/
├── docs/
├── config.example.toml
└── pyproject.toml
```

## 快速开始

```bash
python -m server2feishu validate --config config.example.toml
python -m server2feishu run-once --config config.example.toml --plugin k3_progress --dry-run
python -m server2feishu test-push --config config.example.toml --dry-run
python -m server2feishu serve --config config.example.toml
```

`--dry-run` 只打印消息，不写状态、不推送。

## 配置

`[service]`

| 字段 | 默认值 | 说明 |
|---|---|---|
| `tick_seconds` | 5 | 调度循环最小间隔 |
| `state_dir` | `state` | 状态库、锁文件、日志目录 |
| `log_level` | `INFO` | DEBUG、INFO、WARNING、ERROR、CRITICAL |
| `env_file` | 无 | 可选的环境变量文件，已存在的变量不覆盖 |

`[notifier]`

| 字段 | 默认值 | 说明 |
|---|---|---|
| `type` | `feishu` | `feishu` 或 `webhook` |
| `webhook_url_env` | `FEISHU_WEBHOOK_URL` | 存放 webhook 地址的环境变量名 |
| `secret_env` | `FEISHU_SECRET` | 飞书签名密钥变量名，留空表示不签名 |
| `max_chars` | 1800 | 单条消息最大字符数 |
| `retry` | 3 | 发送尝试次数 |
| `timeout_seconds` | 15 | 单次 HTTP 超时 |

`[[plugin]]`

| 字段 | 默认值 | 说明 |
|---|---|---|
| `name` | 必填 | 插件名，必须与报告里的 `plugin` 一致 |
| `command` | 必填 | 可执行命令数组 |
| `interval_seconds` | 3600 | 执行间隔 |
| `timeout_seconds` | 60 | 单次执行超时，超时杀进程组 |
| `notify` | `always` | `always`、`change`、`error`、`never` |
| `enabled` | true | 是否启用 |
| `cooldown_seconds` | 0 | 相同指纹的推送冷却时间 |
| `notify_recovery` | true | warn/error 恢复正常时是否补发 |
| `env_passthrough` | 空 | 显式传给插件的额外环境变量 |
| `cwd` | 配置文件目录 | 插件工作目录 |
| `options` | 空表 | 原样传给插件的配置 |

## 插件协议

插件从 stdin 读取一行 JSON 请求，向 stdout 写一个报告对象，stderr 只用于日志。

请求：

```json
{
  "schema": "server2feishu.request/v1",
  "run_id": "20261129T093100-8f3c",
  "plugin": "k3_progress",
  "fired_at": "2026-11-29T09:31:00+08:00",
  "timeout_seconds": 90,
  "options": {"root": "/root/qiufeng-enrich"}
}
```

报告：

```json
{
  "schema": "server2feishu.report/v1",
  "plugin": "k3_progress",
  "status": "ok",
  "title": "秋风代码 K3 富化进度",
  "lines": ["总进度： 8.8%", "", "npm富化进度： 3%"],
  "metrics": {"total": 942733, "target": 10733373},
  "fingerprint": "k3:942733:",
  "notify": "inherit",
  "cooldown_seconds": 0
}
```

完整字段、限制与错误处理见 [docs/protocol.md](docs/protocol.md)。

## 状态与日志

- `state/state.db`：每个插件的最近运行、指纹、推送结果，以及运行和推送历史
- `state/service.log`：`serve` 日志
- `state/service.lock`：单实例锁
- 插件故障（超时、非 0 退出、非法输出）只告警一次，恢复后重置告警计数

## 部署

部署边界、环境变量、上线与回滚步骤见 [docs/deployment.md](docs/deployment.md)。

## 测试

```bash
python -m unittest discover -s tests -v
```

## K3 插件

`plugins/k3_progress` 从服务器临时脚本迁移而来，读取 `_sca_enrich` 下的只读 SQLite，输出格式与旧脚本保持一致：

- cpan 分片达到 100% 后进程退出不告警
- 其余分片进程不在且未完成时标记 `（未运行）`
- 总进度沿用旧脚本口径：cpan 库按整库计数，百分比只统计 cpan 生态

目标数量、生态列表内置在插件里，可通过 `options` 覆盖：`root`、`total_target`、`targets`。

## 文档

- [docs/protocol.md](docs/protocol.md)：插件协议
- [docs/architecture.md](docs/architecture.md)：核心架构与决策
- [docs/deployment.md](docs/deployment.md)：部署与切换