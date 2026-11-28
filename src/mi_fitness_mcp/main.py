"""Command-line interface for Mi Fitness Data Bridge."""

import argparse
import asyncio
import getpass
import sys
import uuid

from mi_fitness_mcp.adapters.mi_fitness_cloud import MiFitnessCloudAdapter
from mi_fitness_mcp.auth import (
    coach_llm_key_configured,
    keyring_backend_warning,
    load_mi_fitness_token,
    mask_account_id,
    save_mi_fitness_token,
)
from mi_fitness_mcp.coach.cli import interactive_coach_setup, register_coach_parser
from mi_fitness_mcp.config import (
    Config,
    get_config_path,
    load_config,
    resolve_database_path,
    save_config,
)
from mi_fitness_mcp.export import DATASETS, export_database
from mi_fitness_mcp.server import main as server_main
from mi_fitness_mcp.services.sync_service import SyncService
from mi_fitness_mcp.storage import Database

PROGRAM_NAME = "mi-fitness-bridge"


def _apply_database_override(config: Config, args) -> Config:
    """CLI --db beats MI_FITNESS_DB_PATH, which beats the configured/default path."""
    override = resolve_database_path(getattr(args, "db", None))
    if override is not None:
        config.database_path = override
    return config


def _warn_on_weak_keyring() -> None:
    warning = keyring_backend_warning()
    if warning:
        print(f"⚠️  警告： {warning}")
        print()



def _create_cloud_adapter(
    user_id: str, pass_token: str, config: Config
) -> MiFitnessCloudAdapter:
    adapter = MiFitnessCloudAdapter(
        user_id=user_id,
        pass_token=pass_token,
        region=config.region,
    )
    adapter.http_timeout = config.http_timeout_seconds
    adapter.request_retries = config.request_retries
    adapter.max_pages = config.max_pages
    return adapter


async def _check_adapter_health(
    adapter, timeout_seconds: float | None = None
) -> tuple[bool, list[str], str | None]:
    async def check() -> tuple[bool, list[str], str | None]:
        connected = await adapter.connect()
        region = getattr(adapter, "region", None)
        data_types = adapter.get_available_data_types() if connected else []
        return connected, data_types, region

    try:
        if timeout_seconds is None:
            return await check()
        return await asyncio.wait_for(check(), timeout=timeout_seconds)
    finally:
        if hasattr(adapter, "close"):
            await adapter.close()


def cmd_setup(args):
    # Credentials are only accepted interactively: CLI flags would leave the
    # passToken in shell history.
    _warn_on_weak_keyring()
    print(f"{PROGRAM_NAME} - 配置向导")
    print("=" * 50)
    print()
    user_id = input("Mi Fitness user_id： ").strip()
    pass_token = getpass.getpass("Mi Fitness passToken： ").strip()
    region = input("区域 [cn]： ").strip() or "cn"
    if not user_id or not pass_token:
        print("❌ 必须提供 user_id 和 passToken")
        sys.exit(1)
    save_mi_fitness_token(user_id, pass_token)
    config = load_config()
    config.mode = "mi_fitness_cloud"
    config.region = region
    save_config(config)
    print("✅ Mi Fitness 配置已保存！")
    if getattr(args, "with_coach", False):
        interactive_coach_setup(config)


