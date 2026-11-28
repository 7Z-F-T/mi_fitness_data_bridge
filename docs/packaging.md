# 打包与发版方案

> 目标：把「Python 后端 + 本地 Web 前端 + SQLite 缓存 + 可选 AI/MCP」打包成桌面/移动端可安装产物。所有平台都保持本地优先：只监听回环地址、凭证进系统钥匙串、无遥测、无托管服务。
>
> **状态（2026-11-28）：Phase 1 + Phase 2 已落地。** 仓库已包含 `desktop` 命令、FastAPI 静态托管、PyInstaller 单目录、三平台 Release CI、版本一致性检查、发布说明提取和 `SHA256SUMS.txt`；Phase 2 增加了 Inno Setup 按用户安装器、Linux `.deb`、带 Applications 快捷方式的 DMG，以及按 secrets 条件执行的 Authenticode 签名与 Apple 签名/公证。
>
> 尚未实现：WiX MSI（本轮使用 Inno Setup 替代）、Linux GPG 包签名（可选，未接入）、pywebview/Tauri 原生壳、自动更新；Android 仍只保留第 7 节的可行性说明，不发布 APK。

## 1. 总体架构

当前是「Python 服务 + 浏览器前端」的结构。打包时不要把它改成云端服务，推荐两种桌面壳：

### 方案 A：FastAPI 直接托管前端（已实现）

- 后端查找 `frontend/dist` 并托管在 `/`，保留 `/api`、`/docs`、`/openapi.json`；SPA 路由（如 `/settings`）回退到 `index.html`。
- `mi-fitness-bridge desktop`（`web/cli.py`）：
  1. 预留一个回环监听 socket（默认 8765，被占用则用临时端口）；
  2. 启动 uvicorn，只绑定 `127.0.0.1`；
  3. 服务就绪后用系统默认浏览器打开 `http://127.0.0.1:<port>/`；
  4. 前台运行，`Ctrl+C` 停止；支持 `--no-browser`、`--db`。
- 产物体积小、无需 WebView 运行时；缺点是外观是浏览器标签页，且当前保留控制台窗口以便停止服务。
- 前端构建保持默认 `base: '/'`（后端挂在根路径）；回退逻辑不吞掉 `/api`、`/docs`、`/openapi.json`。
- 后端返回的 `index.html` 注入 `window.__MI_FITNESS_RUNTIME__={"apiBase":"/api"}`，前端优先使用同源 API；静态演示构建不注入，继续用合成数据。
- 构建产物查找顺序：显式参数 > `MI_FITNESS_WEB_DIST` > PyInstaller `_MEIPASS`/可执行文件旁 > 仓库 `frontend/dist`。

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
| Windows | 单目录 exe | Inno Setup 按用户安装器；MSI 可选 | PyInstaller + Inno Setup；WiX v4 可选 | 优先单目录 exe（启动快、AV 误报少）；安装器已实现 |
| macOS | `.app` + DMG | DMG（含 Applications 快捷方式；条件签名/公证） | PyInstaller BUNDLE + hdiutil + codesign/notarytool | Apple Silicon 与 Intel 分别构建；Universal2 视依赖 wheel 而定 |
| Linux | 单目录二进制 | AppImage、`.deb`；可选 `.rpm`/Flatpak | PyInstaller + appimagetool + dpkg-deb | 在较老的发行版（Ubuntu 22.04）构建，保证 glibc 基线 |
| Android | APK/AAB（可行性受限） | 应用商店/侧载 | Chaquopy 或 BeeWare（实验） | 见第 7 节；不建议本轮承诺完整 Android 客户端 |

Phase 1/2 当前实际发布：Windows 便携 zip + Inno Setup 按用户安装器；macOS DMG（内含 Applications 快捷方式，配置 secrets 时签名并公证）；Linux x86_64 AppImage + `.deb`。WiX MSI 与 Linux GPG 签名未接入。

## 3. 通用构建步骤

