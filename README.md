# FastAPI Init

一个基于 FastAPI 的项目脚手架，集成了 SQLAlchemy 2.0 异步 ORM、Redis 缓存、JWT 认证、RBAC 权限管理等功能。

## 技术栈

| 层级 | 技术 |
|------|------|
| 框架 | FastAPI (async) |
| ORM | SQLAlchemy 2.0 (async, MySQL via aiomysql) |
| 迁移 | Alembic |
| 认证 | JWT (access + refresh token) |
| 密码 | bcrypt |
| 缓存 | Redis (async) |
| 权限 | RBAC (角色-权限模型) |
| 包管理 | uv |

## 快速启动

```bash
# 1. 安装依赖
uv sync

# 2. 配置环境变量（见 .env 文件）

# 3. 初始化数据库（导入快照 + 迁移 + 基础数据，详见「数据库初始化」一节，顺序不能乱）
mysql -u root -p < app_db.sql
PYTHONPATH=. uv run python -m alembic upgrade head
PYTHONPATH=. uv run python scripts/init_rbac.py
PYTHONPATH=. uv run python scripts/init_menus.py

# 4. 创建/接管第一个管理员（快照里的 xiaoming 没有可用密码，用它顺手设密码并确认 admin 绑定）
PYTHONPATH=. uv run python scripts/create_admin.py xiaoming

# 5. 启动服务
uv run python -m uvicorn main:app --reload
```

启动后访问：
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

## 权限模型

项目采用 RBAC（基于角色的访问控制）模型：

```
用户(User) -- N:N --> 角色(Role) -- N:N --> 权限(Permission)
```

### 预置角色

| 角色 | 说明 |
|------|------|
| `admin` | 管理员，可管理所有资源和用户 |
| `author` | 作者，可创建/编辑自己的文章 |
| `user` | 普通用户，可查看文章 |
| `reader` | 读者，仅可查看文章 |

### 权限控制方式

路由层使用权限码依赖注入进行权限检查：

```python
from utils.permissions import require_permission, require_any_permission

# 需要指定权限
@router.delete("/items/{id}")
async def delete_item(user = Depends(require_permission("article:delete"))):
    ...

# 需要任意一个权限
@router.put("/articles/{id}")
async def update_article(user = Depends(require_any_permission(ARTICLE_UPDATE, ARTICLE_UPDATE_OWN))):
    ...
```

---

## 接口文档

### 统一响应格式

```json
{
  "code": 200,
  "message": "操作成功",
  "data": { ... }
}
```

### 认证方式

需要认证的接口在请求头中携带 JWT Token，必须严格使用 `Bearer ` 前缀（大小写不敏感，不接受裸 token）：

```
Authorization: Bearer <access_token>
```

Token 由登录/刷新接口的响应体 `data.token` 返回（`access_token` + `refresh_token`），**不使用 HttpOnly Cookie**；由前端自行保管（如内存或 localStorage）并在请求时主动放入上述请求头，登出/会话清理由前端负责删除。

---

### 1. 健康检查

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| GET | `/health` | 无 | 服务健康检查 |

---

### 2. 用户模块 (`/api/users`)

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| POST | `/api/users/register` | 无 | 用户注册（默认绑定 `user` 角色） |
| POST | `/api/users/login` | 无 | 用户登录 |
| POST | `/api/users/refresh` | 无 | 刷新 Token |
| POST | `/api/users/logout` | 登录用户 | 登出（撤销该用户全部 token） |
| GET | `/api/users/info` | 登录用户 | 获取当前用户信息 |
| PUT | `/api/users/me` | 登录用户 | 修改个人资料 |
| PUT | `/api/users/password` | 登录用户 | 修改密码 |
| GET | `/api/users` | `user:read` | 用户列表（分页） |
| POST | `/api/users` | `user:create` | 管理员创建用户 |
| GET | `/api/users/{user_id}` | `user:read` | 查看指定用户信息 |
| PUT | `/api/users/{user_id}` | `user:update` | 修改用户资料/封禁 |
| PUT | `/api/users/{user_id}/roles` | `user:assign_role` | 修改用户角色 |
| POST | `/api/users/{user_id}/restore` | `user:update` | 恢复已软删除用户 |
| DELETE | `/api/users/{user_id}` | `user:delete` | 删除用户（软删除） |

