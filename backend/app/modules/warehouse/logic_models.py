"""从 SQL 文件导入的模型加工逻辑。"""

from sqlalchemy import BigInteger, Identity, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ModelCodeLogic(Base):
    __tablename__ = "t_dw_model_code_logic"
    __table_args__ = (
        UniqueConstraint("model_name", name="uk_model_code_logic_model_name"),
        {"comment": "模型SQL加工逻辑"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(), primary_key=True, comment="记录主键"
    )
    model_name: Mapped[str] = mapped_column(
        Text, nullable=False, comment="模型英文名，取SQL文件名去掉.sql后缀"
    )
    processing_logic: Mapped[str] = mapped_column(
        Text, nullable=False, comment="SQL文件完整加工逻辑，保留换行和注释"
    )
