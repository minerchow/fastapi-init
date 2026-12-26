import anyio
import bcrypt

# 登录用户不存在时也对固定假哈希跑一次 verify，抹平「存在 vs 不存在」的 bcrypt 耗时差，
# 防止时间侧信道枚举账号（见 #36）。
DUMMY_PASSWORD_HASH = "$2b$12$e9DtBq6bIiyDoQ4k4y5l/ugBFKmovzmL3Obx8Iq9s2HNTWeTBQspG"


def _to_bcrypt_bytes(password: str) -> bytes:
    # bcrypt 只处理前 72 字节，超长部分截断（与历史 passlib 行为一致）
    return password.encode("utf-8")[:72]


def get_hash_password(password: str) -> str:
    return bcrypt.hashpw(_to_bcrypt_bytes(password), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(_to_bcrypt_bytes(plain_password), hashed_password.encode("utf-8"))
    except ValueError:
        return False


# bcrypt 是刻意设计得很慢的同步 CPU 操作（约 100ms+），
# 直接在协程里调用会阻塞整个事件循环，因此统一丢到线程池执行。
# 同步版本保留给脚本等非异步环境使用。

async def get_hash_password_async(password: str) -> str:
    return await anyio.to_thread.run_sync(get_hash_password, password)


async def verify_password_async(plain_password: str, hashed_password: str) -> bool:
    return await anyio.to_thread.run_sync(verify_password, plain_password, hashed_password)
