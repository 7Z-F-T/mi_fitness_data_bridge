# 打包与发版方案

> 目标：把「Python 后端 + 本地 Web 前端 + SQLite 缓存 + 可选 AI/MCP」打包成桌面/移动端可安装产物。所有平台都保持本地优先：只监听回环地址、凭证进系统钥匙串、无遥测、无托管服务。
>
> **状态：方案文档，尚未提交打包脚本或发布 CI。** 文中的 `packaging/`、`.github/workflows/release.yml` 是 Phase 1 的落地位置；当前仓库还没有这些文件。

## 1. 总体架构

当前是「Python 服务 + 浏览器前端」的结构。打包时不要把它改成云端服务，推荐两种桌面壳：

### 方案 A：FastAPI 直接托管前端（推荐，先做）

- 构建 `frontend/dist` 并在 FastAPI 中挂载为静态站点（例如 `/`，保留 `/api` 路由）。
- 新增命令 `mi-fitness-bridge desktop`：
  1. 选一个空闲的回环端口（默认 8765，被占用则换）；
  2. 启动 uvicorn，只绑定 `127.0.0.1`；
  3. 用系统默认浏览器打开 `http://127.0.0.1:<port>/`；
  4. 进程退出时关闭服务。
- 产物体积小、无需 WebView 运行时；缺点是外观是浏览器标签页。
- Vite 生产构建建议增加 `base: './'` 或由后端统一挂载路径；确保 SPA 路由回退不吞掉 `/api`。

### 方案 B：原生 WebView 壳（可选，后续）

- `pywebview`：Windows 用 WebView2、macOS 用 WKWebView、Linux 用 WebKitGTK；仍由 Python 启动本地 API。
- 或 Tauri/Electron 作为壳，Python 后端作为 sidecar 子进程。
- 优点是有原生窗口/图标/托盘；代价是额外运行时、签名和分发复杂度。建议在方案 A 稳定后再做。

### 共同约束

- 只绑定 `127.0.0.1`/`::1`；非回环启动直接拒绝（当前 `web` 命令已实现）。
- 不内置公共证书、不做公网鉴权层；不做自动上传。
- 数据目录使用 `platformdirs`：Windows `%APPDATA%`/`%LOCALAPPDATA%`，macOS `~/Library/Application Support`，Linux `~/.config`/`~/.local/share`。
- 凭证只进 OS 钥匙串：Windows Credential Manager、macOS Keychain、Linux Secret Service（gnome-keyring/KWallet）。
- 安装包不包含 `.env.local`、数据库、导出、日志、任何真实凭证。

## 2. 平台产物矩阵

| 平台 | 主产物 | 安装器 | 构建工具 | 备注 |
| --- | --- | --- | --- | --- |
| Windows | 单文件/单目录 exe | MSI 或 Inno Setup exe | PyInstaller + WiX/Inno Setup | 优先单目录 exe（启动快、AV 误报少）；MSI 用 WiX v4 |
| macOS | `.app` + DMG | 签名/公证 DMG | PyInstaller + create-dmg + codesign/notarytool | Apple Silicon 与 Intel 分别构建；Universal2 视依赖 wheel 而定 |
| Linux | 单目录二进制 | AppImage、`.deb`；可选 `.rpm`/Flatpak | PyInstaller + linuxdeploy/appimagetool + fpm | 在较老的发行版（Ubuntu 22.04）构建，保证 glibc 基线 |
| Android | APK/AAB（可行性受限） | 应用商店/侧载 | Chaquopy 或 BeeWare（实验） | 见第 7 节；不建议本轮承诺完整 Android 客户端 |

## 3. 通用构建步骤

```bash
# 1) 前端
cd frontend
pnpm install --frozen-lockfile
pnpm build

# 2) 后端依赖（按需包含 coach/web）
pip install -e '.[coach,web]' pyinstaller

# 3) PyInstaller（Phase 1 落地后）
pyinstaller packaging/pyinstaller/mi-fitness-bridge.spec
```

建议的 PyInstaller 要点：

- `--onedir` 优先：启动快、升级时可只替换目录；`--onefile` 仅用于便携版。
- 收集 `uvicorn`、`fastapi`、`pydantic`、`keyring`、`cryptography`、`sqlite3`、`mcp`、可选 `anthropic`；按平台包含 keyring 后端（Windows/macOS/SecretService）。
- 把 `frontend/dist` 作为 data 文件打进包，后端通过环境变量或打包资源路径定位。
- 显式 `encoding="utf-8"` 的读写逻辑不变；打包后仍要验证中文路径/中文数据。
- Windows 关闭控制台窗口：`console=False` 用于桌面模式，另保留 `mi-fitness-bridge.exe serve` 控制台入口；或提供 `--noconsole` 的独立 GUI 入口。
- macOS 的 `LSMinimumSystemVersion`、图标、`Info.plist`；Linux 的 `.desktop` 文件和图标。
- 用 `--collect-submodules keyring.backends` 避免运行时找不到钥匙串后端。

## 4. Windows（exe / MSI）

### 4.1 构建

