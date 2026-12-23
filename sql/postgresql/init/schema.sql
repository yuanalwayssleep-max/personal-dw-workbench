-- 个人数仓工作台 PostgreSQL 空库表结构
-- 对应 backend/app/modules 当前业务表，要求 PostgreSQL 15 或更高版本。除显式声明的数据库默认值外，其余默认值由后端 ORM 填充。
-- 完整初始化请执行同目录的 init.sql。已有空库时可用库所有者直接执行本文件。
-- 全部建表操作在同一事务中执行。遇到同名表或其他错误时整批回滚。

BEGIN;
SET LOCAL search_path TO public;

-- 由 init_db.py 在全部升级成功后登记版本。
CREATE TABLE t_sys_schema_migration (
    version VARCHAR(64) CONSTRAINT pk_sys_schema_migration PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by TEXT NOT NULL DEFAULT 'system',
    updated_by TEXT NOT NULL DEFAULT 'system'
);
COMMENT ON TABLE t_sys_schema_migration IS '主业务库已完成的结构升级';
COMMENT ON COLUMN t_sys_schema_migration.version IS '升级版本号';
COMMENT ON COLUMN t_sys_schema_migration.created_at IS '升级时间';
COMMENT ON COLUMN t_sys_schema_migration.updated_at IS '修改时间';
COMMENT ON COLUMN t_sys_schema_migration.created_by IS '升级执行人';
COMMENT ON COLUMN t_sys_schema_migration.updated_by IS '最近修改人';

-- 公司
CREATE TABLE t_org_company (
    id SERIAL NOT NULL,
    company_name VARCHAR(128) NOT NULL,
    network_mode VARCHAR(32) NOT NULL,
    note TEXT,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (company_name)
);

-- 工作项目
CREATE TABLE t_project_workspace (
    id VARCHAR(64) NOT NULL,
    project_name VARCHAR(128) NOT NULL,
    company_id INTEGER NOT NULL,
    description TEXT,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_project_company_name UNIQUE (company_id, project_name),
    FOREIGN KEY(company_id) REFERENCES t_org_company (id)
);

-- 工作环境
CREATE TABLE t_env_workspace (
    id SERIAL NOT NULL,
    environment_code VARCHAR(64) NOT NULL,
    company_id INTEGER NOT NULL,
    environment_name VARCHAR(128) NOT NULL,
    environment_type VARCHAR(32) NOT NULL,
    query_portal_url TEXT,
    account_name VARCHAR(128),
    account_password VARCHAR(256),
    account_password_ciphertext TEXT,
    network_mode VARCHAR(32) NOT NULL,
    dialect VARCHAR(32) NOT NULL,
    timezone VARCHAR(64) NOT NULL,
    description TEXT,
    is_active BOOLEAN NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_environment_company_name UNIQUE (company_id, environment_name),
    UNIQUE (environment_code),
    FOREIGN KEY(company_id) REFERENCES t_org_company (id)
);

-- 项目与环境关联
CREATE TABLE t_project_environment_rel (
    project_id VARCHAR(64) NOT NULL,
    environment_id INTEGER NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (project_id, environment_id),
    FOREIGN KEY(project_id) REFERENCES t_project_workspace (id),
    FOREIGN KEY(environment_id) REFERENCES t_env_workspace (id)
);

CREATE INDEX ix_project_environment_link_environment_id ON t_project_environment_rel (environment_id);

-- SQL 资产
CREATE TABLE t_sql_asset (
    id SERIAL NOT NULL,
    environment_id INTEGER NOT NULL,
    title VARCHAR(256) NOT NULL,
    sql_type VARCHAR(32) NOT NULL,
    content TEXT NOT NULL,
    dialect VARCHAR(32) NOT NULL,
    summary TEXT,
    tags JSON,
    is_favorite BOOLEAN NOT NULL,
    status VARCHAR(32) NOT NULL,
    source_type VARCHAR(32) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(environment_id) REFERENCES t_env_workspace (id)
);

CREATE INDEX ix_sql_asset_environment_updated ON t_sql_asset (environment_id, updated_at);

-- SQL 快照
CREATE TABLE t_sql_asset_snapshot (
    id SERIAL NOT NULL,
    sql_asset_id INTEGER NOT NULL,
    version_no INTEGER NOT NULL,
    content TEXT NOT NULL,
    change_note VARCHAR(512),
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_sql_snapshot_version UNIQUE (sql_asset_id, version_no),
    FOREIGN KEY(sql_asset_id) REFERENCES t_sql_asset (id)
);

-- 查询运行记录
CREATE TABLE t_sql_query_run (
    id SERIAL NOT NULL,
    environment_id INTEGER NOT NULL,
    sql_asset_id INTEGER,
    run_mode VARCHAR(32) NOT NULL,
    run_status VARCHAR(32) NOT NULL,
    result_type VARCHAR(32),
    result_ref TEXT,
    result_summary TEXT,
    row_count INTEGER,
    error_message TEXT,
    executed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(environment_id) REFERENCES t_env_workspace (id),
    FOREIGN KEY(sql_asset_id) REFERENCES t_sql_asset (id)
);

CREATE INDEX ix_run_asset_executed ON t_sql_query_run (sql_asset_id, executed_at);

CREATE INDEX ix_run_environment_executed ON t_sql_query_run (environment_id, executed_at);

-- 数仓模型
CREATE TABLE t_dw_model (
    id BIGSERIAL NOT NULL,
    company_id INTEGER NOT NULL,
    model_code VARCHAR(128) NOT NULL,
    model_name VARCHAR(128) NOT NULL,
    model_database_name VARCHAR(128) NOT NULL,
    model_table_name VARCHAR(128) NOT NULL,
    model_business_domain VARCHAR(64),
    model_data_domain VARCHAR(64),
    layer VARCHAR(32) NOT NULL,
    subject_domain VARCHAR(64) NOT NULL,
    model_type VARCHAR(64) NOT NULL,
    storage_type VARCHAR(32) NOT NULL,
    table_description TEXT NOT NULL,
    partition_field VARCHAR(64),
    owner VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,
    tags_text TEXT,
    schedule_cycle VARCHAR(32) NOT NULL,
    refresh_mode VARCHAR(32) NOT NULL,
    core_metric TEXT,
    remark TEXT,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(company_id) REFERENCES t_org_company (id),
    UNIQUE (model_code)
);

CREATE INDEX ix_warehouse_model_company ON t_dw_model (company_id);

-- 数仓模型与项目关联
CREATE TABLE t_dw_model_project_rel (
    model_id BIGINT NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (model_id, project_id),
    FOREIGN KEY(model_id) REFERENCES t_dw_model (id),
    FOREIGN KEY(project_id) REFERENCES t_project_workspace (id)
);

CREATE INDEX ix_warehouse_model_project_link_project_id ON t_dw_model_project_rel (project_id);

-- 知识笔记
CREATE TABLE t_kb_note (
    id SERIAL NOT NULL,
    environment_id INTEGER,
    title VARCHAR(256) NOT NULL,
    note_type VARCHAR(32) NOT NULL,
    content TEXT NOT NULL,
    summary TEXT,
    source_type VARCHAR(32) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(environment_id) REFERENCES t_env_workspace (id)
);

CREATE INDEX ix_knowledge_note_environment ON t_kb_note (environment_id);

