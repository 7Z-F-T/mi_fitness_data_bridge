# Local Web API

仅本机的 HTTP API，为 `frontend/` 数据看板提供真实 SQLite 缓存数据。查询接口只读；`GET /api/system/status` 只读报告数据库/账户的初始化状态，显式的 `POST /api/database/initialize` 创建或补齐表结构、`POST /api/database/switch` 切换数据库文件（均不删除数据）。显式的 `POST /api/sync` 会使用本机钥匙串中已配置的凭证同步数据并写入本地缓存。「设置」页的 `POST /api/settings/*` 可以重新登录小米账户并配置可选 AI：凭证/API Key 只写入系统钥匙串，不会回显。可选的 `POST /api/coach/*` 只写本地 coach 目标/计划/AI 元数据表，需要单独的确认头。

> **Local-only and sensitive.** 返回内容包含健康数据。API 只允许监听回环地址（`127.0.0.1`、`localhost`、`::1`），非回环地址会拒绝启动；不要部署到公网，不要加托管代理或公网鉴权层。除设置页的显式登录外，同步和 coach 接口仍只使用钥匙串中已有凭证，不接收任何凭证字段。

## 启动

安装 Web 依赖（或使用 `.[dev]`）：

```bash
pip install -e '.[web]'

# 只提供 API（前端用 pnpm dev 或独立静态站点）
mi-fitness-bridge web --host 127.0.0.1 --port 8765

# 构建过一次前端后，一条命令托管前端 + API 并打开浏览器
cd frontend && pnpm build && cd ..
mi-fitness-bridge desktop
```

`web --host` 只接受回环地址；传入 `0.0.0.0` 或局域网地址会直接退出，并提示不要暴露到公网。`desktop` 不接收 `--host`，始终绑定 `127.0.0.1`；默认端口 8765 被占用时自动改用空闲端口，`--no-browser` 可只启动服务，`--db` 可指定数据库。

- 数据库路径优先级：`--db` > `MI_FITNESS_DB_PATH` > 配置文件/默认路径（`web`、`desktop` 都支持）。
- Swagger UI：`http://127.0.0.1:8765/docs`
- OpenAPI：`http://127.0.0.1:8765/openapi.json`
- 根路径 `GET /`：找到 `frontend/dist` 时返回看板页面（SPA 回退），否则返回 API 名称、版本和文档地址。
- `GET /api` 始终返回 API 元信息（名称、版本、文档地址）。

### 内置前端托管

`web` 和 `desktop` 都会查找前端构建产物，优先级为：

1. `create_app(frontend_dist=...)` 显式参数（测试/嵌入）；
2. `MI_FITNESS_WEB_DIST` 环境变量；
3. 打包后的 `frontend/dist`（PyInstaller `_MEIPASS` 或可执行文件旁）；
4. 仓库中的 `frontend/dist`。

找到后：

- `/assets/*`、`/favicon.svg` 等真实文件直接返回；
- 其余无扩展名路径（如 `/settings`、`/summary`）回退到 `index.html`；
- `/api`、`/docs`、`/openapi.json` 不参与回退，未知 API 路径仍返回统一的 JSON 404；
- 返回的 `index.html` 注入
  `window.__MI_FITNESS_RUNTIME__={"apiBase":"/api"}`，前端因此使用同源 API，无需构建时设置 `VITE_API_BASE_URL`。静态演示站点（GitHub Pages）没有该注入，继续使用合成演示数据。

没有构建产物时服务仍可启动，只提供 API。

如果只安装了基础包、未安装 `fastapi/uvicorn`，命令会提示：

```
Web 依赖未安装。请运行：pip install -e '.[web]'
```

## HTTP 约定