```powershell
pyinstaller packaging\pyinstaller\mi-fitness-bridge.spec
```

- 输出 `dist\mi-fitness-bridge\mi-fitness-bridge.exe`（单目录）或单文件 exe。
- 入口建议提供两个：
  - `mi-fitness-bridge.exe desktop`：无控制台，启动服务并打开浏览器；
  - `mi-fitness-bridge.exe serve`：保留控制台，用于 MCP stdio/调试。

### 4.2 MSI

- 推荐 **WiX v4**（生成 MSI）或 **Inno Setup**（生成 exe 安装器，生态更简单）。
- 默认按用户安装到 `%LOCALAPPDATA%\Programs\MiFitnessBridge`，避免管理员权限。
- 创建开始菜单快捷方式、可选桌面快捷方式、卸载项。
- 安装器只写程序文件；用户数据留在 `platformdirs` 目录，卸载时提示是否删除。
- 卸载不删除钥匙串凭证；提供设置页「删除已保存 Key/账户」或文档说明手动清理。

### 4.3 签名与 SmartScreen

- 使用 Authenticode 代码签名证书签 exe 和 MSI；时间戳服务器必须启用。
- 无签名时 SmartScreen/杀软会拦截；在 README 提供 SHA256 和构建来源说明。
- 不要为了绕过 SmartScreen 做“免杀”处理；这是安全产品，不是规避检测。

### 4.4 构建机

- GitHub Actions `windows-latest`；Python 3.11/3.12（按 CI 矩阵）。
- 产物上传为 artifact；带 `SHA256SUMS.txt`。

## 5. macOS（app / dmg）

### 5.1 构建

- PyInstaller `--windowed` 生成 `.app`；`--osx-bundle-identifier` 固定为项目域名。
- Apple Silicon 用 `macos-14`（arm64）；Intel 用 `macos-13`（x86_64）。分别构建并在文件名标注 `arm64`/`x86_64`；若依赖全部支持 universal2，可尝试 universal2。
- 用 `create-dmg` 生成 DMG，内含 Applications 快捷方式。

### 5.2 签名与公证

```bash
codesign --force --deep --options runtime --sign "Developer ID Application: ..." \
  "dist/Mi Fitness Bridge.app"
xcrun notarytool submit "Mi Fitness Bridge.dmg" \
  --apple-id "$APPLE_ID" --team-id "$TEAM_ID" --password "$APP_SPECIFIC_PASSWORD" \
  --wait
xcrun stapler staple "Mi Fitness Bridge.dmg"
```

- 需要 Apple Developer Program、Developer ID Application 证书、App-specific password（存 CI secrets）。
- `--deep` 只是便捷；更稳妥是逐个签名内部二进制（PyInstaller 的 `.so`/helper）。
- 未公证的 app 在 Gatekeeper 下需要右键打开；文档要写明，但优先做公证。
- macOS Keychain 访问可能弹出授权；测试首次启动的钥匙串读写和“始终允许”。

## 6. Linux（AppImage / deb）

### 6.1 构建

- 在 **Ubuntu 22.04** 或更老的 glibc 环境构建 PyInstaller 产物；不要在滚动发行版上构建后声称兼容旧系统。
- AppImage：`linuxdeploy` + `appimagetool`，包含 `.desktop`、图标、`AppRun`。
- `.deb`：`fpm` 或 `dh_make`/`dpkg-deb`；依赖 `libsecret-1-0`（Secret Service）、`libfuse2`（AppImage 运行时）。
- `.rpm`/Flatpak 可选；Flatpak 需要 `--filesystem` 访问用户数据目录，注意沙箱与钥匙串权限。

### 6.2 钥匙串

- Linux 需要 Secret Service：GNOME Keyring/KWallet；无桌面/无 D-Bus 环境会失败。
- 在 README 中说明：无钥匙串时不要退化为明文文件；可用 `mi-fitness-bridge setup` 会提示弱后端。
- 提供 `keyring` backend 的安装依赖说明（如 `gnome-keyring`、`libsecret`）。

### 6.3 桌面集成

- `.desktop`：`Exec=mi-fitness-bridge desktop`、`Terminal=false`、图标、类别 `Utility`。
- 默认浏览器打开本地页面；如果用户使用 Wayland，`webbrowser.open` 通常可用。

## 7. Android（APK/AAB）可行性

**结论：不建议在当前架构下直接承诺完整 Android 客户端。** 原因是后端依赖 CPython 运行时、`keyring` OS 钥匙串、SQLite、uvicorn 长驻服务、MCP stdio；Android 默认没有这些桌面能力。

### 7.1 可行路线对比

| 路线 | 做法 | 优点 | 风险/代价 |
| --- | --- | --- | --- |
| PWA/WebView 连接桌面 | Android 只做 UI，连接桌面上的本地 API | 最省事 | API 目前只监听回环；要开放 LAN 就必须加鉴权/TLS，违反当前安全模型，不推荐 |
| Chaquopy 嵌入 CPython | Android 内嵌 Python，跑 FastAPI/uvicorn；WebView 显示前端 | 真正本地运行 | 需要 Android 版 `cryptography`/`keyring`；要自定义 Android Keystore keyring 后端；前台服务、通知、电池优化；APK 大；MCP 无意义 |
| BeeWare/Briefcase | Python 直接打包 Android | 官方 Python 生态 | 同样要解决 keyring/依赖/后台服务；UI 需另做 |
| Termux | 用户自行安装 Termux 跑 CLI | 零打包成本 | 不是 APK；钥匙串可能退化；不适合普通用户 |