-- 知识规范
CREATE TABLE t_kb_standard (
    id SERIAL NOT NULL,
    standard_name VARCHAR(128) NOT NULL,
    standard_type VARCHAR(64) NOT NULL,
    company_id INTEGER,
    status VARCHAR(32) NOT NULL,
    rule_content TEXT NOT NULL,
    positive_example TEXT,
    negative_example TEXT,
    note TEXT,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_company_standard_type_name UNIQUE NULLS NOT DISTINCT (company_id, standard_type, standard_name),
    FOREIGN KEY(company_id) REFERENCES t_org_company (id)
);

-- 规范与项目关联
CREATE TABLE t_kb_standard_project_rel (
    standard_id INTEGER NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (standard_id, project_id),
    FOREIGN KEY(standard_id) REFERENCES t_kb_standard (id),
    FOREIGN KEY(project_id) REFERENCES t_project_workspace (id)
);

CREATE INDEX ix_standard_project_link_project_id ON t_kb_standard_project_rel (project_id);

-- 业务口径
CREATE TABLE t_kb_business_glossary (
    id SERIAL NOT NULL,
    glossary_name VARCHAR(128) NOT NULL,
    business_domain VARCHAR(64) NOT NULL,
    company_id INTEGER,
    definition TEXT NOT NULL,
    statistical_scope TEXT,
    data_source TEXT,
    note TEXT,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_company_glossary_name UNIQUE NULLS NOT DISTINCT (company_id, glossary_name),
    FOREIGN KEY(company_id) REFERENCES t_org_company (id)
);

-- 业务口径与项目关联
CREATE TABLE t_kb_glossary_project_rel (
    glossary_id INTEGER NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (glossary_id, project_id),
    FOREIGN KEY(glossary_id) REFERENCES t_kb_business_glossary (id),
    FOREIGN KEY(project_id) REFERENCES t_project_workspace (id)
);

CREATE INDEX ix_glossary_project_link_project_id ON t_kb_glossary_project_rel (project_id);

-- 指标定义
CREATE TABLE t_dw_metric (
    id SERIAL NOT NULL,
    metric_name VARCHAR(128) NOT NULL,
    metric_code VARCHAR(64) NOT NULL,
    field_type VARCHAR(32) NOT NULL,
    business_domain VARCHAR(64) NOT NULL,
    metric_category VARCHAR(64) NOT NULL,
    company_id INTEGER,
    definition TEXT NOT NULL,
    calculation_rule TEXT NOT NULL,
    time_granularity VARCHAR(32) NOT NULL,
    unit VARCHAR(32),
    note TEXT,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_company_metric_code UNIQUE NULLS NOT DISTINCT (company_id, metric_code),
    CONSTRAINT uq_company_metric_name UNIQUE NULLS NOT DISTINCT (company_id, metric_name),
    FOREIGN KEY(company_id) REFERENCES t_org_company (id)
);

-- 指标与项目关联
CREATE TABLE t_dw_metric_project_rel (
    metric_id INTEGER NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (metric_id, project_id),
    FOREIGN KEY(metric_id) REFERENCES t_dw_metric (id),
    FOREIGN KEY(project_id) REFERENCES t_project_workspace (id)
);

CREATE INDEX ix_metric_project_link_project_id ON t_dw_metric_project_rel (project_id);

-- 实体变更历史
CREATE TABLE t_audit_entity_change_log (
    id SERIAL NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_key VARCHAR(128) NOT NULL,
    action VARCHAR(32) NOT NULL,
    title VARCHAR(256) NOT NULL,
    description TEXT NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id)
);

CREATE INDEX ix_history_entity_time ON t_audit_entity_change_log (entity_type, entity_key, created_at, id);

-- 模型代码逻辑：文件名对应模型英文名，SQL 作为文本存储。
CREATE TABLE t_dw_model_code_logic (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    model_name TEXT NOT NULL,
    processing_logic TEXT NOT NULL,
    CONSTRAINT uk_model_code_logic_model_name UNIQUE (model_name)
);

-- 三阶段需求文档流程
CREATE TABLE t_req_requirement (
	id BIGSERIAL NOT NULL,
	company_id INTEGER NOT NULL,
	project_id VARCHAR(64) NOT NULL,
	title VARCHAR(200) NOT NULL,
	category VARCHAR(16) NOT NULL DEFAULT 'business',
	deleted_at TIMESTAMP WITHOUT TIME ZONE,
	owner VARCHAR(100) NOT NULL,
	background TEXT NOT NULL,
	idea TEXT NOT NULL,
	due_date VARCHAR(10),
	status VARCHAR(24) NOT NULL,
	current_node VARCHAR(32) NOT NULL,
	revision INTEGER NOT NULL,
	create_key VARCHAR(100) NOT NULL,
	create_payload JSON NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_requirement_status CHECK (status IN ('idle','running','completed','failed','archived')),
	CONSTRAINT ck_requirement_category CHECK (category IN ('business','data','technical')),
	FOREIGN KEY(company_id) REFERENCES t_org_company (id),
	FOREIGN KEY(project_id) REFERENCES t_project_workspace (id),
	UNIQUE (create_key)
);

CREATE INDEX ix_requirement_scope_updated ON t_req_requirement (company_id, project_id, updated_at);

-- 表与字段中文注释
COMMENT ON TABLE public.t_dw_model_code_logic IS '模型SQL加工逻辑';
COMMENT ON COLUMN public.t_dw_model_code_logic.id IS '记录主键';
COMMENT ON COLUMN public.t_dw_model_code_logic.model_name IS '模型英文名，取SQL文件名去掉.sql后缀';
COMMENT ON COLUMN public.t_dw_model_code_logic.processing_logic IS 'SQL文件完整加工逻辑，保留换行和注释';
COMMENT ON TABLE public.t_dw_model IS '数仓模型元数据';
COMMENT ON COLUMN public.t_dw_model.id IS '记录主键';
COMMENT ON COLUMN public.t_dw_model.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.t_dw_model.model_code IS '模型英文编码，全局唯一';
COMMENT ON COLUMN public.t_dw_model.model_name IS '模型中文展示名称';
COMMENT ON COLUMN public.t_dw_model.model_database_name IS '模型所属数据库名称';
COMMENT ON COLUMN public.t_dw_model.model_table_name IS '模型表英文名称';
COMMENT ON COLUMN public.t_dw_model.model_business_domain IS '模型所属业务域';
COMMENT ON COLUMN public.t_dw_model.model_data_domain IS '模型所属数据域';
COMMENT ON COLUMN public.t_dw_model.layer IS '数仓分层';
COMMENT ON COLUMN public.t_dw_model.subject_domain IS '主题域';
COMMENT ON COLUMN public.t_dw_model.model_type IS '模型类型';
COMMENT ON COLUMN public.t_dw_model.storage_type IS '存储类型';
COMMENT ON COLUMN public.t_dw_model.table_description IS '模型表业务描述';
COMMENT ON COLUMN public.t_dw_model.partition_field IS '分区字段';
COMMENT ON COLUMN public.t_dw_model.owner IS '负责人';
COMMENT ON COLUMN public.t_dw_model.status IS '业务状态';
COMMENT ON COLUMN public.t_dw_model.tags_text IS '模型标签序列化文本';
COMMENT ON COLUMN public.t_dw_model.schedule_cycle IS '调度周期';
COMMENT ON COLUMN public.t_dw_model.refresh_mode IS '数据刷新方式';
COMMENT ON COLUMN public.t_dw_model.core_metric IS '核心指标说明';
COMMENT ON COLUMN public.t_dw_model.remark IS '备注';
COMMENT ON COLUMN public.t_dw_model.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_dw_model.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_dw_model_project_rel IS '数仓模型与项目关联';
COMMENT ON COLUMN public.t_dw_model_project_rel.model_id IS '数仓模型主键，关联warehouse_model.id';
COMMENT ON COLUMN public.t_dw_model_project_rel.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.t_dw_model_project_rel.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_req_requirement IS '需求分析主信息';
COMMENT ON COLUMN public.t_req_requirement.id IS '记录主键';
COMMENT ON COLUMN public.t_req_requirement.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.t_req_requirement.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.t_req_requirement.title IS '标题';
COMMENT ON COLUMN public.t_req_requirement.category IS '需求分类：business业务需求、data数据需求、technical技术需求';
COMMENT ON COLUMN public.t_req_requirement.deleted_at IS '软删除时间，非空表示已从需求列表移除';
COMMENT ON COLUMN public.t_req_requirement.owner IS '负责人';
COMMENT ON COLUMN public.t_req_requirement.background IS '需求业务背景';
COMMENT ON COLUMN public.t_req_requirement.idea IS '原始需求想法';
COMMENT ON COLUMN public.t_req_requirement.due_date IS '期望文档完成日期，格式YYYY-MM-DD';
COMMENT ON COLUMN public.t_req_requirement.status IS '需求状态：idle未执行、running执行中、completed已完成、failed执行失败、archived已归档';
COMMENT ON COLUMN public.t_req_requirement.current_node IS '当前节点编码：product_design、technical_solution、acceptance_criteria';
COMMENT ON COLUMN public.t_req_requirement.revision IS '需求修订号，用于写操作乐观并发校验';
COMMENT ON COLUMN public.t_req_requirement.create_key IS '创建需求的全局唯一幂等键';
COMMENT ON COLUMN public.t_req_requirement.create_payload IS '首次创建请求快照，用于核对幂等请求内容';
COMMENT ON COLUMN public.t_req_requirement.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_req_requirement.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_org_company IS '公司基础信息';
COMMENT ON COLUMN public.t_org_company.id IS '记录主键';
COMMENT ON COLUMN public.t_org_company.company_name IS '公司名称，全局唯一';
COMMENT ON COLUMN public.t_org_company.network_mode IS '公司支持的网络模式，存储为单值文本，由服务层转换接口数组';
COMMENT ON COLUMN public.t_org_company.note IS '补充说明';
COMMENT ON COLUMN public.t_org_company.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_org_company.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_sql_asset IS 'SQL资产';
COMMENT ON COLUMN public.t_sql_asset.id IS '记录主键';
COMMENT ON COLUMN public.t_sql_asset.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.t_sql_asset.title IS '标题';
COMMENT ON COLUMN public.t_sql_asset.sql_type IS 'SQL资产分类';
COMMENT ON COLUMN public.t_sql_asset.content IS '保存的SQL完整正文，仅存储文本，不执行SQL';
COMMENT ON COLUMN public.t_sql_asset.dialect IS 'SQL方言';
COMMENT ON COLUMN public.t_sql_asset.summary IS '内容摘要';
COMMENT ON COLUMN public.t_sql_asset.tags IS 'SQL标签JSON对象';
COMMENT ON COLUMN public.t_sql_asset.is_favorite IS '是否收藏';
COMMENT ON COLUMN public.t_sql_asset.status IS '业务状态';
COMMENT ON COLUMN public.t_sql_asset.source_type IS '来源类型';
COMMENT ON COLUMN public.t_sql_asset.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_sql_asset.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_sql_asset_snapshot IS 'SQL资产版本快照';
COMMENT ON COLUMN public.t_sql_asset_snapshot.id IS '记录主键';
COMMENT ON COLUMN public.t_sql_asset_snapshot.sql_asset_id IS '关联SQL资产主键，关联sql_asset.id';
COMMENT ON COLUMN public.t_sql_asset_snapshot.version_no IS '所属对象内递增的版本号';
COMMENT ON COLUMN public.t_sql_asset_snapshot.content IS '创建快照时冻结的SQL正文';
COMMENT ON COLUMN public.t_sql_asset_snapshot.change_note IS '版本变更说明';
COMMENT ON COLUMN public.t_sql_asset_snapshot.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_sql_query_run IS '查询运行结果记录';
COMMENT ON COLUMN public.t_sql_query_run.id IS '记录主键';
COMMENT ON COLUMN public.t_sql_query_run.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.t_sql_query_run.sql_asset_id IS '关联SQL资产主键，关联sql_asset.id';
COMMENT ON COLUMN public.t_sql_query_run.run_mode IS '查询执行方式，由调用方记录';
COMMENT ON COLUMN public.t_sql_query_run.run_status IS '执行结果状态，由调用方提供';
COMMENT ON COLUMN public.t_sql_query_run.result_type IS '结果类型';
COMMENT ON COLUMN public.t_sql_query_run.result_ref IS '结果引用地址';
COMMENT ON COLUMN public.t_sql_query_run.result_summary IS '执行结果摘要';
COMMENT ON COLUMN public.t_sql_query_run.row_count IS '结果行数';
COMMENT ON COLUMN public.t_sql_query_run.error_message IS '执行错误信息';
COMMENT ON COLUMN public.t_sql_query_run.executed_at IS '执行记录时间，应用按UTC写入';
COMMENT ON TABLE public.t_env_workspace IS '工作环境与访问配置';
COMMENT ON COLUMN public.t_env_workspace.id IS '记录主键';
COMMENT ON COLUMN public.t_env_workspace.environment_code IS '环境唯一编码';
COMMENT ON COLUMN public.t_env_workspace.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.t_env_workspace.environment_name IS '环境名称，同一公司内唯一';
COMMENT ON COLUMN public.t_env_workspace.environment_type IS '环境类型，例如系统、数据库连接';
COMMENT ON COLUMN public.t_env_workspace.query_portal_url IS '查询平台入口地址';
COMMENT ON COLUMN public.t_env_workspace.account_name IS '环境访问账户名';
COMMENT ON COLUMN public.t_env_workspace.account_password IS '历史环境密码，迁移后置空';
COMMENT ON COLUMN public.t_env_workspace.account_password_ciphertext IS '环境账户密码密文，含版本，禁止回显';
COMMENT ON COLUMN public.t_env_workspace.network_mode IS '网络访问模式';
COMMENT ON COLUMN public.t_env_workspace.dialect IS 'SQL方言';
COMMENT ON COLUMN public.t_env_workspace.timezone IS '业务时区，例如Asia/Shanghai';
COMMENT ON COLUMN public.t_env_workspace.description IS '描述信息';
COMMENT ON COLUMN public.t_env_workspace.is_active IS '是否启用';
COMMENT ON COLUMN public.t_env_workspace.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_env_workspace.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_kb_note IS '知识笔记';
COMMENT ON COLUMN public.t_kb_note.id IS '记录主键';
COMMENT ON COLUMN public.t_kb_note.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.t_kb_note.title IS '标题';
COMMENT ON COLUMN public.t_kb_note.note_type IS '知识笔记分类';
COMMENT ON COLUMN public.t_kb_note.content IS '知识笔记正文';
COMMENT ON COLUMN public.t_kb_note.summary IS '内容摘要';
COMMENT ON COLUMN public.t_kb_note.source_type IS '来源类型';
COMMENT ON COLUMN public.t_kb_note.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_kb_note.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_kb_standard IS '规范标准';
COMMENT ON COLUMN public.t_kb_standard.id IS '记录主键';
COMMENT ON COLUMN public.t_kb_standard.standard_name IS '规范名称';
COMMENT ON COLUMN public.t_kb_standard.standard_type IS '规范分类';
COMMENT ON COLUMN public.t_kb_standard.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.t_kb_standard.status IS '业务状态';
COMMENT ON COLUMN public.t_kb_standard.rule_content IS '规范规则正文';
COMMENT ON COLUMN public.t_kb_standard.positive_example IS '符合规范的正向示例';
COMMENT ON COLUMN public.t_kb_standard.negative_example IS '不符合规范的反向示例';
COMMENT ON COLUMN public.t_kb_standard.note IS '补充说明';
COMMENT ON COLUMN public.t_kb_standard.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_kb_standard.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_kb_standard_project_rel IS '规范与项目关联';
COMMENT ON COLUMN public.t_kb_standard_project_rel.standard_id IS '规范主键，关联knowledge_standard.id';
COMMENT ON COLUMN public.t_kb_standard_project_rel.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.t_kb_standard_project_rel.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_kb_business_glossary IS '业务口径';
COMMENT ON COLUMN public.t_kb_business_glossary.id IS '记录主键';
COMMENT ON COLUMN public.t_kb_business_glossary.glossary_name IS '业务口径名称';
COMMENT ON COLUMN public.t_kb_business_glossary.business_domain IS '业务域';
COMMENT ON COLUMN public.t_kb_business_glossary.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.t_kb_business_glossary.definition IS '业务定义';
COMMENT ON COLUMN public.t_kb_business_glossary.statistical_scope IS '统计范围与口径';
COMMENT ON COLUMN public.t_kb_business_glossary.data_source IS '数据来源';
COMMENT ON COLUMN public.t_kb_business_glossary.note IS '补充说明';
COMMENT ON COLUMN public.t_kb_business_glossary.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_kb_business_glossary.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_kb_glossary_project_rel IS '业务口径与项目关联';
COMMENT ON COLUMN public.t_kb_glossary_project_rel.glossary_id IS '业务口径主键，关联business_glossary.id';
COMMENT ON COLUMN public.t_kb_glossary_project_rel.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.t_kb_glossary_project_rel.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_dw_metric IS '指标定义';
COMMENT ON COLUMN public.t_dw_metric.id IS '记录主键';
COMMENT ON COLUMN public.t_dw_metric.metric_name IS '指标名称';
COMMENT ON COLUMN public.t_dw_metric.metric_code IS '指标编码';
COMMENT ON COLUMN public.t_dw_metric.field_type IS '指标字段数据类型';
COMMENT ON COLUMN public.t_dw_metric.business_domain IS '业务域';
COMMENT ON COLUMN public.t_dw_metric.metric_category IS '指标分类';
COMMENT ON COLUMN public.t_dw_metric.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.t_dw_metric.definition IS '业务定义';
COMMENT ON COLUMN public.t_dw_metric.calculation_rule IS '指标计算规则';
COMMENT ON COLUMN public.t_dw_metric.time_granularity IS '统计时间粒度';
COMMENT ON COLUMN public.t_dw_metric.unit IS '计量单位';
COMMENT ON COLUMN public.t_dw_metric.note IS '补充说明';
COMMENT ON COLUMN public.t_dw_metric.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_dw_metric.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_dw_metric_project_rel IS '指标与项目关联';
COMMENT ON COLUMN public.t_dw_metric_project_rel.metric_id IS '指标主键，关联metric_definition.id';
COMMENT ON COLUMN public.t_dw_metric_project_rel.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.t_dw_metric_project_rel.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_project_workspace IS '工作项目';
COMMENT ON COLUMN public.t_project_workspace.id IS '记录主键';
COMMENT ON COLUMN public.t_project_workspace.project_name IS '项目名称，同一公司内唯一';
COMMENT ON COLUMN public.t_project_workspace.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.t_project_workspace.description IS '描述信息';
COMMENT ON COLUMN public.t_project_workspace.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.t_project_workspace.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_project_environment_rel IS '项目与环境关联';
COMMENT ON COLUMN public.t_project_environment_rel.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.t_project_environment_rel.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.t_project_environment_rel.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.t_audit_entity_change_log IS '业务实体变更历史';
COMMENT ON COLUMN public.t_audit_entity_change_log.id IS '记录主键';
COMMENT ON COLUMN public.t_audit_entity_change_log.entity_type IS '发生变更的业务实体类型';
COMMENT ON COLUMN public.t_audit_entity_change_log.entity_key IS '业务实体标识，名称或主键的字符串形式';
COMMENT ON COLUMN public.t_audit_entity_change_log.action IS '变更动作，例如创建、更新、删除';
COMMENT ON COLUMN public.t_audit_entity_change_log.title IS '标题';
COMMENT ON COLUMN public.t_audit_entity_change_log.description IS '本次变更的详细说明';
COMMENT ON COLUMN public.t_audit_entity_change_log.created_at IS '创建时间，应用按UTC写入无时区时间戳';

-- 智能问数
CREATE TABLE t_qa_conversation (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(128) NOT NULL,
    title VARCHAR(50) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_qa_conversation_user UNIQUE (user_id),
    CONSTRAINT ck_qa_owner_title CHECK (btrim(user_id) <> '' AND btrim(title) <> '')
);
CREATE INDEX ix_qa_recent ON t_qa_conversation (user_id, updated_at DESC, id DESC);

CREATE TABLE t_qa_message (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES t_qa_conversation(id) ON DELETE CASCADE,
    role VARCHAR(16) NOT NULL,
    status VARCHAR(16) NOT NULL,
    content TEXT,
    reply_to_id INTEGER,
    agent_name VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_qa_message_scope UNIQUE (conversation_id, id),
    CONSTRAINT fk_qa_question FOREIGN KEY (conversation_id, reply_to_id)
        REFERENCES t_qa_message(conversation_id, id) ON DELETE CASCADE,
    CONSTRAINT uq_qa_reply UNIQUE (reply_to_id),
    CONSTRAINT ck_qa_role CHECK (
        (role = 'user' AND status = 'completed' AND reply_to_id IS NULL AND agent_name IS NULL AND char_length(content) <= 1000)
        OR (role = 'assistant' AND reply_to_id IS NOT NULL AND reply_to_id < id)
    ),
    CONSTRAINT ck_qa_content CHECK (
        (status = 'completed' AND content IS NOT NULL AND btrim(content) <> '')
        OR (status IN ('pending', 'failed') AND content IS NULL AND agent_name IS NULL)
    )
);
CREATE INDEX ix_qa_history ON t_qa_message (conversation_id, created_at, id);
CREATE UNIQUE INDEX uq_qa_pending ON t_qa_message (conversation_id) WHERE status = 'pending';