#### POST `/api/users/register` — 用户注册

**请求体：**
```json
{
  "username": "string (必填, max 50)",
  "password": "string (必填, min 6)"
}
```

**响应：**
```json
{
  "code": 200,
  "message": "注册成功",
  "data": {
    "id": 1,
    "username": "xiaoming",
    "nickname": null,
    "avatar": null,
    "roles": []
  }
}
```

#### POST `/api/users/login` — 用户登录

**请求体：**
```json
{
  "username": "string (必填)",
  "password": "string (必填)"
}
```

**响应：**
```json
{
  "code": 200,
  "message": "登录成功",
  "data": {
    "user": {
      "id": 1,
      "username": "xiaoming",
      "nickname": null,
      "avatar": null,
      "roles": [{"id": 1, "name": "admin"}]
    },
    "token": {
      "access_token": "eyJ...",
      "refresh_token": "eyJ...",
      "token_type": "bearer",
      "expires_in": 1800
    }
  }
}
```

#### POST `/api/users/refresh` — 刷新 Token

**请求头：** 无需 Authorization

**请求体：**
```json
{
  "refresh_token": "string (必填)"
}
```

**响应：**
```json
{
  "code": 200,
  "message": "Token刷新成功",
  "data": {
    "access_token": "eyJ...",
    "refresh_token": "eyJ...",
    "token_type": "bearer",
    "expires_in": 1800
  }
}
```

#### GET `/api/users/info` — 获取当前用户信息

**请求头：** `Authorization: Bearer <access_token>`

**响应：**
```json
{
  "code": 200,
  "message": "获取用户信息成功",
  "data": {
    "id": 1,
    "username": "xiaoming",
    "nickname": null,
    "avatar": null,
    "roles": [{"id": 1, "name": "admin"}]
  }
}
```

#### GET `/api/users/{user_id}` — 查看指定用户（admin）

**请求头：** `Authorization: Bearer <admin_token>`

**路径参数：** `user_id` — 用户ID

**响应：** 同上 `UserResponse` 格式

#### PUT `/api/users/{user_id}/roles` — 修改用户角色（admin）

**请求头：** `Authorization: Bearer <admin_token>`

**路径参数：** `user_id` — 用户ID

**请求体：**
```json
{
  "role_ids": [1, 2, 3]
}
```

**响应：**
```json
{
  "code": 200,
  "message": "修改用户角色成功",
  "data": {
    "id": 2,
    "username": "xiaoming2",
    "nickname": null,
    "avatar": null,
    "roles": [{"id": 1, "name": "admin"}, {"id": 3, "name": "reader"}]
  }
}
```

#### DELETE `/api/users/{user_id}` — 删除用户（admin）

**请求头：** `Authorization: Bearer <admin_token>`

**路径参数：** `user_id` — 用户ID

**响应：**
```json
{
  "code": 200,
  "message": "删除用户成功"
}
```

---