### 7.2 如果要做，建议的 Phase 2 设计

1. 新建独立的 Android 工程（不把 Gradle 塞进 Python 仓库根目录）。
2. 用 **Chaquopy** 嵌入 Python，只加载 `mi_fitness_mcp` 的核心 + `web`，不加载 `mcp` stdio。
3. 自定义 `keyring` 后端：Android Keystore + EncryptedSharedPreferences；禁止明文回退。
4. 前台服务托管 uvicorn（绑定 `127.0.0.1` 随机端口），WebView 加载本地前端；退出时停止服务。
5. 数据库放在 app 私有目录；导出通过 SAF（Storage Access Framework）让用户选择位置。
6. 扫码登录/整段 Cookie 粘贴的 UI 保持一致；所有网络请求仍由后端发起。
7. 仍然不做公网/多用户/托管代理；Android 端也不接受远程连接。

**本轮交付建议**：桌面三平台先落地；Android 仅提供可行性说明和 Phase 2 backlog，不发布 APK。

## 8. CI/CD 与发版流程

### 8.1 GitHub Actions 矩阵

| Job | Runner | 产物 |
| --- | --- | --- |
| test | ubuntu-latest，Python 3.11/3.12/3.13 | pytest、ruff |
| frontend | ubuntu-latest + pnpm | `frontend/dist`、类型检查 |
| windows | windows-latest | exe、MSI（可选签名） |
| macos-arm64 | macos-14 | `.app`、DMG（签名+公证） |
| macos-x86_64 | macos-13 | `.app`、DMG |
| linux | ubuntu-22.04 | AppImage、deb |
| release | ubuntu-latest | 汇总 artifact、SHA256SUMS、GitHub Release |

- 由 tag `vX.Y.Z` 触发；先跑全量测试，再构建各平台。
- 构建前统一版本号：`pyproject.toml`、`src/mi_fitness_mcp/__init__.py`、`frontend/package.json`；CI 增加一致性检查。
- Release 附件命名：`mi-fitness-bridge-<version>-windows-x64.exe`、`...-macos-arm64.dmg`、`...-linux-x86_64.AppImage`、`...-linux-amd64.deb`。
- 生成 `SHA256SUMS.txt`；可选 GitHub artifact attestations / sigstore 签名。
- 发布说明从 `CHANGELOG.md` 提取；明确“非官方/实验性”与 Android 暂不支持。

### 8.2 签名 Secrets（按需）

- Windows：`WINDOWS_CERT_PFX`、`WINDOWS_CERT_PASSWORD`。
- macOS：`APPLE_CERT_P12`、`APPLE_CERT_PASSWORD`、`APPLE_ID`、`APPLE_TEAM_ID`、`APPLE_APP_PASSWORD`。
- Linux 包签名（可选）：GPG key。
- 没有签名 secrets 时构建未签名产物，并在 Release 说明中标注；不要让 CI 因缺少证书失败（用 `if` 条件）。

### 8.3 版本与更新

- v1 不做自动更新；提供下载页和手动升级说明。
- 数据库升级保持增量 `ALTER TABLE`；安装新版本不得删除数据库。
- 卸载/升级前提示导出；钥匙串凭证不随卸载删除，提供清理命令/设置页操作。
- 后续可评估 Tauri updater 或 Sparkle/WinSparkle；引入前必须做签名和回滚设计。

## 9. 打包后的功能验收清单

- `desktop` 启动后只监听回环；非回环 `--host` 拒绝。
- 设置页可读账户状态；扫码、整段 Cookie、AI 配置均可用。
- 扫码失败（风控）时提示回退；请求次数符合预算。
- 钥匙串在 Windows/macOS/Linux 桌面环境可写；无钥匙串时明确报错，不落明文。
- SQLite 数据库在平台数据目录；升级不丢数据；导出 UTF-8/BOM 正常。
- MCP `serve` 仍可用（控制台入口）；同一数据库进程锁正常。
- 无遥测、无外部字体/地图/QR 服务；Electron/Tauri 如使用需自查网络请求。
- 安装包签名/公证通过；SHA256 校验通过；README 说明实验性/非官方。

## 10. 排期建议

1. **Phase 1（本轮后续）**：FastAPI 托管前端 + `desktop` 命令 + PyInstaller 单目录；Windows exe、macOS app、Linux AppImage 三平台 CI。
2. **Phase 2**：MSI/DMG/deb、代码签名与公证、版本一致性检查、校验和。
3. **Phase 3**：可选 pywebview/Tauri 原生壳、自动更新。
4. **Phase 4（可选）**：Android Chaquopy 原型；不承诺发布日期，不进入核心发布门禁。