COMMENT ON TABLE t_qa_conversation IS '智能问数会话';
COMMENT ON COLUMN t_qa_conversation.id IS '会话主键';
COMMENT ON COLUMN t_qa_conversation.user_id IS '登录中间件验证的用户标识';
COMMENT ON COLUMN t_qa_conversation.title IS '首问自动命名或用户修改的会话名称';
COMMENT ON COLUMN t_qa_conversation.created_at IS '首问创建时间';
COMMENT ON COLUMN t_qa_conversation.updated_at IS '会话最近变动时间';
COMMENT ON TABLE t_qa_message IS '智能问数消息，每次问答两行，重试更新原回复';
COMMENT ON COLUMN t_qa_message.id IS '消息主键';
COMMENT ON COLUMN t_qa_message.conversation_id IS '所属会话，删除会话级联删除所有消息';
COMMENT ON COLUMN t_qa_message.role IS 'user 提问，assistant 回复';
COMMENT ON COLUMN t_qa_message.status IS 'pending 生成中，completed 已完成，failed 可重试';
COMMENT ON COLUMN t_qa_message.content IS '纯文本正文，生成中或失败时为空';
COMMENT ON COLUMN t_qa_message.reply_to_id IS '回复所对应的同会话问题 ID';
COMMENT ON COLUMN t_qa_message.agent_name IS '生成回复的 LangGraph 节点名称';
COMMENT ON COLUMN t_qa_message.created_at IS '插入时间，重试不变';
COMMENT ON COLUMN t_qa_message.updated_at IS '最近状态变化时间，区分同一回复的不同尝试';

-- 代码仓库与知识笔记来源映射。依赖已有 t_kb_note 表，可重复执行。
CREATE TABLE IF NOT EXISTS t_git_repo (
    id BIGSERIAL PRIMARY KEY,
    repo_url VARCHAR(512) NOT NULL,
    project_desc VARCHAR(1024) NOT NULL,
    default_branch VARCHAR(128) NOT NULL DEFAULT 'main',
    sync_status VARCHAR(16) NOT NULL DEFAULT 'WAITING',
    fail_reason VARCHAR(512),
    last_sync_time TIMESTAMP WITHOUT TIME ZONE,
    created_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uq_code_repo_url UNIQUE (repo_url),
    CONSTRAINT ck_code_repo_sync_status CHECK (sync_status IN ('WAITING','SYNCING','SUCCESS','FAILED'))
);
ALTER TABLE t_project_workspace ADD COLUMN IF NOT EXISTS repo_id BIGINT
    CONSTRAINT fk_project_workspace_repo REFERENCES t_git_repo(id) ON DELETE SET NULL;
COMMENT ON COLUMN t_project_workspace.repo_id IS '项目代码仓库，关联 t_git_repo.id，空值表示未绑定';
CREATE INDEX IF NOT EXISTS ix_project_workspace_repo_id ON t_project_workspace(repo_id);

CREATE TABLE IF NOT EXISTS t_git_repo_note_rel (
    note_id INTEGER PRIMARY KEY REFERENCES t_kb_note(id) ON DELETE CASCADE,
    repo_id BIGINT NOT NULL REFERENCES t_git_repo(id) ON DELETE CASCADE,
    file_path VARCHAR(2048) NOT NULL,
    CONSTRAINT uq_code_repo_note_path UNIQUE(repo_id, file_path)
);
CREATE INDEX IF NOT EXISTS ix_code_repo_note_repo ON t_git_repo_note_rel(repo_id);
COMMENT ON TABLE t_git_repo IS '代码仓库知识库登记信息';
COMMENT ON COLUMN t_git_repo.id IS '仓库主键';
COMMENT ON COLUMN t_git_repo.repo_url IS '规范化的HTTP或HTTPS仓库地址，全局唯一';
COMMENT ON COLUMN t_git_repo.project_desc IS '项目描述';
COMMENT ON COLUMN t_git_repo.default_branch IS '同步分支，默认main';
COMMENT ON COLUMN t_git_repo.sync_status IS '同步状态：WAITING待同步、SYNCING同步中、SUCCESS成功、FAILED失败';
COMMENT ON COLUMN t_git_repo.fail_reason IS '失败原因，不保存仓库凭据或原始命令输出';
COMMENT ON COLUMN t_git_repo.last_sync_time IS '最近同步成功时间，UTC';
COMMENT ON COLUMN t_git_repo.created_time IS '登记时间，UTC';
COMMENT ON COLUMN t_git_repo.updated_time IS '最近修改时间，UTC';
COMMENT ON TABLE t_git_repo_note_rel IS '仓库与知识笔记来源映射，用于重同步替换及删除清理';
COMMENT ON COLUMN t_git_repo_note_rel.note_id IS '知识笔记主键';
COMMENT ON COLUMN t_git_repo_note_rel.repo_id IS '来源仓库主键';
COMMENT ON COLUMN t_git_repo_note_rel.file_path IS '源码相对路径，空串表示仓库元数据条目';

-- 账号、代码开发和执行服务器增量模块（与应用初始化保持一致）

-- 来源：create_auth.sql
-- REQ-000007: 增量建表；可重复执行，不修改业务表。


CREATE TABLE IF NOT EXISTS t_sys_user (
	id SERIAL NOT NULL,
	username VARCHAR(20) NOT NULL,
	password_hash VARCHAR(256) NOT NULL,
	role VARCHAR(16) NOT NULL,
	status VARCHAR(16) NOT NULL,
	failed_attempts INTEGER NOT NULL,
	locked_until TIMESTAMP WITHOUT TIME ZONE,
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_auth_role CHECK (role IN ('admin','user')),
	CONSTRAINT ck_auth_status CHECK (status IN ('pending','active','disabled')),
	CONSTRAINT ck_auth_failed_attempts CHECK (failed_attempts >= 0),
	UNIQUE (username)
)

;


CREATE TABLE IF NOT EXISTS t_sys_user_session (
	token_hash VARCHAR(64) NOT NULL,
	user_id INTEGER NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (token_hash),
	FOREIGN KEY(user_id) REFERENCES t_sys_user (id) ON DELETE CASCADE
)

;

CREATE INDEX IF NOT EXISTS ix_auth_session_expires_at ON t_sys_user_session (expires_at);

CREATE INDEX IF NOT EXISTS ix_auth_session_user_id ON t_sys_user_session (user_id);

-- 来源：add_code_repo_credentials.sql
-- 仓库级凭据加密存储；旧记录保持空值，可重复执行。
ALTER TABLE t_git_repo ADD COLUMN IF NOT EXISTS access_token TEXT;
COMMENT ON COLUMN t_git_repo.access_token IS '仓库GitHub访问凭据的Fernet密文，不通过接口回显';

-- 来源：create_server.sql
-- REQ-000014 增量建表；保留旧 t_env_workspace 及历史项目，不自动回填。