| 项目 | 约定 |
| --- | --- |
| 方法 | 查询用 **GET**；本地同步用 **POST /api/sync**；数据库初始化/切换用 **POST /api/database/***；账户/AI 设置用 **POST /api/settings/***；可选 coach 写操作用 **POST /api/coach/***；PUT/PATCH/DELETE 返回 `405` |
| 请求体 | GET 无请求体；`POST` 使用 JSON；凭证/API Key 只允许出现在设置接口的 JSON 请求体中 |
| 响应 | `application/json` |
| 错误 | 统一 `{"error": {...}}` 信封 |
| 请求追踪 | 响应头 `X-Request-ID`，也可由客户端传入 |
| 缓存 | `Cache-Control: no-store`（健康数据） |
| 安全头 | `X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer` |
| CORS | 默认允许 `127.0.0.1:5173`、`localhost:5173`、`127.0.0.1:4173`、`localhost:4173`；可用 `MI_FITNESS_WEB_CORS_ORIGINS` 覆盖 |

> 浏览器 CORS 预检会使用 `OPTIONS`。
> `POST /api/sync` 必须带 `X-Mi-Fitness-Confirm: sync`，数据库初始化/切换必须带 `X-Mi-Fitness-Confirm: database`，设置写操作必须带 `X-Mi-Fitness-Confirm: settings`，coach 写操作必须带 `X-Mi-Fitness-Confirm: coach`；这会让浏览器先发 CORS 预检，防止任意网页通过简单表单触发本地写入或提交凭证。

## 账号选择

数据库里通常只有一个 `user_id`，API 会自动识别。若存在多个账号：

1. 默认返回 `409 AMBIGUOUS_USER`；
2. 设置环境变量指定账号后重启/重试：

```bash
MI_FITNESS_WEB_USER_ID=<数据库中的 user_id> mi-fitness-bridge web
```

`user_id` 不是 `passToken`，但仍属于账号标识；不要提交到 Git 或发送给他人。

## 接口

### `GET /api/health`

检查 API 进程和数据库是否可读。

```json
{"status":"ok","database":"ok"}
```

### `GET /api/system/status`

首次启动引导和设置页使用。它不会创建或修改数据库。

```json
{
  "version": "0.4.0",
  "database": {
    "path": "C:\\Users\\you\\AppData\\Local\\mi-fitness-mcp\\mi_fitness.db",
    "source": "default",
    "state": "missing",
    "exists": false,
    "hasData": false,
    "canInitialize": true,
    "canSwitch": true,
    "sizeBytes": null,
    "detail": null
  },
  "account": {
    "configured": false,
    "userIdMasked": null,
    "region": "cn",
    "mode": "not_configured",
    "keyringWarning": null
  }
}
```

| 字段 | 说明 |
| --- | --- |
| `state` | `missing` 文件不存在；`uninitialized` 文件存在但缺少本应用表结构；`ready` 可用；`invalid` 不是 SQLite 或包含其他应用的数据表；`busy` 数据库正被同步/其他进程锁定，稍后重试 |
| `source` | `cli`（`--db`）、`env`（`MI_FITNESS_DB_PATH`）、`config`（`config.json`）或 `default` |
| `canInitialize` | 当前路径是否可创建/补齐表结构 |
| `canSwitch` | 当前进程是否允许切换路径；由 `--db` / `MI_FITNESS_DB_PATH` 指定时为 `false` |
| `detail` | 状态原因码（如 `not_sqlite`、`foreign_schema`、`is_directory`、`locked`） |

### `POST /api/database/initialize`

在当前路径创建 SQLite 表结构，或补齐旧缓存缺少的表；不会删除已有数据，也不会配置账户。必须带 `X-Mi-Fitness-Confirm: database`。同步进行中返回 `409 SYNC_IN_PROGRESS`；文件不是可初始化的 SQLite 数据库返回 `409 DATABASE_INVALID`。

成功返回与 `GET /api/system/status` 中 `database` 相同的结构，状态变为 `ready`（或仍为 `ready`）。

### `POST /api/database/switch`

请求体：

```json
{"path": "D:\\HealthData\\mi_fitness.db"}
```

切换到另一个数据库文件并写入 `config.json`；新文件不存在时会创建表结构，**不会移动或删除原数据库**。路径必须是绝对路径，并以 `.db`、`.sqlite` 或 `.sqlite3` 结尾。必须带 `X-Mi-Fitness-Confirm: database`。

- 当前路径由 `--db` 或 `MI_FITNESS_DB_PATH` 指定时返回 `409 DATABASE_PATH_LOCKED`，需重启应用并去掉该参数。
- 路径格式错误返回 `422 DATABASE_PATH_INVALID`；不是 SQLite 或包含其他应用的数据表返回 `409 DATABASE_INVALID`。
- 同步进行中返回 `409 SYNC_IN_PROGRESS`。

成功后前端应刷新页面，让所有视图改用新数据库。安装器在首次安装时也会运行 `mi-fitness-bridge database set --if-missing` 把用户选择的数据目录写入配置；已有配置不会被覆盖。

### `GET /api/home`

查询参数：

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `date` | 否 | 本地日期 `YYYY-MM-DD`，默认服务器本地今天 |

返回：`HomeSummary`，字段与 `frontend/src/api/types.ts` 对齐（camelCase）：

```json
{
  "date": "2026-11-12",
  "activity": {
    "date": "2026-11-12",
    "steps": 9214,
    "distanceM": 6740.0,
    "activeKcal": 438.0,
    "totalKcal": null,
    "floors": null,
    "activeMinutes": null
  },
  "sleep": {
    "id": "sleep-1",
    "startAt": "2026-11-11T23:18:00",
    "endAt": "2026-11-12T07:02:00",
    "durationMinutes": 464,
    "timeAsleepMinutes": 438,
    "timeAwakeMinutes": 26,
    "sleepScore": 88,
    "isNap": false,
    "stages": [{"stage": "deep", "minutes": 84}],
    "scoreSource": "sleep_record"
  },
  "restingHeartRate": 59,
  "latestHeartRate": 69,
  "hrSamples": [{"timestamp": "2026-11-12T06:00:00", "bpm": 58, "sampleType": "resting"}],
  "weeklyActivity": [],
  "recentWorkouts": []
}
```

- `weeklyActivity` 固定返回 7 天，缺失日期返回零值活动。
- 当日没有任何活动记录时，`activity.steps`/`distanceM`/`activeKcal` 为 0（看板展示约定），可选字段为 `null`；不要把零值当成真实测量。
- `sleep` 按本地醒来日期选择主睡眠；没有时返回 `null`。
- 可选字段缺失时为 `null`，不要当成 0。

### `GET /api/workouts`

查询参数：

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `limit` | 否 | 1–200，默认 20 |

按 `start_at` 倒序返回运动汇总，不含秒级明细和 GPS。

### `GET /api/workouts/summary`

查询参数：

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `range` | 否 | `day` / `week` / `month` / `year`，默认 `month` |
| `anchor` | 是 | 锚点日期 `YYYY-MM-DD` |

返回 `WorkoutSummary`：`buckets`、`totals`、`byType`、`workouts`。

- 周从周一开始；
- 月按自然日分桶（28–31 个）；
- 年按自然月分桶（12 个）；
- 缺失分桶保留零值。

### `GET /api/workouts/{workout_id}`

返回 `WorkoutDetail`：

```json
{
  "workout": {...},
  "samples": [
    {
      "offsetSeconds": 0,
      "timestamp": "2026-11-12T18:30:00",
      "heartRateBpm": 140,
      "cadence": 166,
      "paceSecPerKm": 310.0,
      "speedMps": 3.2,
      "altitudeM": 20.0,
      "distanceM": 0.0
    }
  ],
  "gps": [
    {
      "offsetSeconds": 0,
      "timestamp": "2026-11-12T18:30:00",
      "latitude": 31.2304,
      "longitude": 121.4737,
      "accuracy": null,
      "speedMps": 3.2,
      "gpsSource": null,
      "altitudeM": 20.0,
      "hdop": null
    }
  ]
}
```

未同步 `workout_detail` 的运动仍返回 `200`，但 `samples`/`gps` 为空。

### `GET /api/goals`

旧版兼容占位接口，固定返回 `[]`。新目标页使用 `/api/coach/*`（见下）。

### 设置 API

设置接口供本地前端「设置」页使用。写操作必须带 `X-Mi-Fitness-Confirm: settings`。`passToken` 和 `apiKey` 只接受 JSON 请求体，写入系统钥匙串；响应、日志和 `config.json` 都不会包含它们。浏览器只在当前表单内暂存输入，不会写入 `localStorage` 或 URL。

#### `GET /api/settings/account`

返回账户状态：

```json
{
  "configured": true,
  "userIdMasked": "******42",
  "region": "cn",
  "mode": "mi_fitness_cloud",
  "keyringWarning": null,
  "message": null
}
```

`userIdMasked` 固定 6 个星号加末 2 位；不会返回完整 `user_id` 或 `passToken`。

#### `POST /api/settings/account`

```http
X-Mi-Fitness-Confirm: settings
Content-Type: application/json
```

```json
{"userId": "<user_id>", "passToken": "<passToken>", "region": "cn"}
```

- `userId` 可省略：钥匙串已有账户时沿用已保存的 `user_id`，适合 token 过期后只粘贴新的 `passToken`；首次登录省略则返回 422 `ACCOUNT_USER_ID_REQUIRED`。
- 前端设置页支持粘贴整段 `account.xiaomi.com` Cookie，并在浏览器内解析出 `userId`/`passToken`；原始 Cookie 不会发送到 API，也不会持久化，解析成功后立即从输入框清除。
- 后端用提交的凭证调用小米登录。成功后会保存**轮换后的** `passToken`（旧 token 会失效），并更新 `config.region` / `config.mode`。
- `passToken` 每次成功登录都会轮换。请使用最近一次小米登录的 Cookie，并立即提交；不要在复制和提交之间运行 CLI `sync`/`doctor` 或另一次 Web 登录，否则提交的旧值会被小米拒绝（响应缺少 `passToken/userId/ssecurity`）。
- 401 `ACCOUNT_LOGIN_FAILED`：凭证无效或已过期。响应不会包含上游错误文本。
- 502 `ACCOUNT_CONNECT_FAILED`：网络无法到达小米云（或上游异常）。
- 504 `ACCOUNT_LOGIN_TIMEOUT`：连接小米云超时。
- 503 `KEYRING_UNAVAILABLE`：无法写入系统钥匙串，凭证未保存。
- 422 `VALIDATION_ERROR`：字段缺失或包含空白/控制字符/分号等不允许的值；错误详情不会回显输入值。
- 登录尝试在 Web 进程内限流：每 10 分钟最多 5 次，且两次之间至少 3 秒；超限返回 429 `ACCOUNT_RATE_LIMITED` 和 `Retry-After`。

#### 扫码登录（实验性）

扫码登录使用小米 `longPolling/loginUrl` 流程：后端向小米申请二维码，用户用小米运动健康 App 扫码确认，后端长轮询取得 `userId`/`passToken`，再换取 `serviceToken` 并写入钥匙串。**这是非官方、实验性流程，部分账号可能被小米以 `70036` 等风控错误拒绝**；失败时应回退到上面的整段 Cookie 粘贴。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/settings/account/qr` | 创建扫码会话；需要 `X-Mi-Fitness-Confirm: settings` |
| GET | `/api/settings/account/qr/{session_id}` | 查询状态；前端建议每 2 秒轮询一次 |
| POST | `/api/settings/account/qr/{session_id}/cancel` | 取消并停止所有后台请求；需要确认头 |

创建成功返回：

```json
{
  "sessionId": "opaque-hex",
  "status": "pending",
  "qrImage": "data:image/png;base64,...",
  "expiresAt": "2026-11-27T10:02:00+00:00",
  "pollIntervalSeconds": 2,
  "message": "请使用小米运动健康 App 扫码并确认登录。"
}
```

- 响应只包含二维码图片 data URL；**不会返回** `qr`/`loginUrl`/`lp` URL、Cookie、`userId` 或 `passToken`。二维码图片本身必然编码小米登录 URL，这是扫码所必需的；请勿截图外传。
- 状态 `status`：`pending`、`success`、`expired`、`cancelled`、`error`；失败时 `errorCode` 可能是 `QR_LOGIN_REJECTED`、`QR_LOGIN_INVALID`、`KEYRING_UNAVAILABLE`、`SETTINGS_STORAGE_ERROR`、`QR_LOGIN_LIMIT` 等。
- 成功后凭证写入系统钥匙串并更新 `config.mode`/`region`，响应不包含凭证；前端应重新请求 `GET /api/settings/account`。

严格请求预算（本机 Web 进程内）：

| 项目 | 限制 |
| --- | --- |
| 同时进行的扫码会话 | 1 个 |
| 创建间隔 / 窗口 | 最少 5 秒；每 10 分钟最多 5 次 |
| 会话总时长 | 120 秒（小米 `timeout` 更长时也会截断） |
| 对小米长轮询请求 | 每个会话最多 8 次；两次请求间隔至少 2 秒 |
| 单会话对小米请求总数 | ≤13 次（1 创建 + 1 二维码图片 + ≤8 长轮询 + ≤3 次登录跳转） |
| 请求超时 | 单次 35 秒；超时视为“还没扫码”，不会立即重试 |
| 终态后 | 立即停止后台请求并关闭连接；页面卸载会调用取消 |
| 前端轮询 | 只轮询本机状态接口，每 2 秒一次；不直接访问小米 |

安全约束：

- 二维码 URL、`loginUrl`、`lp`、`serviceToken`、`cUserId`、`userId`、`passToken` 不写日志、不返回客户端（二维码图片除外）。
- 二维码图片只在内存中生成；不使用外部 QR 服务或第三方图片托管。
- 所有小米 URL 必须是 HTTPS 且属于 `xiaomi.com`/`mi.com`；不跟随任意重定向（登录 `location` 最多跟随 3 个白名单跳转）。
- 扫码流程只由用户显式点击触发；没有后台自动轮询、自动重试或遥测。
- 协议参考：社区对小米 `longPolling/loginUrl` 的公开分析（mihome-ctl、Xiaomi-cloud-tokens-extractor、Eeymoo/hum 等）；本实现为独立代码，仅使用互操作所需的端点和参数常量，测试全部使用 respx mock。

#### `GET /api/settings/coach`

返回非敏感 AI 配置和状态：

```json
{
  "enabled": false,
  "provider": "anthropic",
  "model": "claude-opus-5-5",
  "baseUrl": null,
  "language": "zh-CN",
  "profileWeeks": 8,
  "defaultPlanWeeks": 8,
  "allowDeterministicFallback": true,
  "keyConfigured": false,
  "endpointKind": "remote",
  "consentRequired": true,
  "consentSatisfied": false,
  "remoteConsentAt": null,
  "remoteConsentHost": null,
  "anthropicExtraAvailable": true,
  "keyringWarning": null,
  "message": null
}
```

#### `POST /api/settings/coach`

```json
{
  "enabled": true,
  "provider": "openai_compatible",
  "model": "llama3.1",
  "baseUrl": "http://127.0.0.1:11434/v1",
  "language": "zh-CN",
  "profileWeeks": 8,
  "defaultPlanWeeks": 8,
  "allowDeterministicFallback": true,
  "apiKey": "<optional; write-only>",
  "consent": false,
  "clearApiKey": false
}
```

- `apiKey` 留空表示保持已保存的 Key；`clearApiKey=true` 删除当前供应商的 Key（启用 AI 时需同时关闭或提供新 Key）。
- `endpointKind=local`（localhost / 127.0.0.0/8 / ::1）不需要远程同意，并会清除已记录的远程同意。
- 远程端点启用 AI 时必须 `consent=true` 或已有匹配的同意记录，否则返回 409 `LLM_CONSENT_REQUIRED`。同意记录 provider/host/model 指纹；更换模型或端点后需要重新同意。
- 启用 AI 且缺少必要 Key 时返回 422 `COACH_SETTINGS_INVALID`。
- 保存成功只写 `config.json` 和系统钥匙串，不会调用模型。

### Coach API

可选 coach 扩展提供本地目标、训练档案和训练计划：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/coach/status` | provider/model、key/consent、表是否初始化、目标/计划数 |
| GET | `/api/coach/overview` | 训练档案摘要、目标进度、active 计划、规则建议 |
| GET | `/api/coach/profile?format=local\|llm` | 本地档案或最小化 LLM payload 预览 |
| GET | `/api/coach/goals` | 目标与进度 |
| GET | `/api/coach/goals/{goal_id}` | 单个目标与进度 |
| POST | `/api/coach/goals` | 创建目标 |
| POST | `/api/coach/goals/{goal_id}` | 更新目标 |
| POST | `/api/coach/goals/{goal_id}/archive` | 归档目标 |
| POST | `/api/coach/recommendations` | 规则建议或显式 AI 建议 |
| GET | `/api/coach/plans` | 计划列表 |
| GET | `/api/coach/plans/{plan_id}` | 计划详情 |
| POST | `/api/coach/plans/generate` | 生成本地模板或 AI 计划 |
| POST | `/api/coach/plans/{plan_id}/activate` | 激活计划 |
| POST | `/api/coach/plans/{plan_id}/archive` | 归档计划 |

写操作必须带 `X-Mi-Fitness-Confirm: coach`。AI 调用还需要请求体中的 `consent=true` 和已记录的远程同意；远程同意只能通过交互式 `mi-fitness-bridge coach setup` 授予。响应不包含 `userId`、API key、prompt 或 response。详细说明见 [docs/coach.md](coach.md)。

### `GET /api/sync/status`

返回每种数据类型最近一次同步的状态，以及当前网页同步任务是否仍在运行。

```json
{
  "active": false,
  "syncId": "9f0c...",
  "state": "completed",
  "lastErrorCode": null,
  "lastErrorMessage": null,
  "items": [
    {
      "dataType": "sleep",
      "lastStatus": "ok",
      "lastSyncedAt": "2026-11-12T10:30:12+00:00",
      "recordsAdded": 12,
      "recordsUpdated": 0,
      "recordsSkipped": 0,
      "errorCode": null,
      "source": "web",
      "incremental": true,
      "requestedStartDate": null,
      "requestedEndDate": null
    }
  ]
}
```

`lastStatus` 取值：`ok`、`partial`、`error`、`running`、`cancelled`、`never`、`unknown`。旧版本数据库只有 `sync_state` 水位时，会显示 `unknown` + `source: "legacy"`。网页同步遇到登录失效时，`lastErrorCode` 为 `CREDENTIALS_INVALID`，前端会引导到「设置」页重新登录。

### `POST /api/sync`

启动本地同步。使用钥匙串中已配置的账号，不接收任何凭证字段。

请求头：

```
Content-Type: application/json
X-Mi-Fitness-Confirm: sync
```

请求体：

```json
{
  "dataTypes": ["sleep"],
  "full": false,
  "startDate": "2026-09-01",
  "endDate": "2026-09-30"
}
```

- `dataTypes` 省略时同步全部支持的类型；空数组非法。
- 省略 `startDate`/`endDate` 时为默认增量模式：从 `sync_state.last_record_timestamp` 继续；没有水位时使用配置的默认回看窗口（默认 30 天）。
- `startDate`/`endDate` 必须同时提供，使用 `YYYY-MM-DD`，包含首尾日期；单次最多 31 天。显式日期会忽略水位，只同步该范围。
- `full=true` 忽略水位，但仍受显式日期或默认回看窗口限制；它不会扩大日期范围，也不会同步全部历史。
- 请求体中的 `passToken`、`pass_token` 等未知字段会返回 `422`；日期缺失一半、顺序颠倒或超过 31 天返回 `422 INVALID_SYNC_RANGE`。

成功返回 `202 Accepted`：

```json
{"syncId": "9f0c...", "status": "accepted", "message": "同步已开始，请轮询同步状态。"}
```

随后轮询 `GET /api/sync/status`。同步在后台运行；页面关闭不会自动取消。同一网页进程同时只允许一个同步任务。

## 错误信封

所有预期错误返回同一形状：

```json
{
  "error": {
    "code": "WORKOUT_NOT_FOUND",
    "message": "没有找到这场运动，可能尚未同步或已被删除。",
    "requestId": "354ec1b4620b4e049b21d2b971dd76b9",
    "details": [{"field": "query.date", "message": "..."}]
  }
}
```

| 状态码 | code | 场景 |
| --- | --- | --- |
| 200 | — | 成功 |
| 404 | `WORKOUT_NOT_FOUND` | 指定运动不存在 |
| 404 | `ROUTE_NOT_FOUND` | 接口路径不存在 |
| 404 | `NO_DATA` | 数据库没有健康数据，或指定账号无数据 |
| 403 | `SYNC_CONFIRMATION_REQUIRED` | `POST /api/sync` 缺少确认头 |
| 403 | `SETTINGS_CONFIRMATION_REQUIRED` | 设置写操作缺少 `X-Mi-Fitness-Confirm: settings` |
| 403 | `COACH_CONFIRMATION_REQUIRED` | coach 写操作缺少 `X-Mi-Fitness-Confirm: coach` |
| 405 | `METHOD_NOT_ALLOWED` | 接口不支持该请求方法 |
| 404 | `GOAL_NOT_FOUND` / `PLAN_NOT_FOUND` | coach 目标或计划不存在 |
| 409 | `COACH_NOT_INITIALIZED` | coach 表尚未创建 |
| 409 | `COACH_DISABLED` | coach AI 未启用或未配置 |
| 409 | `LLM_CONSENT_REQUIRED` | 缺少远程 AI 同意 |
| 422 | `COACH_VALIDATION_FAILED` | coach 目标/计划未通过校验 |
| 409 | `AMBIGUOUS_USER` | 数据库包含多个账号且未设置 `MI_FITNESS_WEB_USER_ID` |
| 409 | `SYNC_IN_PROGRESS` | 网页同步任务仍在运行 |
| 409 | `CREDENTIALS_MISSING` | 本机钥匙串中尚未配置小米凭证 |
| 409 | `LLM_CONSENT_REQUIRED` | 远程 AI 端点缺少同意记录 |
| 409 | `QR_LOGIN_IN_PROGRESS` | 已有扫码登录会话在进行中 |
| 429 | `QR_RATE_LIMITED` | 扫码登录创建过于频繁 |
| 429 | `ACCOUNT_RATE_LIMITED` | 手动登录尝试过于频繁 |
| 404 | `QR_SESSION_NOT_FOUND` | 扫码会话不存在或已被清理 |
| 502 | `QR_LOGIN_START_FAILED` | 无法启动扫码登录（风控/上游异常/不安全 URL） |
| 401 | `ACCOUNT_LOGIN_FAILED` | 设置页提交的 user_id/passToken 无效或已过期 |
| 502 | `ACCOUNT_CONNECT_FAILED` | 无法连接小米云（网络/代理问题，或上游异常） |
| 422 | `ACCOUNT_USER_ID_REQUIRED` | 首次登录未提供 user_id，且钥匙串中没有已保存账户 |
| 504 | `ACCOUNT_LOGIN_TIMEOUT` | 登录小米云超时 |
| 503 | `KEYRING_UNAVAILABLE` | 无法写入操作系统钥匙串 |
| 500 | `SETTINGS_STORAGE_ERROR` | 无法保存 `config.json` |
| 422 | `COACH_SETTINGS_INVALID` | AI 配置不合法，或启用 AI 所需 Key 缺失 |
| 422 | `VALIDATION_ERROR` | 日期、range、limit 等参数不合法 |
| 422 | `INVALID_DATA_TYPES` | 同步请求包含不支持的数据类型 |
| 422 | `INVALID_SYNC_RANGE` | 同步日期缺失一半、顺序颠倒或超过 31 天 |
| 500 | `QUERY_ERROR` | 读取数据库时发生非预期错误 |
| 500 | `INTERNAL_ERROR` | 未捕获的服务器错误 |
| 503 | `DATABASE_UNAVAILABLE` | 数据库不存在、结构过旧或无法打开 |
| 503 | `DATABASE_LOCKED` | 同步进程正在占用数据库 |
| 503 | `DATABASE_ERROR` | 底层 SQLite 错误兜底 |

错误消息是面向用户的简短中文提示；`code` 稳定，适合程序判断。`requestId` 与响应头 `X-Request-ID` 对应，便于排查。

## 同步记录与增量策略

每次同步会在 SQLite 的 `sync_runs` 表写入一行分类记录：

| 字段 | 含义 |
| --- | --- |
| `sync_id` | 一次完整同步的标识，CLI/网页/MCP 共用 |
| `data_type` | 数据类型 |
| `source` | `cli` / `mcp` / `web` |
| `status` | `running` / `ok` / `partial` / `error` / `cancelled` |
| `started_at` / `finished_at` | 开始/结束时间 |
| `records_added/updated/skipped` | 计数 |
| `error_code` | 异常类型（不保存异常文本或健康数据） |
| `requested_start_date/end_date` | 用户显式指定的范围（未指定为 `null`） |
| `incremental` | 是否使用增量水位 |

默认行为：

- CLI 不传 `--start-date`/`--end-date` 时按上次水位增量同步；`--full` 忽略水位。
- 网页同步默认增量；勾选“完整同步”等同于 `full=true`，仍只覆盖默认回看窗口。
- 网页选择“指定时间段”后会提交 `startDate`/`endDate`，只同步该范围（最多 31 天），并自动忽略水位。
- MCP `sync_data` 的 `force_full_sync` 也会记录到 `sync_runs`，`source=mcp`。
- 同步失败不会清除 `sync_state` 水位；下次仍从最后一次成功位置继续。
- 不要在 CLI、MCP 和网页之间同时触发同步；SQLite 会串行化写入，但并发任务可能互相等待。

## 连接前端

```bash
# frontend/.env.local（已被 *.local 忽略）
VITE_API_BASE_URL=http://127.0.0.1:8765/api
```

然后：

```bash
cd frontend
pnpm dev
```

未设置 `VITE_API_BASE_URL` 时，前端使用合成演示数据；设置后使用本地 API，并隐藏“演示数据”标识。

## 实现参考

- FastAPI / Pydantic 的依赖注入、响应模型、自动 OpenAPI；
- 统一错误信封参考 RFC 7807 Problem Details 的结构，但保留 `error.code` 便于前端本地化；
- 标准 HTTP 状态码、`X-Request-ID`、`Cache-Control: no-store`；
- 查询使用只读 repository/service 分层；SQLite 以 `mode=ro` 打开，不执行 schema migration。coach 写请求使用短生命周期可写连接，只写 coach 表；
- CORS 仅允许本地前端来源，不允许凭证模式。

## 限制

- 这是单用户、本机 API，没有登录/鉴权；只允许监听回环地址，不要暴露到公网。查询只读；`POST /api/sync`、`POST /api/settings/*` 和 `POST /api/coach/*` 是显式本机写动作，分别必须带 `X-Mi-Fitness-Confirm: sync|settings|coach`。设置写操作只改系统钥匙串和 `config.json`；coach 写操作只改本地 coach 表。扫码登录是对小米的显式网络请求，有单会话、次数、间隔和总时长上限；失败时仍可用整段 Cookie 手动登录。
- 旧 `/api/goals` 固定返回空列表；新目标页使用 `/api/coach/*`。
- 某些汇总字段取决于设备和上游数据，可能为 `null`。
- `daily_activity` 的 `activeMinutes`、`floors`、`totalKcal` 当前适配器通常不填，因此多为 `null`。
- 骑行踏频（通道 50）当前未被持久化；`workout_detail_samples.cadence` 表示跑步步频。
