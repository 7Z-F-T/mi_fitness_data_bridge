# AGENTS.md — 小米设备数据导出skill（mi_fitness_data_bridge）

> 本文件在原有 9 行工作规则基础上扩展。原有规则仍然有效，保留在「既有工作规则」一节。

## 项目定位

本地优先（local-first）的小米运动健康（Mi Fitness）数据桥接工具：通过非官方/实验性的小米云端适配器读取**用户本人**的健康数据，落本地 SQLite，导出 JSON/CSV 或暴露为 MCP 查询工具。核心桥接不做教练或医疗建议、不做托管账号访问、不做多用户云服务。可选的 `coach` 扩展（`.[coach]`，默认关闭）提供本地目标、训练档案和训练计划；AI 只在显式配置和同意后调用，不改变核心默认行为。

## 技术栈

- Python ≥ 3.11，hatchling 构建，src 布局 `src/mi_fitness_mcp/`
- 依赖：`mcp>=1.12,<2.0`、`pydantic>=2`、`httpx>=0.27`、`platformdirs`、`keyring>=25`（CLI 用 argparse 实现，无 click/rich）；可选 `.[coach]` 额外安装 Anthropic SDK，OpenAI 兼容接口复用 `httpx`。
- 测试：pytest + pytest-asyncio + respx（HTTP mock）；lint：ruff（line-length 100，select E/F/I/N/W/UP/B/C4/SIM，忽略 E501）

## 常用命令

```bash
pip install -e '.[dev]'
pip install -e '.[web]'
python -m pytest -q -p no:cacheprovider
python -m ruff check src tests scripts packaging
python examples/coach_synthetic_demo.py
mi-fitness-bridge web --host 127.0.0.1 --port 8765
mi-fitness-bridge coach status
```

## 前端项目（frontend/）

- 技术栈：Vue 3 + TypeScript + Vite，使用 pnpm 管理依赖；命令：`cd frontend && pnpm install && pnpm build`。
- 前端只读本地缓存或导出结果。「设置」页可在本机回环 API 上显式提交 user_id/passToken 和可选 AI Key，但**不得写入 localStorage/sessionStorage/URL 或任何持久化存储**，提交成功后立即清空输入；不得自动抓取小米登录结果，不得把凭证回传到非本机地址。整段 Cookie 解析只能在本机前端内存中完成，解析成功后立即清除原始 Cookie 串；不得把整段 Cookie 发送给 API 或第三方。
- 默认使用合成演示数据并显示“演示数据”标识；连接真实数据需本地 API（查询只读；同步和 coach 写入口均为显式 POST，分别要求 `X-Mi-Fitness-Confirm: sync|coach`；仅监听 `127.0.0.1`），禁止公网部署，且不得引入遥测或第三方分析。

## 本地 Web API（src/mi_fitness_mcp/web/）

