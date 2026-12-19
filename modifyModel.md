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