### 3. 文章模块 (`/api/articles`)

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/articles` | `article:read` | 文章列表 |
| GET | `/api/articles/{article_id}` | `article:read` | 文章详情 |
| POST | `/api/articles` | `article:create` | 创建文章 |
| PUT | `/api/articles/{article_id}` | `article:update` 或 `article:update:own` | 更新文章（仅 own 权限限本人文章） |
| DELETE | `/api/articles/{article_id}` | `article:delete` 或 `article:delete:own` | 删除文章（仅 own 权限限本人文章） |

#### GET `/api/articles` — 文章列表

**查询参数：**
| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `page` | int | 1 | 页码 (≥1) |
| `page_size` | int | 10 | 每页数量 (1-100) |

**响应：**
```json
{
  "code": 200,
  "message": "获取文章列表成功",
  "data": {
    "items": [
      {
        "id": 1,
        "title": "文章标题",
        "content": "文章内容",
        "user_id": 1,
        "user_name": "xiaoming",
        "created_at": "2024-01-01T00:00:00",
        "updated_at": "2024-01-01T00:00:00"
      }
    ],
    "total": 25,
    "page": 1,
    "page_size": 10,
    "total_pages": 3
  }
}
```

#### GET `/api/articles/{article_id}` — 文章详情

**请求头：** `Authorization: Bearer <token>`

**路径参数：** `article_id` — 文章ID

**响应：**
```json
{
  "code": 200,
  "message": "获取文章详情成功",
  "data": {
    "id": 1,
    "title": "文章标题",
    "content": "文章内容",
    "user_id": 1,
    "user_name": "xiaoming",
    "created_at": "2024-01-01T00:00:00",
    "updated_at": "2024-01-01T00:00:00"
  }
}
```

#### POST `/api/articles` — 创建文章

**请求头：** `Authorization: Bearer <token>`（需 `article:create` 权限）

**请求体：**
```json
{
  "title": "string (必填, max 255)",
  "content": "string (可选)"
}
```

**响应：** 返回创建后的 `ArticleResponse`

#### PUT `/api/articles/{article_id}` — 更新文章

**请求头：** `Authorization: Bearer <token>`（需 `article:update` 或 `article:update:own`）

**路径参数：** `article_id` — 文章ID

**请求体（部分更新）：**
```json
{
  "title": "新的标题 (可选)",
  "content": "新的内容 (可选)"
}
```

**注意：** 只能更新自己的文章，否则返回 `403`

**响应：** 返回更新后的 `ArticleResponse`

#### DELETE `/api/articles/{article_id}` — 删除文章

**请求头：** `Authorization: Bearer <token>`（需 `article:delete` 或 `article:delete:own`）

**路径参数：** `article_id` — 文章ID

**响应：**
```json
{
  "code": 200,
  "message": "删除文章成功"
}
```

---

### 4. 角色管理 (`/api/roles`)

> 角色管理接口按 `role:*` 权限码准入

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/roles` | `role:read` | 角色列表（分页） |
| GET | `/api/roles/all` | `role:read` | 所有角色（不分页） |
| GET | `/api/roles/{role_id}` | `role:read` | 角色详情 |
| POST | `/api/roles` | `role:create` | 创建角色 |
| PUT | `/api/roles/{role_id}` | `role:update` | 更新角色 |
| DELETE | `/api/roles/{role_id}` | `role:delete` | 删除角色 |

#### GET `/api/roles` — 角色列表

**查询参数：**
| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `page` | int | 1 | 页码 |
| `page_size` | int | 10 | 每页数量 |

**响应：**
```json
{
  "code": 200,
  "message": "获取角色列表成功",
  "data": {
    "items": [
      {
        "id": 1,
        "name": "admin",
        "description": "管理员",
        "permissions": [{"id": 1, "code": "user:manage", "name": "用户管理"}]
      }
    ],
    "total": 4,
    "page": 1,
    "page_size": 10,
    "total_pages": 1
  }
}
```

#### POST `/api/roles` — 创建角色

**请求体：**
```json
{
  "name": "string (必填)",
  "description": "string (可选)"
}
```

**响应：** 返回创建后的 `RoleResponse`

#### PUT `/api/roles/{role_id}` — 更新角色

**请求体（部分更新）：**
```json
{
  "name": "string (可选)",
  "description": "string (可选)"
}
```

#### DELETE `/api/roles/{role_id}` — 删除角色

**响应：**
```json
{
  "code": 200,
  "message": "删除角色成功"
}
```

---

### 5. 权限管理 (`/api/permissions`)