def cmd_doctor(args):
    print(f"{PROGRAM_NAME} - 诊断")
    print("=" * 50)
    print()
    config_path = get_config_path()
    print(f"配置文件： {config_path}")

    if not config_path.exists():
        print("❌ 未找到配置文件")
        print(f"   请运行： {PROGRAM_NAME} setup")
        print("   user_id / passToken 的获取方法见 README「配置」一节的")
        print("   「如何获取 user_id 和 passToken」（README.en.md → Configure →")
        print("   “How to get user_id and passToken”）")
        sys.exit(1)

    healthy = True
    try:
        config = _apply_database_override(load_config(), args)
        print("✅ 配置已加载")
        _warn_on_weak_keyring()
        print(f"   模式： {config.mode}")
        if config.mode == "not_configured":
            print("❌ 服务尚未配置")
            print(f"   请运行： {PROGRAM_NAME} setup")
            healthy = False

        user_id, pass_token = load_mi_fitness_token()
        if user_id and pass_token:
            print("✅ 已找到 Mi Fitness 凭据")
            print(f"   User ID: {mask_account_id(user_id)}")
            print(f"   Region: {config.region}")
            adapter = _create_cloud_adapter(user_id, pass_token, config)
            connected, data_types, region = asyncio.run(
                _check_adapter_health(adapter, config.health_check_timeout_seconds)
            )
            print(f"   连接状态： {'✅' if connected else '❌'}")
            if connected:
                print(f"   识别到的区域： {region}")
                print(f"   数据类型： {', '.join(data_types)}")
            else:
                healthy = False
        else:
            print("❌ 未找到 Mi Fitness 凭据")
            print(f"   请运行： {PROGRAM_NAME} setup")
            healthy = False

        print()
        print(f"数据库： {config.database_path}")
        if resolve_database_path(getattr(args, "db", None)) is not None:
            # 非默认路径（--db 或 MI_FITNESS_DB_PATH）：Windows 上本工具不会为
            # 自定义位置设置 ACL，只提醒用户自行确认，不写 icacls。
            print("⚠️  警告： 正在使用非默认数据库路径（--db 或 MI_FITNESS_DB_PATH）")
            print("   Windows 下自定义路径不会自动收紧 ACL，请自行确认该数据库文件")
            print("   仅当前用户可读写（可用 icacls 检查）。")
        if config.database_path.exists():
            Database(config.database_path)
            print("✅ 数据库可用")
        else:
            print("ℹ️  数据库将在首次运行时创建")

        print()
        print("Coach（可选）：")
        print(f"   启用： {'是' if config.coach.enabled else '否'}")
        print(f"   供应商： {config.coach.llm.provider} / {config.coach.llm.model}")
        key_state = "未启用 AI"
        if config.coach.enabled:
            key_state = (
                "已配置"
                if coach_llm_key_configured(config.coach.llm.provider)
                else "未配置"
            )
        print(f"   API Key： {key_state}")
        print(f"   远程同意： {config.coach.llm.remote_consent_at or '未记录'}")
        import importlib.util

        print(
            "   Anthropic SDK： "
            f"{'已安装' if importlib.util.find_spec('anthropic') else '未安装'}"
        )
        try:
            from mi_fitness_mcp.storage.coach import CoachStore

            store = CoachStore(Database(config.database_path))
            print(f"   coach 表： {'可用' if store.schema_initialized() else '未初始化'}")
            print(
                f"   目标/计划： {store.count_goals()} / "
                f"{len(store.list_plans(limit=500))}"
            )
        except Exception as exc:
            print(f"   coach 状态读取失败： {exc}")
    except Exception as e:
        print(f"❌ 加载配置失败： {e}")
        sys.exit(1)

    if not healthy:
        sys.exit(1)


