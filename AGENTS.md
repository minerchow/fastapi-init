# fastapi-init — FastAPI 项目架构与新增模块指南

给 AI agent 看的。新建业务模块请**照抄 `article` 模块**（`models/article.py` + `schemas/article.py` + `crud/article.py` + `routers/article.py`，就是标准范例，直接读这四个文件）。不要照抄 `user`（含注册/登录/改密等特例）。

## 技术栈

FastAPI(异步) · SQLAlchemy 2.0 async + MySQL(aiomysql) · Alembic · JWT(access+refresh) · bcrypt · Redis(异步，硬依赖：认证凭证/限流/缓存) · python-dotenv · uv

## 目录

```
main.py        # 建 app(lifespan)、CORS、注册全部路由
config/        # db_conf.py(get_db/get_read_db 同一会话依赖、AsyncSessionLocal/async_engine)、jwt_config.py、cache_config.py
models/        # 第1层 ORM。base.py: Base(带 created_at/updated_at)
schemas/       # 第2层 Pydantic
crud/          # 第3层 DB 操作，无 HTTP 逻辑
routers/       # 第4层端点。__init__.py 导出，main.py include
utils/         # auth security permissions response exception(_handlers) business_exception error_codes logger enums
cache/         # base_cache.py: BaseCache（Redis 读缓存）
scripts/       # init_rbac.py init_menus.py create_admin.py
alembic/       # 唯一迁移入口；根目录 migrations/*.sql 是遗留脚本，勿用
```

## 4 层依赖方向

`routers → crud → models/schemas/utils`；`crud → models/schemas`；`schemas`、`models` 不反向依赖项目内部。禁止 crud 引 router、model 引 schema。

## 硬性约定（读代码推不出来，必须遵守）

1. **禁止数据库层外键**：不用 `ForeignKey` / `ForeignKeyConstraint` / 任何 DB-level FK。关联字段用普通 `Integer`（按需 `index=True`），关系只靠 ORM `relationship()` 显式声明 `foreign_keys` / `primaryjoin`（见 `models/article.py`）。
2. **一律软删除**：`is_deleted` 已统一声明在 `Base`（所有模型继承即有，勿在各模型重复写）。所有查询都要带 `is_deleted == False`；delete 只置位，绝不物理删。
3. **时间戳是 UTC**：`Base.created_at`/`updated_at` 由 `models/base.py` 的 `_utcnow()` 填充（`DateTime` 无时区）。不要改成北京时间，不要自己再写一遍时间戳字段。
4. **CRUD 用 `flush()` 不用 `commit()`**：`get_db` 在 yield 成功后统一 commit、异常 rollback。`get_db` 与 `get_read_db` 是同一个依赖（按请求方法决定 GET/HEAD/OPTIONS 只读不提交、其余方法 commit），鉴权与路由共用它，单次请求只开一个 session。
5. **分页**：CRUD 用 `crud/helpers.py` 的 `paged_query`，返回 `PageResult(items/total/page/page_size/total_pages)`（空结果 `total_pages=0`，统一在此计算）；路由里用 `Query(1, ge=1)` / `Query(10, ge=1, le=100)` 直接声明。本仓库**没有** `utils/pagination.py`，不要引用不存在的依赖。
6. **准入一律用权限码常量**，禁止硬编码角色名（角色只是权限集合，改配置即可改准入）。用 `require_permission` / `require_any_permission`，常量在 `utils/permissions.py`。只有"角色本身即资源"的场景（预置角色保护、用户-角色绑定 `PUT /api/users/{id}/roles`）才用 `has_role` 判断角色名。旧的 `require_role`/`require_any_role` 已删除。
7. **新增权限码必须同步 `scripts/init_rbac.py` 并重新执行该脚本**，否则线上查不到该权限。预置角色：`admin` / `author` / `user`。
8. **属主校验两步走**：依赖写 `require_any_permission(X, X_OWN)`，函数体内再 `check_own_or_permission(user, X, obj.user_id)`——有跨属主的 `X` 直接放行，否则要求本人，不然 403。
9. **响应统一** `success_response(message=, data=)`（`utils/response.py`），体为 `{code, message, data}`。错误分两种：`raise HTTPException` 走全局 handler；业务失败 `raise BusinessException(ErrorCode.XXX)`（`utils/business_exception.py` + `utils/error_codes.py`，HTTP 200、结果看 body.code）——新增业务错误码先加进 `ErrorCode` 枚举及其 `_DEFAULT_MESSAGES` 文案。序列化用 `XResponse.model_validate(obj)`，分页用 `XListResponse(...).model_dump()`。
10. **存在性校验分工**：关联资源存在性校验放 CRUD 内（如角色/权限 id、父菜单）；路由层只做依赖注入取回的 `user` 无需重复查库。update/delete 的 CRUD 接收 ORM 对象而非 id，因此属主检查是调用方的责任。
11. **模型变更必须登记到根目录 `modifyModel.md`**：凡新增表、新增/删除/修改字段、增删索引或约束，除按流程生成并执行 Alembic 迁移外，还必须在 `modifyModel.md` 追加一条记录（日期、变更内容、涉及迁移 revision、上线注意事项如回滚方式/锁表风险/数据回填），为上线时的数据库变更清单做准备。