```bash
# 1) 前端
cd frontend
pnpm install --frozen-lockfile
pnpm build
cd ..

# 2) 后端依赖（按需包含 coach/web）
pip install -e '.[coach,web]' pyinstaller

# 3) 生成图标（可选；缺失时 PyInstaller 使用默认图标）
python scripts/generate_icons.py

# 4) PyInstaller 单目录
pyinstaller packaging/pyinstaller/mi-fitness-bridge.spec

# 5) 平台安装器
# Windows（需要 Inno Setup 7/6 的 ISCC.exe）
ISCC.exe /DMyAppVersion=<version> packaging\windows\mi-fitness-bridge.iss
# Linux
bash packaging/linux/build-appimage.sh <version>
bash packaging/linux/build-deb.sh <version>
# macOS
bash packaging/macos/build-dmg.sh <version> <arch>

# 6) 本地验收
mi-fitness-bridge desktop --no-browser
dist/mi-fitness-bridge/mi-fitness-bridge desktop --no-browser  # Windows 为 .exe
```

安装器脚本读取 `packaging/icons/icon.png`/`icon.ico`；缺失时先运行第 3 步。Linux 脚本可用 `MI_FITNESS_ICON` 指向自定义图标；AppImage 脚本可用 `APPIMAGETOOL` 复用已下载的 appimagetool。

已实现的 PyInstaller 要点：

- `--onedir` 优先：启动快、升级时可只替换目录；`--onefile` 仅用于便携版。
- 收集 `uvicorn`、`keyring.backends`、可选 `anthropic` 的动态子模块，并显式声明 `mcp.server`/`mcp.server.stdio`/`mcp.types`；不整体收集 `mcp`（会导入未安装的 `typer` 等可选 CLI 依赖）。
- 把 `frontend/dist` 作为 data 文件打进包（`_internal/frontend/dist`），后端通过 `sys._MEIPASS` 定位。
- 显式 `encoding="utf-8"` 的读写逻辑不变；打包后仍要验证中文路径/中文数据。
- 当前桌面产物使用**单个控制台入口**：`desktop` 前台运行、`Ctrl+C` 停止，`serve`/`sync`/`export`/`coach` 复用同一 exe。`console=False` 的独立 GUI 入口需要托盘/窗口来退出，留到 Phase 3。
- macOS 的 `LSMinimumSystemVersion`、`Info.plist` 和图标；Linux 的 `.desktop` 文件和图标均已接入。
- MCP stdio 使用现有 `sys.stdin`/`sys.stdout` 的 `AsyncFile` 包装，避免 `mcp.server.stdio` 在 Windows 上替换并关闭标准缓冲区导致退出时出现伪异常。

## 4. Windows（exe / 安装器）

### 4.1 构建

```powershell
pyinstaller packaging\pyinstaller\mi-fitness-bridge.spec
ISCC.exe /DMyAppVersion=<version> packaging\windows\mi-fitness-bridge.iss
```

- 输出 `dist\mi-fitness-bridge\mi-fitness-bridge.exe` 单目录产物。
- 当前使用一个控制台入口：
  - 双击或**无参数运行**：启动 desktop 模式并打开浏览器；控制台保留用于 `Ctrl+C` 停止；
  - `mi-fitness-bridge.exe serve`：MCP stdio/调试，同一 exe；
  - 其他命令（`sync`、`export`、`coach` 等）保持不变。
- Release CI 同时生成便携 zip `mi-fitness-bridge-<version>-windows-x64.zip` 和 Inno Setup 安装器 `...-windows-x64-setup.exe`；单文件便携版和双入口（无控制台 desktop）留到后续阶段。

### 4.2 Inno Setup 安装器（已实现）