async def cmd_sync_async(args):
    print(f"{PROGRAM_NAME} - 同步")
    print("=" * 50)
    print()

    try:
        config = _apply_database_override(load_config(), args)
    except Exception as e:
        print(f"❌ 加载配置失败： {e}")
        sys.exit(1)

    if config.mode == "not_configured":
        print("❌ 服务尚未配置")
        print(f"   请运行： {PROGRAM_NAME} setup")
        sys.exit(1)

    user_id, pass_token = load_mi_fitness_token()
    if not user_id or not pass_token:
        print("❌ 未找到 Mi Fitness 凭据")
        print(f"   请运行： {PROGRAM_NAME} setup")
        sys.exit(1)

    db = Database(config.database_path)
    adapter = _create_cloud_adapter(user_id, pass_token, config)
    try:
        if not await adapter.connect():
            print("❌ 无法连接到 Mi Fitness API")
            sys.exit(1)

        sync_service = SyncService(
            adapter,
            db,
            default_lookback_days=config.default_lookback_days,
            chunk_days=config.sync_chunk_days,
        )
        sync_id = str(uuid.uuid4())
        full_sync = bool(getattr(args, "full", False))
        if not args.start_date and not args.end_date:
            print("未指定日期：按上次同步水位或默认回看窗口进行增量同步。")
        if full_sync:
            print("完整同步模式：忽略增量水位，仍受日期范围限制。")
        data_types = [args.type] if args.type else adapter.get_available_data_types()
        print(f"正在同步 {len(data_types)} 种数据类型...")
        print()
        had_failures = False
        for data_type in data_types:
            try:
                result = await asyncio.wait_for(
                    sync_service.sync_data_type(
                        data_type=data_type,
                        start_date=args.start_date,
                        end_date=args.end_date,
                        force_full=full_sync,
                        sync_id=sync_id,
                        source="cli",
                    ),
                    timeout=config.sync_type_timeout_seconds,
                )
                status = result.get("status", "ok")
                if status == "ok":
                    range_text = (
                        f" ({result['start_date']} → {result['end_date']})"
                        if result.get("start_date") and result.get("end_date")
                        else ""
                    )
                    print(
                        f"✅ {data_type}: 新增 {result['added']} 条，"
                        f"更新 {result['updated']} 条{range_text}"
                    )
                else:
                    had_failures = True
                    marker = "\u26a0\ufe0f" if status == "partial" else "\u274c"
                    error = result.get("error", "no error detail")
                    print(
                        f"{marker} {data_type}: status={status}, "
                        f"added={result.get('added', 0)}, "
                        f"updated={result.get('updated', 0)}, error={error}"
                    )
            except Exception as e:
                had_failures = True
                print(f"❌ {data_type}: {e}")

        print()
        if had_failures:
            print("同步结束，但存在失败或部分成功的数据类型。")
            sys.exit(1)
        print("同步完成！")

    finally:
        await adapter.close()


def cmd_sync(args):
    asyncio.run(cmd_sync_async(args))


