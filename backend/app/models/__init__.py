"""注册全部 ORM 表，供服务启动和初始化脚本共用。"""

from app.core.schema import SchemaMigration
from app.modules.auth import models as auth
from app.modules.code_repository import models as code_repo
from app.modules.company import models as company
from app.modules.dashboard import models as dashboard
from app.modules.data_qa import models as data_qa
from app.modules.image import models as docker_image
from app.modules.image import pull_models as docker_image_pull
from app.modules.environment import database_models as env_db_connection
from app.modules.environment import models as environment
from app.modules.history import models as history
from app.modules.knowledge import models as knowledge
from app.modules.llm_model import models as llm_model
from app.modules.warehouse import logic_models as model_code_logic
from app.modules.model_log import models as model_log
from app.modules.project import models as project
from app.modules.prompt import models as prompt
from app.modules.requirement import models as requirement
from app.modules.sandbox import models as sandbox
from app.modules.server import models as server
from app.modules.sql_workspace import asset_models as sql_asset
from app.modules.warehouse import models as warehouse_model

__all__ = ["SchemaMigration", "auth", "code_repo", "company", "dashboard", "data_qa", "docker_image", "docker_image_pull", "env_db_connection", "environment", "history", "knowledge", "llm_model", "model_log", "model_code_logic", "project", "prompt", "requirement", "sandbox", "server", "sql_asset", "warehouse_model"]
