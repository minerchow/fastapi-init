from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def archive_name(value: str, obj_id: int, max_length: int | None = None) -> str:
    """软删除时给唯一字段改名归档，腾出唯一索引空间（如 {path}@deleted:{id}）。

    max_length 给定列宽时，超长则截断原值，保证归档名不会超出 VARCHAR 列宽。
    """
    suffix = f"@deleted:{obj_id}"
    if max_length is not None and len(value) + len(suffix) > max_length:
        value = value[: max(0, max_length - len(suffix))]
    return f"{value}{suffix}"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=_utcnow,
        onupdate=_utcnow
    )
    # 所有业务表统一软删除（含 5 个模型），不再在各模型重复声明
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)