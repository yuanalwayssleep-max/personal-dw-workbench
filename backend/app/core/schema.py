"""主业务 PostgreSQL 结构版本。仅部署命令执行升级，应用启动只读校验。"""
from datetime import datetime
from pathlib import Path

from sqlalchemy import DateTime, PrimaryKeyConstraint, String, Text, func, inspect, select
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, engine


class SchemaMigration(Base):
    __tablename__ = 't_sys_schema_migration'
    __table_args__ = (
        PrimaryKeyConstraint('version', name='pk_sys_schema_migration'),
        {'comment': '主业务库已完成的结构升级'},
    )

    version: Mapped[str] = mapped_column(String(64), comment='升级版本号')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment='升级时间')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment='修改时间')
    created_by: Mapped[str] = mapped_column(Text, server_default='system', comment='升级执行人')
    updated_by: Mapped[str] = mapped_column(Text, server_default='system', comment='最近修改人')


def _baseline(connection):
    scripts = Path(__file__).resolve().parents[3] / 'sql/postgresql'

    # 执行顺序包含 ORM 建表前后的兼容步骤，不能按文件名遍历。
    def execute_script(relative_path: str):
        connection.exec_driver_sql((scripts / relative_path).read_text(encoding='utf-8'))

    execute_script('migrations/rename_business_tables.sql')
    inspector = inspect(connection)
    if inspector.has_table("t_env_workspace"):
        columns = {c["name"] for c in inspector.get_columns("t_env_workspace")}
        if "company_id" not in columns:
            raise RuntimeError("旧版数据库请先执行 sql/postgresql/migrations/migrate_24_to_20.sql")
    execute_script('migrations/rename_prompt.sql')
    Base.metadata.create_all(bind=connection)
    execute_script('schema/create_server.sql')
    execute_script('migrations/add_code_repo_credentials.sql')
    execute_script('migrations/20261211_01_environment_credentials.sql')
    execute_script('migrations/add_requirement_list_management.sql')

    for filename in ('maintenance/business_metadata.sql', 'maintenance/table_standards.sql'):
        connection.exec_driver_sql((scripts / filename).read_text(encoding='utf-8'),
                                   execution_options={'no_parameters': True})


def _recovery_index(connection):
    """保留旧版本编号，新库不再创建独立需求事件表及索引。"""


def _retired_template_version(connection):
    """保留已部署版本的登记顺序，新库无需创建已下线的模版表。"""


def _retire_environment_management(connection):
    script = Path(__file__).resolve().parents[3] / 'sql/postgresql/migrations/20261222_02_retire_container_sandbox.sql'
    connection.exec_driver_sql(script.read_text(encoding='utf-8'))


def _compose_sandboxes(connection):
    scripts = Path(__file__).resolve().parents[3] / 'sql/postgresql'
    connection.exec_driver_sql((scripts / 'migrations/20261222_03_compose_sandbox.sql').read_text(encoding='utf-8'))
    connection.exec_driver_sql((scripts / 'maintenance/table_standards.sql').read_text(encoding='utf-8'),
                               execution_options={'no_parameters': True})


AGENT_USAGE_VERSION = '20261223_01'


def _agent_usage(connection):
    scripts = Path(__file__).resolve().parents[3] / 'sql/postgresql'
    connection.exec_driver_sql((scripts / 'migrations/20261223_01_agent_usage.sql').read_text(encoding='utf-8'))
    connection.exec_driver_sql((scripts / 'maintenance/table_standards.sql').read_text(encoding='utf-8'),
                               execution_options={'no_parameters': True})


def _single_qa(connection):
    script = Path(__file__).resolve().parents[3] / 'sql/postgresql/migrations/20261223_02_single_qa.sql'
    connection.exec_driver_sql(script.read_text(encoding='utf-8'))


def _qa_attachment(connection):
    scripts = Path(__file__).resolve().parents[3] / 'sql/postgresql'
    connection.exec_driver_sql((scripts / 'migrations/20261223_03_qa_attachment.sql').read_text(encoding='utf-8'))
    connection.exec_driver_sql((scripts / 'maintenance/table_standards.sql').read_text(encoding='utf-8'),
                               execution_options={'no_parameters': True})


def _rbac(connection):
    from app.modules.auth.models import Role, Permission, RolePermission, UserRole

    scripts = Path(__file__).resolve().parents[3] / 'sql/postgresql'
    for model in (Role, Permission, RolePermission, UserRole):
        model.__table__.create(connection, checkfirst=True)
    connection.exec_driver_sql((scripts / 'maintenance/table_standards.sql').read_text(encoding='utf-8'),
                               execution_options={'no_parameters': True})
    connection.exec_driver_sql((scripts / 'migrations/20261223_04_rbac.sql').read_text(encoding='utf-8'))