- API 只用于本机数据看板：只允许监听回环地址（`127.0.0.1`、`localhost`、`::1`），非回环地址直接拒绝启动；默认 `127.0.0.1:8765`。查询接口仅 GET；同步入口为 `POST /api/sync`，必须带 `X-Mi-Fitness-Confirm: sync`；账户/AI 设置为 `POST /api/settings/*`，必须带 `X-Mi-Fitness-Confirm: settings`；可选 coach 写入口为 `POST /api/coach/*`，必须带 `X-Mi-Fitness-Confirm: coach`；PUT/PATCH/DELETE 一律 405，OPTIONS 仅用于本地 CORS 预检。禁止公网部署、托管代理或多用户服务。
- 查询服务必须以 `Database(..., read_only=True)` / `mode=ro` 打开，不得调用写方法或修改缓存。显式同步动作可以创建可写 `Database` 并调用 `SyncService`；coach 的 `POST` 动作使用短生命周期可写 `Database`，只写 coach 目标/计划/AI 元数据表。同步与 coach 写操作必须使用钥匙串中已有的凭证。设置接口是唯一的凭证入口：只接受 JSON 请求体，在回环地址上验证后写入系统钥匙串，**不得在响应、日志或 `config.json` 中回显/保存 passToken、完整 user_id 或 API key**；错误信息不得包含上游原文或提交值。
- 数据库 onboarding：`GET /api/system/status` 只读，不得创建/修改数据库；`POST /api/database/initialize` 只能 `CREATE TABLE`/增量 `ALTER`，不得删除数据；`POST /api/database/switch` 只接受绝对路径和 `.db`/`.sqlite`/`.sqlite3` 后缀，持久化到 `config.json`，不得移动/删除原库，`--db`/`MI_FITNESS_DB_PATH` 锁定时拒绝，同步进行中拒绝。两个写接口必须带 `X-Mi-Fitness-Confirm: database`。Windows 安装器通过 `database set --if-missing` 配置数据目录，已有 `config.json` 不得覆盖。
- 异常类型集中在 `web/exceptions.py`；所有错误返回统一 JSON 信封（`code`/`message`/`requestId`/`details`）并使用标准 HTTP 状态码；不要向客户端泄露 SQL、路径或凭证。
- 同步历史写入 `sync_runs`（分类、开始/结束、状态、计数、来源、error_code）；不得写入异常原文、解密数据或健康数值。
- 响应字段使用 Pydantic camelCase alias，与 `frontend/src/api/types.ts` 对齐；新增/修改字段时同步前端类型、`docs/web-api.md` 和测试。
- API 测试一律使用临时 SQLite + 合成记录（`tests/test_web_api.py`），不得读取真实数据库或发出真实网络请求；同步流程用 fake coordinator/monkeypatch 验证，禁止触发真实小米同步。设置接口测试（`tests/test_web_settings.py`）必须注入 fake adapter 并 monkeypatch 钥匙串/config 读写，不得读写真实钥匙串、`config.json` 或小米端点。扫码登录测试（`tests/test_web_qr_login.py`）只用 respx 模拟 `longPolling/loginUrl`、二维码图片、`lp` 与 `location`，不得请求真实小米端点。
- 扫码登录（实验性，`web/qr_login_service.py`）规则：仅用户显式点击触发；同一进程同时只允许 1 个会话；创建最少间隔 5 秒、每 10 分钟最多 5 次；会话最长 120 秒；对小米长轮询每会话最多 8 次、间隔至少 2 秒、单次超时 35 秒，单会话对小米请求总数不超过 13 次；到达终态、取消或页面卸载后立即停止后台请求。二维码 `qr`/`loginUrl`/`lp`/`serviceToken`/`cUserId`/`userId`/`passToken` 不得写入日志或响应（二维码图片 data URL 除外），所有小米 URL 必须 HTTPS 且属于 `xiaomi.com`/`mi.com`。失败必须提示回退到整段 Cookie 粘贴，不得自动重试或后台轮询。

## 打包与发版（packaging/、.github/workflows/release.yml）

- `desktop` 和打包产物只允许绑定 `127.0.0.1`；不得为非回环监听、公网代理或多用户场景添加打包配置。
- 安装包/构建产物不得包含 `.env.local`、数据库、导出、日志、真实凭证或健康数据；发布前验证只用合成/测试数据。
- `frontend/dist`、`packaging/icons/*.png|*.ico|*.icns`、`build/`、`dist/` 是生成物，不入库；`packaging/icons/icon.svg` 是源文件。
- Release 由 `vX.Y.Z` tag 触发；打 tag 前先通过 `python scripts/check_versions.py --tag ...`，并把 `CHANGELOG.md` 的 `[Unreleased]` 提升为对应版本小节。
- Windows 安装器必须按用户安装（`PrivilegesRequired=lowest`）；卸载只删除程序文件，不得删除 SQLite 缓存、导出或钥匙串凭证。Linux `.deb` 同样不得在卸载时删除用户数据。
- 签名/公证只允许通过 CI secrets（`WINDOWS_CERT_PFX`/`WINDOWS_CERT_PASSWORD`、Apple 证书/公证 secrets）注入；不得把证书、P12/PFX、密码或 app-specific password 提交到仓库，也不得加入绕过 SmartScreen/杀毒检测的步骤。缺少 secrets 时构建未签名产物并在 Release 说明中标注。

## 既有工作规则（原文保留）

- Read `PROJECT_GUIDE.md` and `README.md` before work.
- Work from the repository root; do not assume a machine-specific absolute path.
- Keep credentials, databases, exports, logs, caches, and personal health data out of Git.
- Do not duplicate this connector inside downstream projects.
- Preserve the experimental/unofficial status and upstream MIT attribution.
- Run `python -m pytest -q -p no:cacheprovider` after changes.