CREATE TABLE IF NOT EXISTS t_env_server (
	id BIGSERIAL NOT NULL,
	name VARCHAR(64) NOT NULL,
	host VARCHAR(128) NOT NULL,
	port INTEGER DEFAULT '22' NOT NULL,
	account VARCHAR(64),
	credential TEXT,
	status SMALLINT DEFAULT '1' NOT NULL,
	remark VARCHAR(255),
	created_by BIGINT,
	updated_by BIGINT,
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL,
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uk_sandbox_server_name UNIQUE (name),
	CONSTRAINT ck_sandbox_server_status CHECK (status IN (0,1)),
	CONSTRAINT ck_sandbox_server_port CHECK (port BETWEEN 1 AND 65535)
);

ALTER TABLE t_env_server ADD COLUMN IF NOT EXISTS cloud_provider VARCHAR(32)
    CONSTRAINT ck_sandbox_server_cloud_provider CHECK (cloud_provider IN ('腾讯云', '阿里云'));

COMMENT ON TABLE t_env_server IS '执行服务器配置';

COMMENT ON COLUMN t_env_server.id IS '服务器主键';

COMMENT ON COLUMN t_env_server.name IS '全局唯一服务器名称';

COMMENT ON COLUMN t_env_server.cloud_provider IS '云服务商';

COMMENT ON COLUMN t_env_server.host IS '主机地址';

COMMENT ON COLUMN t_env_server.port IS '连接端口';

COMMENT ON COLUMN t_env_server.account IS '连接账号';

COMMENT ON COLUMN t_env_server.credential IS '连接密码或密钥的Fernet密文，不回显';

COMMENT ON COLUMN t_env_server.status IS '1启用0停用';

COMMENT ON COLUMN t_env_server.remark IS '备注';

COMMENT ON COLUMN t_env_server.created_by IS '创建用户主键';

COMMENT ON COLUMN t_env_server.updated_by IS '最近修改用户主键';

COMMENT ON COLUMN t_env_server.created_at IS '创建时间UTC';

COMMENT ON COLUMN t_env_server.updated_at IS '最近修改时间UTC';

-- 原地改名，保留数据、外键和序列。新旧表并存时拒绝猜测数据来源。
DO $rename$
BEGIN
    IF EXISTS (SELECT FROM pg_class WHERE relnamespace=current_schema()::regnamespace AND relname='t_prompt') THEN
        -- 热重载可能在旧表升级前已按新模型建立空表。只处理结构相同且无数据的空壳。
        IF EXISTS (SELECT FROM pg_class WHERE relnamespace=current_schema()::regnamespace AND relname='t_agent_prompt') THEN
            LOCK TABLE t_prompt, t_agent_prompt IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT FROM t_agent_prompt) OR
               (SELECT array_agg((attname,atttypid,atttypmod) ORDER BY attnum) FROM pg_attribute
                WHERE attrelid='t_prompt'::regclass AND attnum>0 AND NOT attisdropped)
               IS DISTINCT FROM
               (SELECT array_agg((attname,atttypid,atttypmod) ORDER BY attnum) FROM pg_attribute
                WHERE attrelid='t_agent_prompt'::regclass AND attnum>0 AND NOT attisdropped) THEN
                RAISE EXCEPTION '提示词新旧表同时存在且无法安全合并，已停止';
            END IF;
            DROP TABLE t_agent_prompt RESTRICT;
        END IF;
        ALTER TABLE t_prompt RENAME TO t_agent_prompt;
        IF EXISTS (SELECT FROM pg_index WHERE indrelid='t_agent_prompt'::regclass
                   AND indexrelid=to_regclass('idx_create_time')) THEN
            ALTER INDEX idx_create_time RENAME TO ix_agent_prompt_create_time;
        END IF;
    END IF;
END $rename$;

-- 系统设置提示词
CREATE TABLE IF NOT EXISTS t_agent_prompt (
    id BIGSERIAL PRIMARY KEY,
    cat_l1_id VARCHAR(64) NOT NULL,
    cat_l1_name VARCHAR(128) NOT NULL,
    cat_l2_id VARCHAR(64) NOT NULL,
    cat_l2_name VARCHAR(128) NOT NULL,
    content VARCHAR(5000) NOT NULL,
    create_by VARCHAR(64) NOT NULL,
    create_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    update_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT ck_prompt_content_not_blank CHECK (btrim(content) <> '')
);
CREATE INDEX IF NOT EXISTS ix_agent_prompt_create_time ON t_agent_prompt (create_time);

COMMENT ON TABLE t_agent_prompt IS '系统设置提示词';
COMMENT ON COLUMN t_agent_prompt.id IS '提示词编号';
COMMENT ON COLUMN t_agent_prompt.cat_l1_id IS '工作台一级节点编码';
COMMENT ON COLUMN t_agent_prompt.cat_l1_name IS '一级分类名称快照';
COMMENT ON COLUMN t_agent_prompt.cat_l2_id IS '工作台二级节点编码';
COMMENT ON COLUMN t_agent_prompt.cat_l2_name IS '二级分类名称快照';
COMMENT ON COLUMN t_agent_prompt.content IS '提示词正文';
COMMENT ON COLUMN t_agent_prompt.create_by IS '创建用户 ID';
COMMENT ON COLUMN t_agent_prompt.create_time IS '创建时间，UTC';
COMMENT ON COLUMN t_agent_prompt.update_time IS '修改时间，UTC';

-- REQ-000028 环境数据库连接，支持在已有工作台库中单独执行。
CREATE TABLE IF NOT EXISTS t_env_db_connection (
    id BIGSERIAL PRIMARY KEY,
    env_id BIGINT NOT NULL REFERENCES t_env_workspace(id) ON DELETE RESTRICT,
    conn_name VARCHAR(128) NOT NULL,
    db_type VARCHAR(16) NOT NULL,
    host VARCHAR(255) NOT NULL,
    port INTEGER NOT NULL,
    database_name VARCHAR(128),
    username VARCHAR(128),
    password VARCHAR(255),
    password_ciphertext TEXT,
    extra_params TEXT,
    created_by VARCHAR(64) NOT NULL,
    updated_by VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uk_env_conn_name UNIQUE (env_id, conn_name),
    CONSTRAINT ck_env_db_type CHECK (db_type IN ('hive', 'spark', 'mysql', 'postgre')),
    CONSTRAINT ck_env_db_port CHECK (port BETWEEN 1 AND 65535)
);

ALTER TABLE t_env_db_connection ADD COLUMN IF NOT EXISTS password_ciphertext TEXT;

COMMENT ON TABLE t_env_db_connection IS '环境数据库连接配置';
COMMENT ON COLUMN t_env_db_connection.id IS '连接编号';
COMMENT ON COLUMN t_env_db_connection.env_id IS '所属工作环境编号';
COMMENT ON COLUMN t_env_db_connection.conn_name IS '连接名称，同一环境内唯一';
COMMENT ON COLUMN t_env_db_connection.db_type IS '数据库类型，hive、spark、mysql 或 postgre';
COMMENT ON COLUMN t_env_db_connection.host IS '主机地址';
COMMENT ON COLUMN t_env_db_connection.port IS '端口';
COMMENT ON COLUMN t_env_db_connection.database_name IS '数据库名';
COMMENT ON COLUMN t_env_db_connection.username IS '登录用户名';
COMMENT ON COLUMN t_env_db_connection.password IS '历史连接密码，迁移后置空';
COMMENT ON COLUMN t_env_db_connection.password_ciphertext IS '数据库连接密码密文，含版本，禁止回显';
COMMENT ON COLUMN t_env_db_connection.extra_params IS '附加参数原文';
COMMENT ON COLUMN t_env_db_connection.created_by IS '创建用户 ID';
COMMENT ON COLUMN t_env_db_connection.updated_by IS '最后修改用户 ID';
COMMENT ON COLUMN t_env_db_connection.created_at IS '创建时间，UTC';
COMMENT ON COLUMN t_env_db_connection.updated_at IS '最后修改时间，UTC';