def _llm_model(connection):
    from app.modules.llm_model.models import ModelConfig

    scripts = Path(__file__).resolve().parents[3] / 'sql/postgresql'
    ModelConfig.__table__.create(connection, checkfirst=True)
    connection.exec_driver_sql((scripts / 'maintenance/table_standards.sql').read_text(encoding='utf-8'),
                               execution_options={'no_parameters': True})
    connection.exec_driver_sql((scripts / 'migrations/20261223_05_llm_model.sql').read_text(encoding='utf-8'))


def _model_log(connection):
    scripts = Path(__file__).resolve().parents[3] / 'sql/postgresql'
    connection.exec_driver_sql((scripts / 'migrations/20261223_06_agent_model_log.sql').read_text(encoding='utf-8'))
    connection.exec_driver_sql((scripts / 'maintenance/table_standards.sql').read_text(encoding='utf-8'),
                               execution_options={'no_parameters': True})


def _model_call_stage(connection):
    script = Path(__file__).resolve().parents[3] / 'sql/postgresql/migrations/20261223_07_model_call_stage.sql'
    connection.exec_driver_sql(script.read_text(encoding='utf-8'))


def _retire_requirement_page(connection):
    script = Path(__file__).resolve().parents[3] / 'sql/postgresql/migrations/20261223_08_retire_requirement_page.sql'
    connection.exec_driver_sql(script.read_text(encoding='utf-8'), execution_options={'no_parameters': True})


def _retire_dw(connection):
    script = Path(__file__).resolve().parents[3] / 'sql/postgresql/migrations/20261224_01_retire_dw.sql'
    connection.exec_driver_sql(script.read_text(encoding='utf-8'))


def _merge_workbench(connection):
    script = Path(__file__).resolve().parents[3] / 'sql/postgresql/migrations/20261224_02_merge_workbench.sql'
    connection.exec_driver_sql(script.read_text(encoding='utf-8'), execution_options={'no_parameters': True})


def _project_repo(connection):
    script = Path(__file__).resolve().parents[3] / 'sql/postgresql/migrations/20261224_03_project_repo.sql'
    connection.exec_driver_sql(script.read_text(encoding='utf-8'))


# 只按版本顺序追加。基线兼容未记录版本的现有库以及空库。
MIGRATIONS = (
    ('20261211_01', _baseline),
    ('20261211_02', _recovery_index),
    ('20261222_01', _retired_template_version),
    ('20261222_02', _retire_environment_management),
    ('20261222_03', _compose_sandboxes),
    (AGENT_USAGE_VERSION, _agent_usage),
    ('20261223_02', _single_qa),
    ('20261223_03', _qa_attachment),
    ('20261223_04', _rbac),
    ('20261223_05', _llm_model),
    ('20261223_06', _model_log),
    ('20261223_07', _model_call_stage),
    ('20261223_08', _retire_requirement_page),
    ('20261224_01', _retire_dw),
    ('20261224_02', _merge_workbench),
    ('20261224_03', _project_repo),
)


def _pending(connection):
    applied = []
    namespace = connection.scalar(select(func.current_schema()))
    if inspect(connection).has_table(SchemaMigration.__tablename__, schema=namespace):
        applied = list(connection.scalars(select(SchemaMigration.version).order_by(SchemaMigration.version)))
    versions = [version for version, _ in MIGRATIONS]
    if applied != versions[:len(applied)]:
        raise RuntimeError('业务库版本未知或升级记录不连续，请核对部署版本与数据库备份')
    return MIGRATIONS[len(applied):]


def _check_columns(connection):
    columns = set(connection.exec_driver_sql("""
        SELECT c.relname, a.attname FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
        WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind IN ('r', 'p')
          AND a.attnum > 0 AND NOT a.attisdropped
    """))
    missing = [f'{table.name}.{col.name}' for table in Base.metadata.tables.values()
               for col in table.columns if (table.name, col.name) not in columns]
    if missing:
        raise RuntimeError('业务库缺少必要字段，请核对升级记录和备份 ' + '、'.join(missing[:5]))


def check_schema(bind=engine):
    import app.models  # 注册全部业务表

    with bind.begin() as connection:
        connection.exec_driver_sql('SET TRANSACTION READ ONLY')
        if _pending(connection):
            raise RuntimeError('业务库尚未初始化或需要升级，请在 backend 目录执行 .venv/bin/python -m app.core.deployment')
        _check_columns(connection)


def initialize_schema(bind=engine):
    import app.models  # 在创建及核对结构前注册全部业务表

    with bind.begin() as connection:
        connection.exec_driver_sql("""
            SELECT pg_advisory_xact_lock(hashtextextended('business-schema:' || current_schema(), 0))
        """)
        pending = _pending(connection)
        for version, migrate in pending:
            migrate(connection)
            connection.execute(SchemaMigration.__table__.insert().values(version=version))
        _check_columns(connection)
        return [version for version, _ in pending]