> 权限管理读接口用 `role:read`，写接口用 `role:update` / `role:delete`

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/permissions` | `role:read` | 权限列表（分页） |
| GET | `/api/permissions/all` | `role:read` | 所有权限（不分页） |
| GET | `/api/permissions/{permission_id}` | `role:read` | 权限详情 |
| POST | `/api/permissions` | `role:update` | 创建权限 |
| PUT | `/api/permissions/{permission_id}` | `role:update` | 更新权限（编码不可修改） |
| DELETE | `/api/permissions/{permission_id}` | `role:delete` | 删除权限 |

#### GET `/api/permissions` — 权限列表

**查询参数：**
| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `page` | int | 1 | 页码 |
| `page_size` | int | 10 | 每页数量 |

**响应：**
```json
{
  "code": 200,
  "message": "获取权限列表成功",
  "data": {
    "items": [
      {
        "id": 1,
        "code": "user:manage",
        "name": "用户管理",
        "description": "管理用户账号和角色"
      }
    ],
    "total": 10,
    "page": 1,
    "page_size": 10,
    "total_pages": 1
  }
}
```

#### POST `/api/permissions` — 创建权限

**请求体：**
```json
{
  "code": "string (必填, 如 article:create)",
  "name": "string (必填, 如 创建文章)",
  "description": "string (可选)"
}
```

#### PUT `/api/permissions/{permission_id}` — 更新权限

**请求体（部分更新）：**
```json
{
  "code": "string (可选)",
  "name": "string (可选)",
  "description": "string (可选)"
}
```

#### DELETE `/api/permissions/{permission_id}` — 删除权限

**响应：**
```json
{
  "code": 200,
  "message": "删除权限成功"
}
```

---

### 6. 菜单管理 (`/api/menus`)

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/menus/nav` | 登录用户 | 当前用户可见导航树（按 `user_id + 全局版本号` 缓存） |
| GET | `/api/menus/tree` | `menu:read` | 管理端全量菜单树（不分页） |
| GET | `/api/menus/{menu_id}` | `menu:read` | 菜单详情 |
| POST | `/api/menus` | `menu:create` | 创建菜单 |
| PUT | `/api/menus/{menu_id}` | `menu:update` | 更新菜单 |
| DELETE | `/api/menus/{menu_id}` | `menu:delete` | 删除菜单（软删除并归档 path） |

> 菜单树接口返回嵌套 `children` 结构；`/api/menus/nav` 仅需登录态，按菜单绑定权限与 `is_visible` 裁剪，子项全部不可见时父节点一并裁掉。

---

## 项目结构

```
fastapi-init/
├── main.py                  # 应用入口
├── config/                  # 配置层
│   ├── db_conf.py           #   数据库引擎 & 会话工厂
│   ├── jwt_config.py        #   JWT 配置
│   └── cache_config.py      #   Redis 客户端
├── models/                  # ORM 模型层
│   ├── base.py              #   Base 基类 (UTC 时间戳)
│   ├── user.py              #   User 模型 (多对多 Role)
│   ├── article.py           #   Article 模型
│   ├── role.py              #   Role 模型 & 关联表
│   └── permission.py        #   Permission 模型
├── schemas/                 # Pydantic 序列化层
│   ├── user.py              #   用户请求/响应模型
│   ├── article.py           #   文章请求/响应模型
│   ├── role.py              #   角色请求/响应模型
│   └── permission.py        #   权限请求/响应模型
├── crud/                    # 数据操作层
│   ├── user.py              #   用户 CRUD
│   ├── article.py           #   文章 CRUD
│   └── role.py              #   角色/权限 CRUD
├── routers/                 # API 路由层
│   ├── health.py            #   健康检查
│   ├── user.py              #   用户接口
│   ├── article.py           #   文章接口
│   └── role.py              #   角色/权限管理接口
├── utils/                   # 工具层
│   ├── auth.py              #   JWT 创建 & 解码
│   ├── security.py          #   密码哈希
│   ├── permissions.py       #   RBAC 权限依赖注入
│   ├── response.py          #   统一响应格式
│   └── exception_handlers.py#   全局异常处理
├── cache/                   # 缓存层
│   └── base_cache.py        #   Redis 缓存基类
├── alembic/                 # 数据库迁移
│   └── versions/            #   迁移脚本
├── scripts/                 # 初始化脚本（均为幂等，可重复执行）
│   ├── init_rbac.py         #   种权限码与角色
│   ├── init_menus.py        #   种左侧菜单树
│   └── create_admin.py      #   创建第一个管理员并绑定 admin 角色
├── .env                     # 开发环境变量
├── .env.test                # 测试环境变量
├── .env.production          # 生产环境变量
├── pyproject.toml           # 依赖配置
├── alembic.ini              # Alembic 配置
└── README.md                # 本文档
```

## 默认账号

| 用户名 | 密码 | 角色 |
|--------|------|------|
| xiaoming | 需要自行设置 | admin |
| xiaoming2 | 需要自行设置 | author |

设密码用 `PYTHONPATH=. uv run python scripts/create_admin.py xiaoming`（幂等：已存在则重置密码并确保绑定 admin，不存在则创建）。生产空库引导见「数据库初始化」一节。