def cmd_export(args):
    try:
        config = _apply_database_override(load_config(), args)
        written = export_database(
            config.database_path,
            args.output,
            output_format=args.format,
            dataset=args.type,
            start_date=args.start_date,
            end_date=args.end_date,
        )
    except Exception as exc:
        print(f"Export failed: {exc}")
        sys.exit(1)

    print("Export completed")
    for path in written:
        print(f"   {path}")
    empty_datasets = [name for name, count in written.row_counts.items() if count == 0]
    if empty_datasets:
        print(f"Warning: no rows found for selected dataset(s): {', '.join(empty_datasets)}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME, description="Local-first Mi Fitness health data bridge"
    )
    db_help = (
        "SQLite 数据库路径（优先级高于 MI_FITNESS_DB_PATH 环境变量和默认位置）"
    )
    subparsers = parser.add_subparsers(dest="command", help="可用命令")
    serve_parser = subparsers.add_parser("serve", help="运行 MCP Server")
    serve_parser.add_argument("--db", help=db_help)

    web_parser = subparsers.add_parser(
        "web", help="运行本地只读 Web API（默认 127.0.0.1:8765）"
    )
    web_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="监听地址（默认 127.0.0.1；请勿暴露到公网）",
    )
    web_parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    web_parser.add_argument("--db", help=db_help)

    desktop_parser = subparsers.add_parser(
        "desktop",
        help="启动本地桌面模式（回环 API + 内置前端 + 浏览器）",
    )
    desktop_parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="首选监听端口（默认 8765；被占用时自动改用空闲端口）",
    )
    desktop_parser.add_argument(
        "--no-browser",
        action="store_true",
        help="不自动打开系统浏览器",
    )
    desktop_parser.add_argument("--db", help=db_help)

    setup_parser = subparsers.add_parser("setup", help="配置服务")
    setup_parser.add_argument("--mode", choices=["mi_fitness_cloud"], help="配置模式")
    setup_parser.add_argument("--region", help="云端区域")
    setup_parser.add_argument(
        "--with-coach",
        action="store_true",
        help="在 Mi Fitness 配置后继续配置可选的 AI coach",
    )

    doctor_parser = subparsers.add_parser("doctor", help="检查配置并诊断问题")
    doctor_parser.add_argument("--db", help=db_help)

    sync_parser = subparsers.add_parser("sync", help="从数据源同步数据")
    sync_parser.add_argument(
        "--type",
        choices=[
            "daily_activity",
            "body_measurements",
            "heart_rate",
            "sleep",
            "workouts",
            "workout_detail",
            "spo2",
            "stress",
            "abnormal_heart_beat",
        ],
        help="要同步的数据类型",
    )
    sync_parser.add_argument("--start-date", help="开始日期（YYYY-MM-DD）")
    sync_parser.add_argument("--end-date", help="结束日期（YYYY-MM-DD）")
    sync_parser.add_argument(
        "--full",
        action="store_true",
        help="忽略增量水位；仍按日期范围或默认回看窗口同步",
    )
    sync_parser.add_argument("--db", help=db_help)

    export_parser = subparsers.add_parser("export", help="Export normalized local data")
    export_parser.add_argument("--format", choices=["json", "csv"], default="json")
    export_parser.add_argument("--type", choices=list(DATASETS), help="Export one dataset only")
    export_parser.add_argument("--start-date", help="Start date (YYYY-MM-DD)")
    export_parser.add_argument("--end-date", help="End date (YYYY-MM-DD)")
    export_parser.add_argument(
        "--output",
        default="exports",
        help="JSON file path or CSV output directory",
    )
    export_parser.add_argument("--db", help=db_help)

    database_parser = subparsers.add_parser(
        "database",
        help="查看或配置本地 SQLite 数据库路径",
    )
    database_subparsers = database_parser.add_subparsers(
        dest="database_command", required=True
    )
    database_set_parser = database_subparsers.add_parser(
        "set", help="设置数据库文件路径（安装器也会调用）"
    )
    database_set_parser.add_argument(
        "--path",
        required=True,
        help="SQLite 数据库文件的绝对路径（.db/.sqlite/.sqlite3）",
    )
    database_set_parser.add_argument(
        "--if-missing",
        action="store_true",
        help="仅在 config.json 尚不存在时写入，避免覆盖已有配置",
    )
    database_set_parser.add_argument(
        "--initialize",
        action="store_true",
        help="写入配置后立即创建数据库表结构",
    )
    database_subparsers.add_parser(
        "status", help="显示配置文件与当前数据库路径"
    )

    register_coach_parser(subparsers, db_help)

    args = parser.parse_args(argv)
    if args.command == "serve" or args.command is None:
        asyncio.run(server_main(db_path=resolve_database_path(getattr(args, "db", None))))
    elif args.command == "web":
        from mi_fitness_mcp.web.cli import run_web

        run_web(
            host=args.host,
            port=args.port,
            db_path=resolve_database_path(args.db),
        )
    elif args.command == "desktop":
        from mi_fitness_mcp.web.cli import run_desktop

        run_desktop(
            port=args.port,
            db_path=resolve_database_path(args.db),
            open_browser=not args.no_browser,
        )
    elif args.command == "setup":
        cmd_setup(args)
    elif args.command == "doctor":
        cmd_doctor(args)
    elif args.command == "sync":
        cmd_sync(args)
    elif args.command == "export":
        cmd_export(args)
    elif args.command == "database":
        from mi_fitness_mcp.cli_database import run_database

        sys.exit(run_database(args))
    elif args.command == "coach":
        from mi_fitness_mcp.coach.cli import run_coach

        run_coach(args)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