- 使用 **Inno Setup**（`packaging/windows/mi-fitness-bridge.iss`）生成按用户安装的 exe 安装器；WiX MSI 本轮未接入。
- 默认安装到 `%LOCALAPPDATA%\Programs\MiFitnessBridge`，`PrivilegesRequired=lowest`，不需要管理员权限。
- 创建开始菜单快捷方式、可选桌面快捷方式、卸载项；快捷方式以 `desktop` 参数启动。
- 安装器询问数据目录，安装后运行 `mi-fitness-bridge.exe database set --path <dir>\mi_fitness.db --if-missing`：首次安装写入 `config.json`，升级或已有配置时保持原样。数据库表结构仍由应用首次启动时通过页面「初始化数据库」创建。
- 安装器只写程序文件和首次配置；卸载只删除安装目录。SQLite 缓存（`platformdirs`）和钥匙串凭证不会被删除；需要在设置页或系统中手动清理。
- Release CI 用 Chocolatey 安装 Inno Setup，编译后检查 setup exe 存在。

### 4.3 签名与 SmartScreen（已实现，条件式）

- 配置 `WINDOWS_CERT_PFX`（base64 编码的 PFX）和 `WINDOWS_CERT_PASSWORD` 时，CI 用 `signtool` 签主 exe 和安装器，并启用 RFC3161 时间戳（`timestamp.digicert.com`）。
- 未配置证书时跳过签名，构建和发布仍继续；Release notes 会标明 Windows 产物是否已签名。
- Release 附 `SHA256SUMS.txt`，说明构建来源。无签名时 SmartScreen/杀软可能拦截；不要为了绕过检测做“免杀”处理。

### 4.4 构建机（已实现）

- GitHub Actions `windows-latest`，Python 3.12；`.github/workflows/release.yml` 由 `vX.Y.Z` tag 触发。
- CI 安装 Inno Setup，产物上传为 artifact，最后由 release job 汇总并生成 `SHA256SUMS.txt`。

## 5. macOS（app / dmg）

### 5.1 构建

- PyInstaller spec 在 macOS 上通过 `BUNDLE` 生成 `Mi Fitness Bridge.app`，`bundle_identifier` 固定为 `io.github.shkyyy18.mi-fitness-data-bridge`。
- Apple Silicon 用 `macos-15`（arm64；`macos-14` 已于 2026-11-02 退役）；Intel 用 `macos-15-intel`（x86_64，GitHub 托管的最后一个 Intel 镜像）。分别构建并在文件名标注 `arm64`/`x86_64`。
- `packaging/macos/build-dmg.sh` 用 `ditto` 复制 app、创建 `/Applications` 快捷方式，再由 `hdiutil` 生成压缩 DMG。

### 5.2 签名与公证（已实现，条件式）

```bash
codesign --force --deep --options runtime --timestamp \
  --sign "Developer ID Application: ..." "dist/Mi Fitness Bridge.app"
xcrun notarytool submit "Mi Fitness Bridge.dmg" \
  --apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" \
  --password "$APPLE_APP_PASSWORD" --wait
xcrun stapler staple "Mi Fitness Bridge.dmg"
```

- 配置 `APPLE_CERT_P12`（base64 编码的 P12）、`APPLE_CERT_PASSWORD`、`APPLE_SIGNING_IDENTITY` 时，CI 创建临时 keychain、签名 `.app` 并校验；配置 `APPLE_ID`、`APPLE_TEAM_ID`、`APPLE_APP_PASSWORD` 时继续公证并 staple DMG。
- 缺少证书或公证 secrets 时跳过对应步骤，DMG 仍会生成；Release notes 会标明 macOS 产物是已签名/已公证、仅签名还是未签名。
- `--deep` 只是便捷；更稳妥是逐个签名内部二进制（PyInstaller 的 `.so`/helper）。
- 未公证的 app 在 Gatekeeper 下需要右键打开；正式发布应配置公证 secrets。
- macOS Keychain 访问可能弹出授权；测试首次启动的钥匙串读写和“始终允许”。

## 6. Linux（AppImage / deb）

### 6.1 构建