## 命名与结构约定

- **schemas 五件套**：`XBase` → `XCreate(XBase)`；`XUpdate` 平铺 BaseModel、字段全 Optional（配 `exclude_unset=True` 做局部更新）；`XResponse(XBase)` 加 `id`/时间戳/计算字段 + `model_config = ConfigDict(from_attributes=True)`；`XListResponse`(`items/total/page/page_size/total_pages`)。`Field(description=)` 中文可选。
- **CRUD 函数签名**：`get_x_by_id(db, x_id) -> X | None`（`result.scalars().unique().one_or_none()`）、`get_xs(db, page, page_size) -> PageResult`（内部走 `paged_query`）、`create_x(db, data, user_id)`（`X(**data.model_dump(), user_id=...)` → add → flush → refresh）、`update_x(db, obj, data)`、`delete_x(db, obj)`。全部 async，首参 `db: AsyncSession`。读查询按需 `selectinload()`。
- **路由**：`APIRouter(prefix="/api/<复数>", tags=["<复数>"])`；`routers/__init__.py` 里以 `xxx_router` 命名导出。静态路径（如 `/api/menus/nav`）必须声明在 `/{id}` 之前，否则被 int 参数捕获。
- **模型**：继承 `Base`；计算字段用 `@property`（如 `user_name`）；写 `__repr__` 便于调试。
- **关系加载单一策略**：`User.roles` / `Role.permissions` 的 `lazy="selectin"` 声明在模型上，即唯一加载策略；CRUD 读路径**不要**再叠加 `joinedload`（重复加载）。新建带关系的模型照此办理。
- **唯一字段软删归档**：`user.username` / `role.name` / `permission.code` / `menu.path` 均保留 DB 唯一索引；软删时用 `models/base.py` 的 `archive_name(value, id, max_length=列宽)`（即 `{值}@deleted:{id}`，超长自动截断原值）改名腾位。切勿去掉唯一索引改靠预查询。
- **提交后失效缓存**：角色/权限/用户变更涉及用户快照失效或 token_version 自增时，用 `utils/user_snapshot.defer_invalidate_user_snapshot(s)` 登记到 `get_db` 提交后回调（`config/db_conf.add_post_commit_hook`），不要在 commit 前直接删缓存。

## 新增模块步骤

1. `models/<m>.py` → 2. `schemas/<m>.py` → 3. `crud/<m>.py` → 4. `routers/<m>.py`
5. `uv run alembic revision --autogenerate -m "add_<m>"` → `uv run alembic upgrade head`
6. 注册路由：`routers/__init__.py`（import + `__all__`）**和** `main.py`（`from routers import ...` + `include_router`），两处都要改
7. 有新权限码 → 改 `scripts/init_rbac.py` 并重跑

## 鉴权

