from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from crud.helpers import apply_updates, paged_query
from models.article import Article
from schemas.article import ArticleCreate, ArticleUpdate


async def _get_with_user(db: AsyncSession, article_id: int) -> Article | None:
    """flush/refresh 后关系属性会过期，序列化访问 user 会触发隐式懒加载（MissingGreenlet）。

    写操作后用显式 selectinload 重查一次，拿到关系已加载的全新实例。
    """
    query = select(Article).options(selectinload(Article.user)).where(Article.id == article_id)
    result = await db.execute(query)
    return result.scalars().unique().one_or_none()


async def get_article_by_id(db: AsyncSession, article_id: int) -> Article | None:
    query = select(Article).where(
        Article.id == article_id, Article.is_deleted == False
    )
    result = await db.execute(query)
    return result.scalars().one_or_none()


async def get_articles(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 10
) -> tuple[list[Article], int]:
    stmt = select(Article).where(Article.is_deleted == False).order_by(Article.created_at.desc())
    return await paged_query(db, stmt, page, page_size)


async def create_article(db: AsyncSession, article_data: ArticleCreate, user_id: int) -> Article:
    article = Article(**article_data.model_dump(), user_id=user_id)
    db.add(article)
    await db.flush()
    return await _get_with_user(db, article.id)


async def update_article(
    db: AsyncSession,
    article: Article,
    article_data: ArticleUpdate
) -> Article:
    apply_updates(article, article_data)
    await db.flush()
    return await _get_with_user(db, article.id)


async def delete_article(db: AsyncSession, article: Article) -> Article:
    article.is_deleted = True
    await db.flush()
    return await _get_with_user(db, article.id)