- 在 **Ubuntu 22.04** 或更老的 glibc 环境构建 PyInstaller 产物；不要在滚动发行版上构建后声称兼容旧系统。
- AppImage（已实现）：`packaging/linux/build-appimage.sh` 组装 PyInstaller 目录、`AppRun`、`.desktop` 和 PNG 图标，由 `appimagetool` 打包；CI 使用 `--appimage-extract-and-run`，不依赖 FUSE。`APPIMAGETOOL` 可复用已下载的工具。
- `.deb`（已实现）：`packaging/linux/build-deb.sh` 用 `dpkg-deb --build --root-owner-group` 生成 `linux-amd64.deb`；程序安装在 `/opt/mi-fitness-bridge`，`/usr/bin/mi-fitness-bridge` 为符号链接，包含 `.desktop` 与 hicolor 图标。`Depends: libsecret-1-0`，`Recommends: xdg-utils`。
- `.rpm`/Flatpak 可选；Flatpak 需要 `--filesystem` 访问用户数据目录，注意沙箱与钥匙串权限。

### 6.2 钥匙串

- Linux 需要 Secret Service：GNOME Keyring/KWallet；无桌面/无 D-Bus 环境会失败。
- 在 README 中说明：无钥匙串时不要退化为明文文件；可用 `mi-fitness-bridge setup` 会提示弱后端。
- 提供 `keyring` backend 的安装依赖说明（如 `gnome-keyring`、`libsecret`）。

### 6.3 桌面集成

- `.desktop`：`Exec=mi-fitness-bridge desktop`、`Terminal=true`、图标、类别 `Utility;Sports;`。当前保留终端窗口，便于 `Ctrl+C` 停止本地服务；托盘/原生窗口后再改回 `Terminal=false`。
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

**本轮交付**：桌面三平台 Phase 1/2 已落地；Android 仅提供可行性说明和后续 backlog，不发布 APK。

## 8. CI/CD 与发版流程

### 8.1 GitHub Actions 矩阵（已实现）

`.github/workflows/release.yml` 由 tag `vX.Y.Z` 触发；它调用 `.github/workflows/ci.yml`（新增 `workflow_call`）先跑全量测试，再并行构建：

| Job | Runner | 产物 |
| --- | --- | --- |
| test | 复用 `ci.yml`（Python 3.11/3.12/3.13、minimum-mcp、coach、frontend、windows-installer） | pytest、ruff、类型检查、Inno 脚本编译 |
| version | ubuntu-latest | 版本一致性 + tag 检查、`release-notes.md` |
| frontend | ubuntu-latest + pnpm | `frontend/dist` artifact |
| windows | windows-latest | `...-windows-x64.zip`（便携单目录）+ `...-windows-x64-setup.exe`（Inno Setup） |
| macos-arm64 | macos-15 | `...-macos-arm64.dmg`（含 Applications 快捷方式） |
| macos-x86_64 | macos-15-intel | `...-macos-x86_64.dmg` |
| linux | ubuntu-22.04 | `...-linux-x86_64.AppImage` + `...-linux-amd64.deb` |
| release | ubuntu-latest | 汇总 artifact、`SHA256SUMS.txt`、签名状态、GitHub Release |

- 构建前统一版本号：`pyproject.toml`、`src/mi_fitness_mcp/__init__.py`、`frontend/package.json`、`server.json`；`scripts/check_versions.py --tag ...` 在 version job 中强制检查。
- 发布说明由 `scripts/release_notes.py` 从 `CHANGELOG.md` 提取，并自动附加“非官方/实验性”、Android 暂不支持、校验和提示；release job 再附加 Windows/macOS 的实际签名状态。
- Windows job 用 Chocolatey 安装 Inno Setup；macOS job 在有 secrets 时导入临时 keychain、codesign、公证并 staple。
- Release job 使用 `gh release create/edit`；重复运行会覆盖附件并更新说明。
- 生成 `SHA256SUMS.txt`；GitHub artifact attestations / sigstore 签名仍为可选后续项。

### 8.2 签名 Secrets（已接入，条件式）

