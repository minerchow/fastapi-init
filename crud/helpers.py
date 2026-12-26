"""CRUD 公共样板：局部更新与分页查询。

约定：第一参数均为 ``db: AsyncSession``；本模块不依赖 fastapi。
"""
import math
from typing import Any, NamedTuple

from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession


class PageResult(NamedTuple):
    """分页查询结果，total_pages 统一在此计算（空结果时为 0），避免各路由口径不一。"""
    items: list[Any]
    total: int
    page: int
    page_size: int
    total_pages: int


def apply_updates(obj: Any, data: BaseModel, exclude: set[str] | None = None) -> None:
    """把 XUpdate(exclude_unset) 的字段 setattr 到 ORM 对象上。

    exclude 用于跳过非列字段（如 role_ids 需要走单独的关联逻辑）。
    """
    skip = exclude or set()
    for field, value in data.model_dump(exclude_unset=True).items():
        if field not in skip:
            setattr(obj, field, value)


async def paged_query(
    db: AsyncSession,
    stmt: Select,
    page: int = 1,
    page_size: int = 10,
) -> PageResult:
    """对 select 语句套分页，返回带 total_pages 的 PageResult。

    stmt 需自带 where / order_by；关系加载靠模型上的 selectin，无需在此 options。
    """
    offset = (page - 1) * page_size
    total_result = await db.execute(
        select(func.count()).select_from(stmt.order_by(None).subquery())
    )
    total = total_result.scalar_one()
    result = await db.execute(stmt.offset(offset).limit(page_size))
    return PageResult(
        items=list(result.scalars().unique().all()),
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )
