from typing import Optional

from sqlalchemy import Integer, String, Text
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base


class Article(Base):
    __tablename__ = 'article'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    # MySQL TEXT 上限 64KB（中文约两万字），改用 MEDIUMTEXT（16MB）；其他方言仍用 Text
    content: Mapped[Optional[str]] = mapped_column(
        Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=True
    )
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    
    # 关系加载统一约定：selectin 声明在模型上（见 AGENTS.md），读路径不再叠加 joinedload。
    user: Mapped[Optional["User"]] = relationship("User", foreign_keys="Article.user_id", primaryjoin="Article.user_id == User.id", backref="articles", lazy="selectin")
    
    @property
    def user_name(self) -> Optional[str]:
        return self.user.username if self.user else None

    def __repr__(self):
        return f"<Article(id={self.id}, title='{self.title}', user_id={self.user_id})>"
