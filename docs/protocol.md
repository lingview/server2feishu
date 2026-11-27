# 插件协议

协议版本：`v1`。核心服务与插件之间只通过 stdin/stdout 的 JSON 交互，插件可以是任何语言、任何进程。

## 调用方式

1. 服务按插件配置组装请求对象，写入插件 stdin，随后关闭 stdin
2. 插件读 stdin 到 EOF，完成采集
3. 插件向 stdout 写一个 JSON 对象，然后退出
4. 插件的 stderr 原样写入服务日志，不进入推送内容
5. 退出码必须为 0；非 0 视为插件执行失败

服务不解析插件输出以外的任何东西，也不会执行插件输出中的任何指令。

## 请求对象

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

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema` | string | 固定为 `server2feishu.request/v1` |
| `run_id` | string | 本次运行标识，用于日志与历史关联 |
| `plugin` | string | 插件名，报告里必须回填同一个值 |
| `fired_at` | string | 触发时间，ISO 8601，带时区 |
| `timeout_seconds` | int | 服务侧超时时间，与配置一致 |
| `options` | object | 配置文件中 `[plugin.options]` 的内容，原样透传 |

## 报告对象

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

| 字段 | 必填 | 类型 | 说明 |
|---|---|---|---|
| `schema` | 是 | string | 固定为 `server2feishu.report/v1` |
| `plugin` | 是 | string | 必须等于请求里的 `plugin` |
| `status` | 是 | string | `ok`、`warn`、`error` |
| `title` | 是 | string | 非空，最长 200 字符；渲染为消息首行 |
| `lines` | 否 | string[] | 消息正文逐行渲染，最多 200 行 |
| `metrics` | 否 | object | 指标，值只能是字符串、数字、布尔或 null |
| `fingerprint` | 否 | string | 变化检测依据；省略时由 title 与 lines 计算哈希 |
| `notify` | 否 | string | 覆盖配置的推送策略：`inherit`、`always`、`change`、`error`、`never` |
| `cooldown_seconds` | 否 | int | 覆盖配置的冷却时间，0 表示使用插件配置 |

### 限制

- 报告总大小不超过 64 KiB
- `lines` 最多 200 行，单行最多 512 字符
- `fingerprint` 最多 512 字符
- `metrics` 的值不能是 NaN 或无穷大
- 输出必须是 UTF-8；在非 UTF-8 环境下应显式写 UTF-8 字节

任一条不满足，整次执行记为 `bad_output`，不会推送业务消息。

## 状态与推送策略

`status` 只影响策略，不影响渲染：

| 插件配置 | 报告为 ok | 报告为 warn/error | 恢复时 |
|---|---|---|---|
| `always` | 每次都推 | 每次都推 | 每次都推 |
| `change` | 指纹变化才推 | 指纹变化才推 | 指纹变化才推 |
| `error` | 不推 | 推 | 上一次是 warn/error 且 `notify_recovery` 时推一条恢复消息 |
| `never` | 不推 | 不推 | 不推 |

报告里的 `notify` 优先级高于插件配置，`never` 总是最高优先级。冷却只对相同指纹生效，指纹变化时立即推送。

## 插件执行失败

以下情况视为插件失败，而不是业务告警：

- 进程启动失败
- 超时（服务杀死进程组）
- 退出码非 0
- stdout 不是合法报告

失败会写入运行历史；同一次连续失败的第一次会额外推送一条以 `[server2feishu]` 开头的故障提示，后续失败只记日志，恢复后计数清零。

## 作者约定

- 只从 stdin 读取请求，不依赖工作目录之外的状态
- 采集必须只读；SQLite 使用 `mode=ro`
- 外部命令必须设置超时
- 不要在 stdout 打印日志或调试信息，一律走 stderr
- 插件运行环境只包含基础变量和 `env_passthrough` 中列出的变量，密钥默认不可见
- `fingerprint` 应覆盖所有需要触发变化推送的维度

Python 插件写 UTF-8 的推荐方式：

```python
sys.stdout.buffer.write(json.dumps(report, ensure_ascii=False).encode("utf-8") + b"\n")
```

## 版本演进

`schema` 字段用于兼容未来版本。核心只接受已知版本；新增可选字段不改变版本号，删除或改语义必须升级版本号。