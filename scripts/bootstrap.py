"""
全新项目一键初始化：数据库迁移 → RBAC 基础数据 → 管理员账号
运行方式: PYTHONPATH=. uv run python scripts/bootstrap.py [用户名] [密码]
用户名/密码省略时默认 admin / admin123，请上线后尽快修改默认密码。
幂等可重跑：迁移由 Alembic 管理，RBAC 与管理员创建均按存在性检测。
"""
import asyncio
import sys

from config.db_conf import AsyncSessionLocal
from scripts.create_admin import create_admin
from scripts.init_rbac import init_rbac


async def run_migrations() -> None:
    """以子进程调用 Alembic，迁移入口唯一在 alembic/ 目录。"""
    import subprocess
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=".",
    )
    if result.returncode != 0:
        print("错误: 数据库迁移失败，终止初始化")
        sys.exit(1)


async def bootstrap(username: str, password: str) -> None:
    print("=== 1/3 数据库迁移 ===")
    await run_migrations()

    print("\n=== 2/3 RBAC 基础数据（角色/权限） ===")
    await init_rbac()

    print("\n=== 3/3 创建管理员并绑定 admin 角色 ===")
    await create_admin(username, password)

    print("\n初始化全部完成。")


if __name__ == "__main__":
    user = sys.argv[1] if len(sys.argv) > 1 else "admin"
    pwd = sys.argv[2] if len(sys.argv) > 2 else "admin123"
    if not pwd:
        print("错误: 密码不能为空")
        sys.exit(1)
    asyncio.run(bootstrap(user, pwd))