-- REQ-000031 当前镜像清单及按镜像 ID 共享的层信息，不记录拉取历史。
CREATE TABLE IF NOT EXISTS t_env_image (
    id BIGSERIAL PRIMARY KEY,
    server_id BIGINT NOT NULL REFERENCES t_env_server(id) ON DELETE CASCADE,
    repository VARCHAR(512) NOT NULL,
    tag VARCHAR(128) NOT NULL,
    image_id VARCHAR(128) NOT NULL,
    size BIGINT,
    create_time TIMESTAMP WITHOUT TIME ZONE,
    update_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uk_docker_image_ref UNIQUE (server_id, repository, tag)
);
CREATE INDEX IF NOT EXISTS idx_docker_image_id ON t_env_image(image_id);
COMMENT ON TABLE t_env_image IS '服务器当前镜像清单';
COMMENT ON COLUMN t_env_image.id IS '镜像清单记录编号';
COMMENT ON COLUMN t_env_image.server_id IS '服务器编号';
COMMENT ON COLUMN t_env_image.repository IS '镜像仓库路径';
COMMENT ON COLUMN t_env_image.tag IS '镜像标签';
COMMENT ON COLUMN t_env_image.image_id IS 'Docker 完整镜像 ID';
COMMENT ON COLUMN t_env_image.size IS '镜像大小，字节';
COMMENT ON COLUMN t_env_image.create_time IS '镜像创建时间，UTC';
COMMENT ON COLUMN t_env_image.update_time IS '采集时间，UTC';

CREATE TABLE IF NOT EXISTS t_env_image_layer (
    id BIGSERIAL PRIMARY KEY,
    image_id VARCHAR(128) NOT NULL,
    layer_order INTEGER NOT NULL,
    layer_digest VARCHAR(128) NOT NULL,
    layer_size BIGINT,
    create_time TIMESTAMP WITHOUT TIME ZONE,
    update_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uk_image_layer UNIQUE (image_id, layer_order),
    CONSTRAINT ck_image_layer_order CHECK (layer_order >= 1)
);
CREATE INDEX IF NOT EXISTS idx_image_id ON t_env_image_layer(image_id);
COMMENT ON TABLE t_env_image_layer IS 'Docker 镜像层明细';
COMMENT ON COLUMN t_env_image_layer.id IS '层明细编号';
COMMENT ON COLUMN t_env_image_layer.image_id IS 'Docker 完整镜像 ID';
COMMENT ON COLUMN t_env_image_layer.layer_order IS '从基础层开始的序号，从 1 起';
COMMENT ON COLUMN t_env_image_layer.layer_digest IS 'RootFS 层摘要';
COMMENT ON COLUMN t_env_image_layer.layer_size IS '层大小，字节';
COMMENT ON COLUMN t_env_image_layer.create_time IS '层创建时间，UTC';
COMMENT ON COLUMN t_env_image_layer.update_time IS '采集时间，UTC';

-- Docker 镜像拉取任务，保留提交时的服务器和镜像名称，不保存连接凭据。
CREATE TABLE IF NOT EXISTS t_env_image_pull_task (
    id BIGSERIAL PRIMARY KEY,
    server_id BIGINT NOT NULL,
    server_name VARCHAR(128) NOT NULL,
    created_by BIGINT NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'queued',
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    started_at TIMESTAMP WITHOUT TIME ZONE,
    finished_at TIMESTAMP WITHOUT TIME ZONE,
    CONSTRAINT ck_pull_task_status CHECK (status IN ('queued','running','success','partial_failed','failed'))
);
CREATE INDEX IF NOT EXISTS idx_pull_task_server ON t_env_image_pull_task(server_id, id);
CREATE INDEX IF NOT EXISTS idx_pull_task_status ON t_env_image_pull_task(status, id);
COMMENT ON TABLE t_env_image_pull_task IS '镜像拉取批次，时间为 UTC';
COMMENT ON COLUMN t_env_image_pull_task.server_id IS '提交时的服务器编号，删除服务器后仍保留历史';
COMMENT ON COLUMN t_env_image_pull_task.created_by IS '提交用户编号';

CREATE TABLE IF NOT EXISTS t_env_image_pull_item (
    id BIGSERIAL PRIMARY KEY,
    task_id BIGINT NOT NULL REFERENCES t_env_image_pull_task(id) ON DELETE CASCADE,
    image_key VARCHAR(32) NOT NULL,
    image_name VARCHAR(255) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'queued',
    message VARCHAR(500) NOT NULL DEFAULT '',
    sync_warning VARCHAR(255),
    started_at TIMESTAMP WITHOUT TIME ZONE,
    finished_at TIMESTAMP WITHOUT TIME ZONE,
    duration_ms BIGINT,
    slot INTEGER,
    lease_token VARCHAR(32),
    lease_until TIMESTAMP WITHOUT TIME ZONE,
    CONSTRAINT uk_pull_item_task_key UNIQUE(task_id, image_key),
    CONSTRAINT uk_pull_item_slot UNIQUE(slot),
    CONSTRAINT ck_pull_item_status CHECK (status IN ('queued','running','success','failed')),
    CONSTRAINT ck_pull_item_lease CHECK (
        (status = 'running' AND slot IS NOT NULL AND slot BETWEEN 1 AND 3
         AND lease_token IS NOT NULL AND lease_until IS NOT NULL)
        OR (status <> 'running' AND slot IS NULL AND lease_token IS NULL AND lease_until IS NULL)
    )
);
CREATE INDEX IF NOT EXISTS idx_pull_item_queued ON t_env_image_pull_item(id) WHERE status = 'queued';
COMMENT ON TABLE t_env_image_pull_item IS '镜像拉取队列与逐项执行结果，时间为 UTC';
COMMENT ON COLUMN t_env_image_pull_item.slot IS '全局执行位置 1 至 3，每个位置最多一个运行项';
COMMENT ON COLUMN t_env_image_pull_item.lease_token IS '当前执行权标识，防止旧工作进程回写';
COMMENT ON COLUMN t_env_image_pull_item.lease_until IS '执行权到期时间，UTC';