## Text encoding

- Pure Python project: pass `encoding="utf-8"` on every text file read/write and explicit `encoding` on `subprocess` text capture; user health data may contain Chinese.
- Export convention: JSON is UTF-8, CSV is `utf-8-sig` (BOM, so Excel opens Chinese correctly); SQLite stores text natively.

## 本仓库 agent 的搜索范围与要求

- 只允许改动本仓库；**严禁读取、复制、传输任何真实凭证与健康数据**：passToken、SQLite 库、导出文件、日志均不得入库、不得进报告、不得上传到任何第三方（.gitignore 已覆盖 `.env*`、`*.db`、`exports/`、`logs/` 等，不得绕过）。
- 适配器（`adapters/mi_fitness_cloud.py`）只访问用户本人有权访问的账号；任何测试/调试一律用合成数据（`examples/synthetic_demo.py`）或 respx mock，不得对真实小米端点发起探测性请求。
- 保持非官方/实验性定位声明与上游 MIT 归属（THIRD_PARTY_NOTICES.md），不得在 README/文档中弱化这些声明。
- `setup` 只走交互式（getpass 不回显）；`--user-id` / `--pass-token` 命令行旗标已于 2026-08-17 移除（会进 shell 历史），不得在文档/脚本中重新引入。2026-11-26 起新增本地 Web「设置」页作为交互式替代入口：仅回环监听、必须带确认头、凭证只写钥匙串且不回显；命令行旗标仍禁止。

## 可选 coach 扩展规则

- LLM API key 只允许通过交互式 `mi-fitness-bridge coach setup` 或本地 Web「设置」页写入系统钥匙串；不得进入 `config.json`、命令行参数、MCP 参数、环境变量、日志或 HTTP 响应。唯一的 HTTP 请求体入口是回环地址上的 `POST /api/settings/coach`，且必须带 `X-Mi-Fitness-Confirm: settings`。
- 远程 LLM 端点必须有 `coach setup` 或本地 Web「设置」页记录的同意；localhost/Ollama 视为本地端点。每次 AI 调用仍需显式用户动作（CLI flag / Web 按钮 / MCP `consent=true`），不得后台自动调用。
- 发送给 LLM 的 payload 只能是 `coach/profile.py` 的最小化周聚合；不得包含 `user_id`、`device_id`、GPS、原始样本、workout/sleep ID、精确日期或备注。发送前可用 `coach profile --llm-payload` 预览。
- AI 运行表只记录 provider/model/token/状态/延迟/错误码；禁止记录 prompt、response、异常原文或密钥。测试必须用 fake provider/respx，不得调用真实模型。
- coach 不提供医疗诊断、治疗、药物、饮食处方、热量缺口或极端减重建议；计划必须经过 `PlanValidator`，失败时回退本地模板。

## 升级建议有效性 / 采纳规则（本仓定制）

1. 凡涉及凭证处理、隐私数据流、MCP 工具暴露面的建议：默认从严，凡扩大凭证/数据暴露面的（如托管代理、共享 token、公网部署、非回环 Web 监听）一律**记录不做**（SECURITY.md 已明确超出安全模型）。本地回环设置页是已批准的唯一例外，必须保持确认头、钥匙串存储、不回显和回环监听四项约束。
2. 适配器协议变更（登录、加密、分页）：必须用 respx mock 补测试，禁止以真实账号请求作为验证手段。
3. 任何引入遥测/上报/联网分析的建议：默认**记录不做**（local-first 定位）。唯一例外是可选 coach 扩展中由用户显式配置、显式触发并已记录远程同意的 LLM 调用；它只能发送最小化周聚合，不得自动后台运行，不得记录 prompt/response，也不得把 API key 放入 config/argv/MCP/HTTP 响应/env。API key 只允许在回环设置页的 POST 请求体中提交一次并写入钥匙串。
4. 上游 API 变动导致的修复：属"立即做"（工具会实际失效），修复后同步 README 的实验性声明和 KNOWN_REGIONS。
5. 导出格式/查询能力增强：有效即可排期做，但导出内容不得包含 passToken 等凭证字段。

## 升级建议 backlog

（暂无。近期问题已修复；后续发现按全局规则 `github-project-evaluation/docs/agent-collab-rules.md` 收录。）