`POST /api/users/register|login|refresh|logout`、`GET /api/users/info`、`PUT /api/users/me|password`、`POST /api/users`（管理员建号）、`PUT /api/users/{id}`（改资料/封禁）、`POST /api/users/{id}/restore`（恢复软删）；`user.is_active` 控制封禁，封禁/改密/登出会自增 `token_version` 并撤销 active token。token 走 `Authorization: Bearer <token>`（`get_current_user` 严格校验 `Bearer ` 前缀，拒绝裸 token）。access/refresh 默认 30min / 7d，由 env `ACCESS_TOKEN_EXPIRE_MINUTES` / `REFRESH_TOKEN_EXPIRE_DAYS` 覆盖。token 在登录/刷新响应体 `data.token` 返回，不使用 HttpOnly Cookie，由前端自行保管并主动带请求头。`JWT_SECRET_KEY` 为占位值或算法不在 HS256/384/512 内时，非 development 环境直接启动失败。`get_current_user`（`utils/auth.py`）解 JWT 并校验 Redis 黑名单/active jti + DB 中 `user.token_version`（与 payload.tv 一致），返回 User ORM 对象；token_version 使改角色/删号/刷新后旧 token 立即失效且不依赖 Redis（刷新有按 user_id 加锁与复用检测）。"登录可选"场景用 `utils/permissions.get_current_user_optional`（无/无效 token 返回 None）。非 development 环境要求 `JWT_SECRET_KEY` ≥ 32 字节。

## Redis 故障策略（统一约定）

- **认证凭证 fail-closed**：`utils/auth.py` 中黑名单 / active jti 的读写，Redis 故障时抛 503 拒绝请求——凭证校验是安全边界，放行等于撤销/轮换机制失效。新增凭证校验路径必须保持这一行为。
- **限流 fail-open**：`utils/rate_limit.py` Redis 不可用时放行（限流保护可用性，不能反过来把服务打挂）。默认不信任 `X-Forwarded-For`，仅在 `TRUSTED_PROXIES` 配置可信代理时采信；阈值可由 `RATE_LIMIT_<PREFIX>_TIMES/_SECONDS` 覆盖。
- **缓存 fail-open**：`config/cache_config.py` 与 `cache/base_cache.py` Redis 故障时静默降级、回源 DB。


## 菜单模块（特例，非标准 CRUD）

`menu` 是自引用树：`parent_id` 无 DB 外键、无 relationship，`crud/menu.py` 用**一次平铺查询 + Python 内组装**（禁止递归查询 / N+1）。两个读端点：`GET /api/menus/tree`（管理端全量，不裁剪可见性）、`GET /api/menus/nav`（当前用户可见树，自上而下判可见、自下而上裁空父）。`path` 唯一性靠唯一索引 + 软删改名归档 `archive_name` 保证（与 `user.username` / `role.name` / `permission.code` 一致）。

## 环境与配置

`APP_ENV` 决定加载哪个 env 文件：development → `.env`，其余 → `.env.<APP_ENV>`（`.env.test` / `.env.production`）。`config/db_conf.py` 内含各环境 DB_CONFIG 字典，默认库名 development=`app_db`、test=`app_db_test`。

## 缓存

Redis 为硬依赖（认证凭证 fail-closed、限流与缓存 fail-open；见上节）。读多写少的接口可用 `cache/base_cache.py` 的 `BaseCache(prefix=..., default_expire=...)`：先 `await cache.get_json(key)` 命中即返回，回源后 `await cache.set(key, value)`。非默认要求，按需引入，目前仓库内无使用方（`GET /api/menus/nav` 的缓存已下沉到前端 sessionStorage，见下）。

`GET /api/menus/nav` **不做服务端缓存**，每次直接查库（2 次查询）。缓存由前端承担：导航树存 sessionStorage，菜单管理页写操作后 `refreshNav()` 强制回源刷新，登录页挂载时清除（换账号不串菜单）。

<!-- CODEGRAPH_START -->
## CodeGraph

In repositories indexed by CodeGraph (a `.codegraph/` directory exists at the repo root), reach for it BEFORE grep/find or reading files when you need to understand or locate code:

- **MCP tool** (when available): `codegraph_explore` answers most code questions in one call — the relevant symbols' verbatim source plus the call paths between them, including dynamic-dispatch hops grep can't follow. Name a file or symbol in the query to read its current line-numbered source. If it's listed but deferred, load it by name via tool search.
- **Shell** (always works): `codegraph explore "<symbol names or question>"` prints the same output.

If there is no `.codegraph/` directory, skip CodeGraph entirely — indexing is the user's decision.
<!-- CODEGRAPH_END -->