- Windows：`WINDOWS_CERT_PFX`（base64 编码的 PFX）、`WINDOWS_CERT_PASSWORD`。CI 用 `signtool` 签主 exe 和安装器，时间戳服务器为 `timestamp.digicert.com`。
- macOS：`APPLE_CERT_P12`（base64 编码的 P12）、`APPLE_CERT_PASSWORD`、`APPLE_SIGNING_IDENTITY`（如 `Developer ID Application: Name (TEAMID)`）、`APPLE_ID`、`APPLE_TEAM_ID`、`APPLE_APP_PASSWORD`。CI 创建临时 keychain，签 `.app` 后公证并 staple DMG。
- Linux 包签名（可选 GPG）本轮未接入。
- 缺少对应 secrets 时跳过签名/公证步骤，构建和发布继续；Release notes 的“Artifact signing”段会标明实际状态。不要把证书、P12/PFX、密码或 app-specific password 提交到仓库。

### 8.3 版本与更新

- v1 不做自动更新；提供下载页和手动升级说明。
- 打 tag 前先把 `CHANGELOG.md` 的 `[Unreleased]` 提升为 `## [X.Y.Z] - YYYY-MM-DD`；否则 release job 会明确失败（避免发布说明为空）。
- 数据库升级保持增量 `ALTER TABLE`；安装新版本不得删除数据库。
- 卸载/升级前提示导出；钥匙串凭证不随卸载删除，提供清理命令/设置页操作。
- 后续可评估 Tauri updater 或 Sparkle/WinSparkle；引入前必须做签名和回滚设计。

## 9. 打包后的功能验收清单

- `desktop` 启动后只监听 `127.0.0.1`；`web` 的非回环 `--host` 仍被拒绝。
- `desktop` 的默认端口被占用时自动改用空闲端口；`--no-browser` 可只启动服务。
- 首次启动数据库缺失时显示醒目提示，「初始化数据库」能在前台创建表结构；设置页可切换数据库且不会移动/删除原库。
- Windows 安装器的数据目录只在 `config.json` 不存在时写入；升级保留已有配置。
- 设置页可读账户状态；扫码、整段 Cookie、AI 配置均可用。
- 扫码失败（风控）时提示回退；请求次数符合预算。
- 钥匙串在 Windows/macOS/Linux 桌面环境可写；无钥匙串时明确报错，不落明文。
- SQLite 数据库在平台数据目录；升级不丢数据；导出 UTF-8/BOM 正常。
- MCP `serve` 仍可用（控制台入口）；同一数据库进程锁正常；stdin EOF 退出时 stderr 无伪 traceback。
- `frontend/dist` 被打进包，`/` 能加载看板，`/api`、`/docs`、`/openapi.json` 不被 SPA 回退吞掉。
- Windows 安装器按用户安装、创建快捷方式、卸载不删除 SQLite/钥匙串；便携 zip 可独立运行。
- Linux `.deb` 安装到 `/opt/mi-fitness-bridge`，`/usr/bin` 符号链接、`.desktop` 和图标可用；AppImage 可直接运行。
- macOS DMG 含 Applications 快捷方式；配置签名/公证 secrets 时 Gatekeeper 校验通过。
- 无遥测、无外部字体/地图/QR 服务；Electron/Tauri 如使用需自查网络请求。
- `SHA256SUMS.txt` 可校验所有附件；Release notes 标明签名/公证状态和实验性/非官方声明。未配置 secrets 的产物未签名，不应声称已签名。

## 10. 排期建议

1. **Phase 1（已完成，2026-11-28）**：FastAPI 托管前端 + `desktop` 命令 + PyInstaller 单目录；Windows zip、macOS app/DMG、Linux AppImage 三平台 Release CI；版本检查、发布说明和校验和。
2. **Phase 2（已完成，2026-11-28）**：Inno Setup 按用户安装器、Linux `.deb`、带 Applications 快捷方式的 DMG，以及条件式 Authenticode 签名和 Apple 签名/公证；WiX MSI 与 Linux GPG 签名未接入。
3. **Phase 3**：可选 pywebview/Tauri 原生壳（可去掉控制台窗口）、托盘、自动更新。
4. **Phase 4（可选）**：Android Chaquopy 原型；不承诺发布日期，不进入核心发布门禁。
