"""任务与定时策略请求，保持需求文档中的驼峰接口字段。"""
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator, field_validator
from psycopg.conninfo import conninfo_to_dict
from app.services.task_cron import cron_trigger

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def validate_select(sql):
    sql = sql.strip()
    if sql.endswith(';'):
        sql = sql[:-1].rstrip()
    if not re.match(r'^select\b', sql, re.IGNORECASE) or ';' in sql:
        raise ValueError('仅支持单条 SELECT 语句')
    return sql


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True, hide_input_in_errors=True)


class TaskCreate(StrictRequest):
    task_name: NonBlank = Field(alias='taskName', max_length=64)
    task_type: Literal['SQL', 'FETCH'] = Field(alias='taskType')
    datasource_url: str | None = Field(default=None, alias='datasourceUrl', max_length=512, repr=False)
    sql_text: str | None = Field(default=None, alias='sqlText', repr=False)
    fetch_url: str | None = Field(default=None, alias='fetchUrl', max_length=512, repr=False)
    http_method: Literal['GET'] = Field(default='GET', alias='httpMethod')
    description: str | None = Field(default=None, max_length=512)

    @model_validator(mode='after')
    def validate_parameters(self):
        if self.task_type == 'SQL':
            if not self.datasource_url or not self.datasource_url.strip():
                raise ValueError('数据源连接串不能为空')
            self.datasource_url = self.datasource_url.strip()
            if not self.datasource_url.startswith(('postgresql://', 'postgres://')):
                raise ValueError('当前仅支持PostgreSQL连接串')
            try:
                conninfo_to_dict(self.datasource_url)
            except Exception:
                raise ValueError('数据源连接串格式不正确') from None
            if not self.sql_text or not self.sql_text.strip():
                raise ValueError('SQL 语句不能为空')
            self.sql_text = validate_select(self.sql_text)
            self.fetch_url = None
        else:
            self.fetch_url = (self.fetch_url or '').strip()
            try:
                parsed = urlsplit(self.fetch_url)
                _ = parsed.port
                valid = (parsed.scheme in ('http', 'https') and bool(parsed.hostname)
                    and parsed.username is None and parsed.password is None
                    and not re.search(r'[\s\x00-\x1f\x7f]', self.fetch_url))
            except ValueError:
                valid = False
            if not valid:
                raise ValueError('抓取地址格式不正确')
            self.datasource_url = self.sql_text = None
        return self


class TaskEdit(TaskCreate):
    id: int = Field(gt=0)


class StatusUpdate(StrictRequest):
    status: Literal[0, 1]


class CronCreate(StrictRequest):
    job_name: NonBlank = Field(alias='jobName', max_length=64)
    task_id: int = Field(alias='taskId', gt=0)
    cron_expr: NonBlank = Field(alias='cronExpr', max_length=64)

    @field_validator('cron_expr')
    @classmethod
    def validate_cron(cls, value):
        cron_trigger(value)
        return ' '.join(value.split())


class CronEdit(CronCreate):
    id: int = Field(gt=0)
