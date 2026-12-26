"""用户 + 角色 + 权限快照缓存（鉴权热路径优化）。

get_current_user 每个请求都要查一次 user + roles + permissions；
本模块把该快照缓存进 Redis，TTL 与 access token 一致（ACCESS_TOKEN_EXPIRE），
使鉴权热路径的 DB 查询降为缓存命中。

失效（写后即清，见 crud/user.py、crud/role.py 调用点）：
  - 用户角色变更 / 软删用户          -> 清该用户
  - 角色更新 / 删除（含其用户）      -> 清该角色下所有用户
  - 权限更新 / 删除（含其角色）      -> 清持有该权限的所有用户

故障策略：fail-open —— Redis 读取失败时回源 DB，不影响认证可用性
（安全边界由黑名单 / active jti 的 fail-closed 检查守住，见 utils/auth.py）。
"""
import json
import logging

from config.jwt_config import ACCESS_TOKEN_EXPIRE

logger = logging.getLogger(__name__)

SNAPSHOT_PREFIX = "user:snapshot"
_SNAPSHOT_TTL = int(ACCESS_TOKEN_EXPIRE.total_seconds())


def _key(user_id: int) -> str:
    return f"{SNAPSHOT_PREFIX}:{user_id}"


def _serialize_user(user) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "avatar": user.avatar,
        "is_active": user.is_active,
        "roles": [
            {
                "id": r.id,
                "name": r.name,
                "description": r.description,
                "permissions": [
                    {"id": p.id, "code": p.code, "name": p.name, "description": p.description}
                    for p in r.permissions
                ],
            }
            for r in user.roles
        ],
    }


def _deserialize_user(data: dict):
    from models.user import User
    from models.role import Role
    from models.permission import Permission

    roles = [
        Role(
            id=r["id"],
            name=r["name"],
            description=r["description"],
            permissions=[
                Permission(id=p["id"], code=p["code"], name=p["name"], description=p["description"])
                for p in r["permissions"]
            ],
        )
        for r in data["roles"]
    ]
    user = User(
        id=data["id"],
        username=data["username"],
        nickname=data["nickname"],
        avatar=data["avatar"],
        is_active=data.get("is_active", True),
    )
    user.roles = roles
    return user


async def get_cached_user(user_id: int):
    """命中返回重建的 User ORM 对象；未命中 / Redis 故障返回 None（调用方回源 DB）。"""
    from config.cache_config import redis_client

    try:
        raw = await redis_client.get(_key(user_id))
    except Exception:
        logger.exception("用户快照读取失败 user_id=%s，回源 DB", user_id)
        return None
    if not raw:
        return None
    try:
        return _deserialize_user(json.loads(raw))
    except Exception:
        # 序列化结构损坏时按未命中处理，回源后覆盖
        logger.exception("用户快照解析失败 user_id=%s，回源 DB", user_id)
        return None


async def cache_user(user) -> None:
    """写入用户快照。写失败仅记日志（fail-open，下次请求再回源）。"""
    from config.cache_config import redis_client

    try:
        await redis_client.setex(_key(user.id), _SNAPSHOT_TTL, json.dumps(_serialize_user(user), ensure_ascii=False))
    except Exception:
        logger.exception("用户快照写入失败 user_id=%s", user.id)


async def invalidate_user_snapshot(user_id: int) -> None:
    await _invalidate_keys([user_id])


async def invalidate_user_snapshots(user_ids) -> None:
    ids = list(user_ids)
    if ids:
        await _invalidate_keys(ids)


async def _invalidate_keys(user_ids) -> None:
    from config.cache_config import redis_client

    try:
        await redis_client.delete(*[_key(u) for u in user_ids])
    except Exception:
        logger.exception("用户快照失效失败 user_ids=%s", user_ids)


def _defer_invalidate(db, user_ids) -> None:
    """把失效登记到事务提交后执行，避免并发请求在 commit 前把旧角色写回缓存。"""
    from config.db_conf import add_post_commit_hook
    ids = list(user_ids)
    if ids:
        add_post_commit_hook(db, lambda: _invalidate_keys(ids))


def defer_invalidate_user_snapshot(db, user_id: int) -> None:
    _defer_invalidate(db, [user_id])


def defer_invalidate_user_snapshots(db, user_ids) -> None:
    _defer_invalidate(db, user_ids)