## 多环境配置

| 环境 | 配置文件 | 启动命令 |
|------|----------|----------|
| 开发 | `.env` | `APP_ENV=development uv run fastapi dev main.py` |
| 测试 | `.env.test` | `APP_ENV=test uv run fastapi dev main.py` |
| 生产 | `.env.production` | `APP_ENV=production uv run uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4` |

生产环境默认关闭 `/docs`、`/redoc`、`/openapi.json`（需 `ENABLE_DOCS=true` 显式开启）；也提供 `Dockerfile`（单容器 4 worker）与 GitHub Actions CI（`.github/workflows/ci.yml` 跑 ruff + 导入/迁移链检查）。

## 数据库初始化与迁移

### 全新环境的初始化顺序

`app_db.sql` 是 Navicat 手工导出的**快照**（含开发数据、`alembic_version` 停在 `b7e1a2c3d4f5`），它本身不含 `menu` 表也不含 `menu:*` 权限码，因此导入后必须再走三步：

```bash
cd D:/work/fastapi-init

# 1) 导入快照（建库建表；已有库可跳过，直接看下一步）
mysql -u root -p < app_db.sql

# 2) 应用迁移到最新结构（当前 head = d3a9f6c1b842，建 menu 表）
set PYTHONPATH=. uv run python -m alembic upgrade head

# 3) 种权限码与角色（admin 获得全部权限码）
set PYTHONPATH=. && uv run python scripts\init_rbac.py

# 4) 种左侧菜单树（叶子按 code 反查 permission.id 做权限绑定）
set PYTHONPATH=. && uv run python scripts\init_menus.py

# 5)增加一个管理员账号
set PYTHONPATH=. && uv run python scripts\create_admin.py
```

**顺序不能颠倒，且第 3 步不是可选的。** 两个原因：

- `init_menus.py` 按权限 `code` 反查 id，码不存在时直接 `RuntimeError` 回滚，不会静默跳过绑定。
- 本项目**没有 superuser 短路**，`admin` 能过守卫纯粹因为它恰好持有全部权限码，而它的权限集是 `init_rbac.py` 里 `[p["code"] for p in PERMISSIONS]` 算出来的。只跑迁移不跑这个脚本，admin 访问 `/api/menus/*` 会全部 403。

`init_rbac.py` 与 `init_menus.py` 都可重复执行：前者按 `permission.code` / `role.name` 查找（含软删行并复活），角色-权限只增量补齐缺失关联、不删除已有授权，不会覆盖线上对预置角色的调整；后者按 `menu.path`（命中已软删除的同路径行会复活并同步字段）。重复执行不会产生重复数据。

### 生产空库引导（第一个管理员）

空库直接发布时存在一个**引导死锁**：`POST /api/users/register` 创建的用户不带任何角色，而绑角色的 `PUT /api/users/{user_id}/roles` 需要 `user:assign_role` 权限；本项目又没有 superuser 短路，所以第一个管理员无法通过 API 自己授权，必须走离线脚本。

不导入开发快照（`app_db.sql` 含开发数据，生产不建议用），完整引导四步：

```bash
# 1) 建表（纯 DDL，无任何数据）
PYTHONPATH=. uv run python -m alembic upgrade head

# 2) 种 20 个权限码 + admin/author/user 三个角色
PYTHONPATH=. uv run python scripts/init_rbac.py

# 3) 种左侧菜单树
PYTHONPATH=. uv run python scripts/init_menus.py

# 4) 创建第一个用户并绑定 admin 角色（省略密码参数则交互式输入，不落 shell 历史）
PYTHONPATH=. uv run python scripts/create_admin.py <用户名>
```

`create_admin.py` 依赖第 2 步的 admin 角色，不存在会直接报错退出；对已有用户（含软删）幂等：复活并重置密码、确保 admin 绑定，不会产生重复数据。跑完之后即可用该账号登录，在前端「用户管理」页正常建号、给其他人分配 author/user 角色。JWT 里只存 user_id，角色/权限走用户快照缓存（按 token_version 失效），绑定变更立即生效，无需重启服务。

### 校验当前状态

```bash
PYTHONPATH=. uv run python -m alembic current   # 应输出 head 的 revision
```

