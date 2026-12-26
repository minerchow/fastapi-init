# 数据库模型变更记录

> 用途：上线前数据库变更清单。凡新增表、增删/修改字段、增删索引约束，按 AGENTS.md 硬性约定第 11 条，在此追加一条记录。
> 格式：日期 | 变更内容 | 迁移 revision | 上线注意事项。

---

## 2026-12-17

### 1. 去掉 `user.username` / `role.name` 的 DB 唯一约束

- **原因**：软删除场景下「删除后重建同名」会撞唯一索引，报难懂的 IntegrityError。唯一性改由路由层预查询（过滤 `is_deleted == False`）保证，字段改普通索引。
- **迁移**：`6b69cc6b49fc`（drop_unique_username_role_name）
- **上线注意**：普通 `alembic upgrade` 即可；回滚（downgrade）会重建唯一约束，回滚前须确认库中无同名软删行。

### 2. `menu.path` 加唯一索引，删除时改名归档

- **原因**：并发下预查询拦不住重复 path 插入。配套约定：软删菜单时 path 改名为 `{path}@deleted:{id}` 腾出路径。
- **迁移**：`a1c3e7d2f4b8`（menu_path_unique）
- **上线注意**：迁移会先把已软删行的 path 批量改名（`UPDATE ... WHERE is_deleted=1 AND path NOT LIKE '%@deleted:%'`），再建唯一约束 `uq_menu_path`；若生产存在「活跃行与软删行同 path」需先人工核对改名结果。回滚只删约束，不还原归档名。

## 2026-12-26

### 3. 恢复 `user.username` / `role.name` 唯一索引 + 加 `user.token_version`（并放宽唯一列宽度）

- **原因**：#29/#30 指出去掉唯一约束后并发重名无法拦住、`get_user_by_username` 在重名时登录 500；`permission.code` 是 #4 漏网之鱼（软删后同 code 建不回来）。统一改为「DB 唯一索引 + 软删改名归档 `{值}@deleted:{id}`」。同时 `user` 加 `token_version`，使改角色/删号/刷新 token 时旧 token 立即可撤销，不依赖 Redis（#33）。
- **迁移**：`e7f4a9c2d1b3`（restore_unique_and_token_version）
- **变更明细**：
  - `user.username` VARCHAR(50) → VARCHAR(100)，普通索引 `ix_user_username` → 唯一约束 `uq_user_username`
  - `role.name` VARCHAR(50) → VARCHAR(100)，普通索引 `ix_role_name` → 唯一约束 `uq_role_name`
  - `permission.code` VARCHAR(100) → VARCHAR(150)，保留唯一约束 `code`
  - `user` 新增 `token_version INT NOT NULL DEFAULT 0`
- **上线注意**：迁移先把三张表已软删行按 `{值}@deleted:{id}` 改名归档，再建/保留唯一约束；若生产存在「活跃行与软删行同值」会先归档软删行，需上线前核对归档结果。新增列带 server_default 不会锁全表（MySQL 8 秒级加列），但大表仍需评估。`token_version` 生效后所有历史已签发 token 因缺少 `tv` 声明会 401，需客户端重新登录一次（上线前公告）。**回滚**：downgrade 删列与唯一约束并恢复普通索引，但归档名不还原、已签发的带 `tv` token 与新代码不兼容，回滚后需重新登录；回滚前确认无同名软删行冲突。

### 4. `user` 新增 `is_active`（账号封禁，#38）

- **原因**：此前只有软删除，无法「停用后保留数据/可恢复」；配合用户生命周期接口（登出/改密/改资料/管理员建号/封禁/恢复）一起落地。
- **迁移**：`c4e8b1a2f3d6`（add_user_is_active）
- **变更明细**：`user` 新增 `is_active BOOLEAN NOT NULL DEFAULT 1`
- **上线注意**：带 server_default 加列，存量用户默认启用（MySQL 8 秒级加列，基本无锁表风险）；封禁时同步自增 `token_version` 并撤销 active token，使旧 token 立即失效，且登录/鉴权均校验 `is_active`。**回滚**：downgrade 删列，回滚后已封禁账号将重新可登录，需上线前确认无正在依赖封禁状态的业务。

### 5. `article.content` 由 `TEXT` 改为 `MEDIUMTEXT`（#43）

- **原因**：MySQL `TEXT` 上限 64KB（中文约两万字），超长内容写入变 500；改用 `MEDIUMTEXT`（16MB）并同步 schema `max_length=1_000_000`。
- **迁移**：`f2b7c9d4e6a1`（article_content_mediumtext）
- **变更明细**：`article.content` `TEXT` → `MEDIUMTEXT`，可空不变。
- **上线注意**：`ALTER TABLE ... MODIFY content MEDIUMTEXT` 在 MySQL 8 为 INPLACE/LOCK=NONE 兼容（不重建表），但大表仍建议低峰执行；**回滚**：downgrade 改回 `TEXT`，若已有内容超过 64KB 会被截断或报错，回滚前须确认无超长数据。