-- 每个沙箱对应一个 Compose 项目，服务配置不保存环境变量值。
CREATE TABLE IF NOT EXISTS t_env_sandbox (
    id BIGSERIAL NOT NULL,
    sandbox_name VARCHAR(128) NOT NULL,
    server_id BIGINT NOT NULL,
    compose_project_name VARCHAR(128) NOT NULL,
    compose_path VARCHAR(512) NOT NULL,
    compose_content TEXT NOT NULL,
    status VARCHAR(32) NOT NULL,
    error_message TEXT,
    last_started_at TIMESTAMP WITH TIME ZONE,
    last_stopped_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    CONSTRAINT pk_env_sandbox PRIMARY KEY (id),
    CONSTRAINT uk_env_sandbox_server_name UNIQUE (server_id, sandbox_name),
    CONSTRAINT uk_env_sandbox_server_project UNIQUE (server_id, compose_project_name),
    CONSTRAINT ck_env_sandbox_status CHECK (status IN ('saving','new','starting','running','stopping','stopped','error')),
    CONSTRAINT fk_env_sandbox_server_id FOREIGN KEY(server_id) REFERENCES t_env_server (id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_env_sandbox_server_status ON t_env_sandbox (server_id, status);
CREATE INDEX IF NOT EXISTS idx_env_sandbox_creator_id ON t_env_sandbox (created_by, id);
COMMENT ON TABLE t_env_sandbox IS '沙箱环境配置及最近一次核实的运行状态';
COMMENT ON COLUMN t_env_sandbox.id IS '沙箱主键';
COMMENT ON COLUMN t_env_sandbox.sandbox_name IS '同一服务器下唯一的沙箱名称';
COMMENT ON COLUMN t_env_sandbox.server_id IS '服务器编号';
COMMENT ON COLUMN t_env_sandbox.compose_project_name IS '独立的 Compose 项目标识';
COMMENT ON COLUMN t_env_sandbox.compose_path IS '服务器配置文件路径';
COMMENT ON COLUMN t_env_sandbox.compose_content IS '脱敏的 Compose 配置快照';
COMMENT ON COLUMN t_env_sandbox.status IS 'saving 保存中、new 未启动、starting 启动中、running 运行中、stopping 停止中、stopped 已停止、error 异常';
COMMENT ON COLUMN t_env_sandbox.error_message IS '最近一次失败原因';
COMMENT ON COLUMN t_env_sandbox.last_started_at IS '最近启动时间';
COMMENT ON COLUMN t_env_sandbox.last_stopped_at IS '最近停止时间';
COMMENT ON COLUMN t_env_sandbox.created_at IS '创建时间';
COMMENT ON COLUMN t_env_sandbox.updated_at IS '修改时间';
COMMENT ON COLUMN t_env_sandbox.created_by IS '创建人';
COMMENT ON COLUMN t_env_sandbox.updated_by IS '修改人';

CREATE TABLE IF NOT EXISTS t_env_sandbox_service (
    id BIGSERIAL NOT NULL,
    sandbox_id BIGINT NOT NULL,
    service_name VARCHAR(63) NOT NULL,
    service_type VARCHAR(16) NOT NULL,
    image_id BIGINT,
    image_name VARCHAR(641) NOT NULL,
    working_dir VARCHAR(512) NOT NULL,
    command TEXT NOT NULL,
    ports JSONB NOT NULL,
    environment JSONB NOT NULL,
    volumes JSONB NOT NULL,
    sort_order INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    CONSTRAINT pk_env_sandbox_service PRIMARY KEY (id),
    CONSTRAINT uk_env_sandbox_service_name UNIQUE (sandbox_id, service_name),
    CONSTRAINT ck_env_sandbox_service_type CHECK (service_type IN ('development','normal')),
    CONSTRAINT fk_env_sandbox_service_sandbox_id FOREIGN KEY(sandbox_id) REFERENCES t_env_sandbox (id) ON DELETE CASCADE,
    CONSTRAINT fk_env_sandbox_service_image_id FOREIGN KEY(image_id) REFERENCES t_env_image (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_env_sandbox_service_image_id ON t_env_sandbox_service (image_id);
COMMENT ON TABLE t_env_sandbox_service IS '沙箱内各 Compose 服务与镜像配置';
COMMENT ON COLUMN t_env_sandbox_service.id IS '服务配置主键';
COMMENT ON COLUMN t_env_sandbox_service.sandbox_id IS '所属沙箱';
COMMENT ON COLUMN t_env_sandbox_service.service_name IS '服务名称';
COMMENT ON COLUMN t_env_sandbox_service.service_type IS 'development 开发环境、normal 普通服务';
COMMENT ON COLUMN t_env_sandbox_service.image_id IS '本机镜像清单编号，清单移除后保留名称快照';
COMMENT ON COLUMN t_env_sandbox_service.image_name IS '仓库与标签快照';
COMMENT ON COLUMN t_env_sandbox_service.working_dir IS '容器工作目录，空值沿用镜像默认值';
COMMENT ON COLUMN t_env_sandbox_service.command IS '容器启动命令，空值沿用默认值';
COMMENT ON COLUMN t_env_sandbox_service.ports IS '宿主端口与容器端口映射';
COMMENT ON COLUMN t_env_sandbox_service.environment IS '环境变量名与服务器文件中的引用，不保存明文值';
COMMENT ON COLUMN t_env_sandbox_service.volumes IS '项目内命名卷与容器挂载目录';
COMMENT ON COLUMN t_env_sandbox_service.sort_order IS '服务展示顺序';
COMMENT ON COLUMN t_env_sandbox_service.created_at IS '创建时间';
COMMENT ON COLUMN t_env_sandbox_service.updated_at IS '修改时间';
COMMENT ON COLUMN t_env_sandbox_service.created_by IS '创建人';
COMMENT ON COLUMN t_env_sandbox_service.updated_by IS '修改人';

CREATE TABLE t_llm_model_config (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY,
    model_name VARCHAR(128) NOT NULL,
    base_url VARCHAR(512) NOT NULL,
    api_key_ciphertext TEXT NOT NULL,
    provider VARCHAR(128) NOT NULL,
    status VARCHAR(32) DEFAULT 'untested' NOT NULL,
    remark VARCHAR(500),
    last_test_at TIMESTAMP WITH TIME ZONE,
    last_test_error TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    CONSTRAINT pk_llm_model_config PRIMARY KEY (id),
    CONSTRAINT uk_llm_model_config_base_url_model_name UNIQUE (base_url, model_name),
    CONSTRAINT ck_llm_model_config_status CHECK (status IN ('untested','available','unavailable'))
);
COMMENT ON TABLE t_llm_model_config IS 'Agent 模型配置明细，每行对应一个服务地址下的一个模型';
COMMENT ON COLUMN t_llm_model_config.id IS '模型配置编号';
COMMENT ON COLUMN t_llm_model_config.model_name IS '服务商 API 接受的模型 ID';
COMMENT ON COLUMN t_llm_model_config.base_url IS '模型服务根地址，含可选版本路径';
COMMENT ON COLUMN t_llm_model_config.api_key_ciphertext IS '敏感凭据，仅存储密文';
COMMENT ON COLUMN t_llm_model_config.provider IS '模型厂商';
COMMENT ON COLUMN t_llm_model_config.status IS 'untested 未测试、available 正常、unavailable 异常';
COMMENT ON COLUMN t_llm_model_config.remark IS '可选备注';
COMMENT ON COLUMN t_llm_model_config.last_test_at IS '最近测试完成时间，空表示未测试';
COMMENT ON COLUMN t_llm_model_config.last_test_error IS '最近测试的脱敏错误，正常或未测试时为空';
COMMENT ON COLUMN t_llm_model_config.created_at IS '创建时间';
COMMENT ON COLUMN t_llm_model_config.updated_at IS '最近更新时间，含测试结果更新';
COMMENT ON COLUMN t_llm_model_config.created_by IS '创建人标识';
COMMENT ON COLUMN t_llm_model_config.updated_by IS '最近更新人标识';

COMMIT;