> **Windows 注意**：`uv run alembic ...` 会报 `error: uv trampoline failed to canonicalize script path`（uv 无法解析 venv 里的入口脚本 shim）。改用 `uv run python -m alembic ...`，或直接调用 `.venv/Scripts/python.exe -m alembic ...`，两者都绕开了那个 shim。

### 模型改动后新增迁移

```bash
# 生成（记得先确认新模型已在 models/__init__.py 里导出，否则 env.py 看不见）
PYTHONPATH=. uv run python -m alembic revision --autogenerate -m "描述"

# 应用 / 回滚一步
PYTHONPATH=. uv run python -m alembic upgrade head
PYTHONPATH=. uv run python -m alembic downgrade -1
```

**autogenerate 的结果必须人工过一遍**，它在本项目有两个已成事实的偏差：会按 ORM 声明生成 `ForeignKeyConstraint`（项目硬性禁止 DB 级外键，见 `AGENTS.md`），且会把 `is_deleted` 建成 `Integer`（`782f2e8edc1b` → 后来由 `b7e1a2c3d4f5` 改回 `Boolean`）。`d3a9f6c1b842_add_menu_table.py` 是手写的，可作为新增表的模板：不写 `ForeignKeyConstraint`、不写 `server_default`（时间戳与布尔默认都留在 Python 侧）。

### 生产风格迁移流程（手写迁移，推荐用于生产发布）

autogenerate 只适合开发环境快速迭代。生产发布的标准做法是**手写迁移脚本 → 生成 SQL 人工审核 → 在目标环境执行**，每一步变更都明确、可 review、可回滚：

**Step 1：修改模型**（`models/<module>.py`），确认新模型已在 `models/__init__.py` 导出。

**Step 2：确认当前迁移 head**（只查看，不连库）：

```bash
PYTHONPATH=. uv run python -m alembic heads
```

新迁移的 `down_revision` 必须接到这个 head 上。

**Step 3：手写迁移文件**。新建 `alembic/versions/<revision_id>_<描述>.py`，以给 `article` 加 `tags` 列为例：

```python
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'a1b2c3d4e5f6'                      # 唯一即可
down_revision: Union[str, Sequence[str], None] = 'd3a9f6c1b842'  # 上一步查到的 head
branch_labels = None
depends_on = None

def upgrade() -> None:
    # 可空 + 无默认值：MySQL 8 走 INSTANT DDL，不锁表，生产安全
    op.add_column('article', sa.Column('tags', sa.String(255), nullable=True))

def downgrade() -> None:
    op.drop_column('article', 'tags')
```

**Step 4：验证迁移链**：

```bash
PYTHONPATH=. uv run python -m alembic heads
```

应显示新 revision 为 `(head)`；若报 `Can't locate revision` 说明 `down_revision` 写错。

**Step 5：离线生成 SQL 预览**（不连库，生产上给 DBA 审核的一步）：

```bash
PYTHONPATH=. uv run python -m alembic upgrade <旧head>:<新revision> --sql
```

**Step 6：应用到数据库**：

```bash
PYTHONPATH=. uv run python -m alembic upgrade head
```

**Step 7：验证结果**：

```bash
PYTHONPATH=. uv run python -m alembic current   # 应输出新 revision (head)
```

**Step 8（可选）：演练回滚**：

```bash
PYTHONPATH=. uv run python -m alembic downgrade -1   # 撤销本次变更
PYTHONPATH=. uv run python -m alembic upgrade head   # 再应用回来
```

**生产迁移原则：**

- **迁移文件一旦合并进主干，永不修改、永不删除**——删除会导致数据库 `alembic_version` 指向不存在的 revision（版本漂移），届时 `upgrade`/`downgrade`/`stamp` 全部报 `Can't locate revision`，只能手工 UPDATE `alembic_version` 修复
- 大表加列用「可空 + 无默认值」（MySQL 8 INSTANT DDL 不锁表）；需要默认值时分三步上线：先加可空列 → 回填数据 → 再收紧约束，每步可独立回滚
- 生产执行前先在预发环境跑一遍，并用 `--sql` 预览实际 DDL
- 回滚预案就是 `downgrade()`，必须与 `upgrade()` 成对认真写

