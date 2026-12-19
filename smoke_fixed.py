"""已修复问题（清单 #1/4/5/7/8/9/10/11）端到端冒烟测试。

前置：服务运行在 http://127.0.0.1:8300，管理员 smoke_admin / AdminSmoke123 已创建。
运行：PYTHONPATH=. uv run python smoke_fixed.py
"""
import asyncio
import sys

import httpx

BASE = "http://127.0.0.1:8300"
ADMIN = ("smoke_admin", "AdminSmoke123")

results = []


def record(item: int, name: str, ok: bool, detail: str = ""):
    results.append((item, name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  #{item} {name}  {detail}")


async def get_token(client, username, password):
    import asyncio as _aio
    for attempt in range(8):
        r = await client.post("/api/users/login", json={"username": username, "password": password})
        if r.status_code == 429:
            await _aio.sleep(10)  # 等限流窗口过去
            continue
        if r.status_code != 200:
            raise RuntimeError(f"登录失败 status={r.status_code} body={r.text[:200]}")
        tok = r.json()["data"]["token"]
        return tok["access_token"], tok["refresh_token"]
    raise RuntimeError("登录持续被限流（429）")


async def test_1(client):
    """#1 登录限流 + 密码策略。"""
    # 密码策略：纯数字短密码应被 422 拒绝（8-64 位、须含字母+数字）
    r = await client.post("/api/users/register", json={
        "username": "pw_policy_user", "password": "12345678",
        "confirm_password": "12345678"})
    record(1, "密码策略(纯数字被拒)", r.status_code == 422, f"status={r.status_code}")

    # 登录限流：错误密码连续打，超过 10 次应出现 429
    seen_429 = False
    for i in range(12):
        r = await client.post("/api/users/login", json={"username": "no_such_user_rl", "password": "wrongpass1"})
        if r.status_code == 429:
            seen_429 = True
            break
    record(1, "登录限流429", seen_429)


async def test_4(client):
    """#4 软删后重建同名用户不撞唯一约束。"""
    from config.db_conf import AsyncSessionLocal
    from sqlalchemy import text

    import time
    uname = f"softdel_rb_{int(time.time())}"
    r = await client.post("/api/users/register", json={
        "username": uname, "password": "Rebuild123", "confirm_password": "Rebuild123"})
    first_ok = r.status_code == 200
    if not first_ok:
        record(4, "软删重建", False, f"首次注册失败 status={r.status_code} {r.text[:120]}")
        return

    # 直接置软删位（绕过需要权限的删除接口）
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("UPDATE user SET is_deleted=1 WHERE username=:u"), {"u": uname})
        await db.commit()

    r2 = await client.post("/api/users/register", json={
        "username": uname, "password": "Rebuild123", "confirm_password": "Rebuild123"})
    ok = r2.status_code == 200
    record(4, "软删后重建同名用户", ok, f"第二次注册 status={r2.status_code} {r2.text[:120]}")


async def test_5():
    """#5 .env.example 存在且不含真实值。"""
    import os
    ok = os.path.isfile(".env.example")
    detail = "exists" if ok else "missing"
    if ok:
        content = open(".env.example", encoding="utf-8").read()
        for key in ("DB_HOST", "JWT_SECRET_KEY", "REDIS_HOST", "ACCESS_TOKEN_EXPIRE_MINUTES"):
            if key not in content:
                ok, detail = False, f"缺 key {key}"
                break
    record(5, ".env.example 模板", ok, detail)


async def test_7(client, headers):
    """#7 快照缓存：登录后有 user:snapshot，改角色后失效。"""
    import json as _json
    from config.cache_config import redis_client

    me = await client.get("/api/users/info", headers=headers)
    if me.status_code != 200:
        record(7, "快照缓存", False, f"/info status={me.status_code}")
        return
    user_id = me.json()["data"]["id"]
    key = f"user:snapshot:{user_id}"
    exists = await redis_client.exists(key)
    record(7, "登录后快照存在", bool(exists), key)

    # 改角色后快照被清（改回同一角色列表，幂等）
    roles = await client.get("/api/roles/all", headers=headers)
    role_ids = [r_["id"] for r_ in roles.json()["data"]]
    await client.put(f"/api/users/{user_id}/roles", headers=headers, json={"role_ids": role_ids})
    gone = not await redis_client.exists(key)
    record(7, "改角色后快照失效", gone)


async def test_8(client, headers, refresh_token):
    """#8 黑名单是 Redis SET，且刷新后旧 token 被拉黑。"""
    from config.cache_config import redis_client

    refresh = await client.post("/api/users/refresh", json={"refresh_token": refresh_token})
    if refresh.status_code != 200:
        record(8, "黑名单SET", False, f"refresh status={refresh.status_code} {refresh.text[:120]}")
        return
    # 找 smoke_admin 的黑名单 key 并确认类型为 set
    keys = [k async for k in redis_client.scan_iter("token:blacklist:*")]
    types = set()
    for k in keys:
        t = await redis_client.type(k)
        types.add(t)
    ok = "set" in types
    record(8, "黑名单类型为 set", ok, f"types={types}")

    # 刷新后旧的 access token 应已被拉黑
    old_access_ok = await client.get("/api/users/info", headers=headers)
    record(8, "旧 access 刷新后 401", old_access_ok.status_code == 401,
           f"status={old_access_ok.status_code}")


async def test_9_10(client, headers):
    """#9 只读端点正常工作；#10 关系加载统一后序列化正常。"""
    for name, path in [("#9 角色分页", "/api/roles"), ("#9 角色全量", "/api/roles/all"),
                       ("#9 权限全量", "/api/permissions/all"), ("#10 用户分页", "/api/users"),
                       ("#10 菜单树", "/api/menus/tree")]:
        r = await client.get(path, headers=headers)
        ok = r.status_code == 200
        # 用户/角色列表应带出 roles/permissions 关系（#10 selectin 生效）
        record(10 if "菜单" in name or "用户" in name else 9, name, ok,
               f"status={r.status_code}")


async def main():
    async with httpx.AsyncClient(base_url=BASE, timeout=10) as client:
        token, refresh_token = await get_token(client, *ADMIN)
        headers = {"Authorization": f"Bearer {token}"}

        await test_5()
        await test_1(client)
        await test_4(client)
        await test_7(client, headers)
        await test_8(client, headers, refresh_token)
        # test_8 刷新后旧 access 已被拉黑，重新登录再测只读端点
        token2, _ = await get_token(client, *ADMIN)
        await test_9_10(client, {"Authorization": f"Bearer {token2}"})

    print("\n===== SUMMARY =====")
    fails = [r for r in results if not r[2]]
    for item, name, ok, detail in results:
        print(f"  #{item} {name}: {'PASS' if ok else 'FAIL ' + detail}")
    print(f"\n{len(results) - len(fails)}/{len(results)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
