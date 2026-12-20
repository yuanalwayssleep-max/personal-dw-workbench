"""注册全部 ORM 表，供服务启动和初始化脚本共用。"""

from app.models import auth, code_repo, company, data_qa, environment, history, incident, knowledge, model_code_logic, project, requirement, scheduled_task, sql_asset, warehouse_model

__all__ = ["auth", "code_repo", "company", "data_qa", "environment", "history", "incident", "knowledge", "model_code_logic", "project", "requirement", "scheduled_task", "sql_asset", "warehouse_model"]
