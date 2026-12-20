-- 个人数仓工作台 PostgreSQL 空库表结构
-- 对应 backend/app/models 的 28 张表，要求 PostgreSQL 15 或更高版本。除显式声明的数据库默认值外，其余默认值由后端 ORM 填充。
-- 完整初始化请执行同目录的 init.sql。已有空库时可用库所有者直接执行本文件。
-- 全部建表操作在同一事务中执行。遇到同名表或其他错误时整批回滚。

BEGIN;
SET LOCAL search_path TO public;

-- 公司
CREATE TABLE company (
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
CREATE TABLE workspace_project (
    id VARCHAR(64) NOT NULL,
    project_name VARCHAR(128) NOT NULL,
    company_id INTEGER NOT NULL,
    description TEXT,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_project_company_name UNIQUE (company_id, project_name),
    FOREIGN KEY(company_id) REFERENCES company (id)
);

-- 工作环境
CREATE TABLE workspace_environment (
    id SERIAL NOT NULL,
    environment_code VARCHAR(64) NOT NULL,
    company_id INTEGER NOT NULL,
    environment_name VARCHAR(128) NOT NULL,
    environment_type VARCHAR(32) NOT NULL,
    query_portal_url TEXT,
    account_name VARCHAR(128),
    account_password VARCHAR(256),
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
    FOREIGN KEY(company_id) REFERENCES company (id)
);

-- 项目与环境关联
CREATE TABLE project_environment_link (
    project_id VARCHAR(64) NOT NULL,
    environment_id INTEGER NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (project_id, environment_id),
    FOREIGN KEY(project_id) REFERENCES workspace_project (id),
    FOREIGN KEY(environment_id) REFERENCES workspace_environment (id)
);

CREATE INDEX ix_project_environment_link_environment_id ON project_environment_link (environment_id);

-- SQL 资产
CREATE TABLE sql_asset (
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
    FOREIGN KEY(environment_id) REFERENCES workspace_environment (id)
);

CREATE INDEX ix_sql_asset_environment_updated ON sql_asset (environment_id, updated_at);

-- SQL 快照
CREATE TABLE sql_snapshot (
    id SERIAL NOT NULL,
    sql_asset_id INTEGER NOT NULL,
    version_no INTEGER NOT NULL,
    content TEXT NOT NULL,
    change_note VARCHAR(512),
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_sql_snapshot_version UNIQUE (sql_asset_id, version_no),
    FOREIGN KEY(sql_asset_id) REFERENCES sql_asset (id)
);

-- 查询运行记录
CREATE TABLE query_run_record (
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
    FOREIGN KEY(environment_id) REFERENCES workspace_environment (id),
    FOREIGN KEY(sql_asset_id) REFERENCES sql_asset (id)
);

CREATE INDEX ix_run_asset_executed ON query_run_record (sql_asset_id, executed_at);

CREATE INDEX ix_run_environment_executed ON query_run_record (environment_id, executed_at);

-- 数仓模型
CREATE TABLE warehouse_model (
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
    FOREIGN KEY(company_id) REFERENCES company (id),
    UNIQUE (model_code)
);

CREATE INDEX ix_warehouse_model_company ON warehouse_model (company_id);

-- 数仓模型与项目关联
CREATE TABLE warehouse_model_project_link (
    model_id BIGINT NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (model_id, project_id),
    FOREIGN KEY(model_id) REFERENCES warehouse_model (id),
    FOREIGN KEY(project_id) REFERENCES workspace_project (id)
);

CREATE INDEX ix_warehouse_model_project_link_project_id ON warehouse_model_project_link (project_id);

-- 问题卡片
CREATE TABLE incident_card (
    id SERIAL NOT NULL,
    environment_id INTEGER NOT NULL,
    title VARCHAR(256) NOT NULL,
    incident_type VARCHAR(32) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    status VARCHAR(32) NOT NULL,
    symptom_desc TEXT,
    impact_scope TEXT,
    root_cause TEXT,
    fix_action TEXT,
    review_note TEXT,
    discovered_at TIMESTAMP WITHOUT TIME ZONE,
    resolved_at TIMESTAMP WITHOUT TIME ZONE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(environment_id) REFERENCES workspace_environment (id)
);

CREATE INDEX ix_incident_environment_updated ON incident_card (environment_id, updated_at);

-- 排查步骤
CREATE TABLE trace_step (
    id SERIAL NOT NULL,
    incident_id INTEGER NOT NULL,
    step_no INTEGER NOT NULL,
    action_type VARCHAR(32) NOT NULL,
    action_desc TEXT NOT NULL,
    evidence_ref TEXT,
    intermediate_conclusion TEXT,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_trace_step_number UNIQUE (incident_id, step_no),
    FOREIGN KEY(incident_id) REFERENCES incident_card (id)
);

-- 问题与证据关联
CREATE TABLE incident_link (
    id SERIAL NOT NULL,
    incident_id INTEGER NOT NULL,
    target_type VARCHAR(32) NOT NULL,
    target_id INTEGER,
    target_ref TEXT,
    link_role VARCHAR(32),
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(incident_id) REFERENCES incident_card (id)
);

CREATE INDEX ix_incident_link_incident_id ON incident_link (incident_id, id);

-- 知识笔记
CREATE TABLE knowledge_note (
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
    FOREIGN KEY(environment_id) REFERENCES workspace_environment (id)
);

CREATE INDEX ix_knowledge_note_environment ON knowledge_note (environment_id);

-- 知识规范
CREATE TABLE knowledge_standard (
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
    FOREIGN KEY(company_id) REFERENCES company (id)
);

-- 规范与项目关联
CREATE TABLE standard_project_link (
    standard_id INTEGER NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (standard_id, project_id),
    FOREIGN KEY(standard_id) REFERENCES knowledge_standard (id),
    FOREIGN KEY(project_id) REFERENCES workspace_project (id)
);

CREATE INDEX ix_standard_project_link_project_id ON standard_project_link (project_id);

-- 业务口径
CREATE TABLE business_glossary (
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
    FOREIGN KEY(company_id) REFERENCES company (id)
);

-- 业务口径与项目关联
CREATE TABLE glossary_project_link (
    glossary_id INTEGER NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (glossary_id, project_id),
    FOREIGN KEY(glossary_id) REFERENCES business_glossary (id),
    FOREIGN KEY(project_id) REFERENCES workspace_project (id)
);

CREATE INDEX ix_glossary_project_link_project_id ON glossary_project_link (project_id);

-- 指标定义
CREATE TABLE metric_definition (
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
    FOREIGN KEY(company_id) REFERENCES company (id)
);

-- 指标与项目关联
CREATE TABLE metric_project_link (
    metric_id INTEGER NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (metric_id, project_id),
    FOREIGN KEY(metric_id) REFERENCES metric_definition (id),
    FOREIGN KEY(project_id) REFERENCES workspace_project (id)
);

CREATE INDEX ix_metric_project_link_project_id ON metric_project_link (project_id);

-- 实体变更历史
CREATE TABLE entity_change_log (
    id SERIAL NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_key VARCHAR(128) NOT NULL,
    action VARCHAR(32) NOT NULL,
    title VARCHAR(256) NOT NULL,
    description TEXT NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    PRIMARY KEY (id)
);

CREATE INDEX ix_history_entity_time ON entity_change_log (entity_type, entity_key, created_at, id);

-- 模型代码逻辑：文件名对应模型英文名，SQL 作为文本存储。
CREATE TABLE model_code_logic (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    model_name TEXT NOT NULL,
    processing_logic TEXT NOT NULL,
    CONSTRAINT uk_model_code_logic_model_name UNIQUE (model_name)
);

-- 三阶段需求文档流程
CREATE TABLE requirement (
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
	FOREIGN KEY(company_id) REFERENCES company (id),
	FOREIGN KEY(project_id) REFERENCES workspace_project (id),
	UNIQUE (create_key)
);

CREATE INDEX ix_requirement_scope_updated ON requirement (company_id, project_id, updated_at);

CREATE TABLE requirement_event (
	id BIGSERIAL NOT NULL,
	requirement_id BIGINT NOT NULL,
	node_code VARCHAR(32),
	event_type VARCHAR(32) NOT NULL,
	operator VARCHAR(100) NOT NULL,
	details JSON NOT NULL,
	idempotency_key VARCHAR(100) NOT NULL,
	request_payload JSON NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_requirement_event_request UNIQUE (requirement_id, idempotency_key),
	FOREIGN KEY(requirement_id) REFERENCES requirement (id)
);

CREATE INDEX ix_requirement_event_time ON requirement_event (requirement_id, created_at);

CREATE TABLE requirement_node (
	id BIGSERIAL NOT NULL,
	requirement_id BIGINT NOT NULL,
	node_code VARCHAR(32) NOT NULL,
	sort_order INTEGER NOT NULL,
	status VARCHAR(24) NOT NULL,
	draft_sections JSON NOT NULL,
	supplementary_materials TEXT NOT NULL,
	input_snapshot JSON NOT NULL,
	resource_snapshot JSON NOT NULL,
	current_output_version_id BIGINT,
	approved_output_version_id BIGINT,
	PRIMARY KEY (id),
	CONSTRAINT uq_requirement_node UNIQUE (requirement_id, node_code),
	CONSTRAINT ck_requirement_node_code CHECK (node_code IN ('requirement_proposal','product_design','technical_solution','acceptance_criteria')),
	CONSTRAINT ck_requirement_node_status CHECK (status IN ('idle','queued','running','completed','failed')),
	FOREIGN KEY(requirement_id) REFERENCES requirement (id)
);

CREATE TABLE requirement_output_version (
	id BIGSERIAL NOT NULL,
	node_id BIGINT NOT NULL,
	version_no INTEGER NOT NULL,
	sections JSON NOT NULL,
	content TEXT NOT NULL,
	input_snapshot JSON NOT NULL,
	resource_snapshot JSON NOT NULL,
	supplementary_materials TEXT NOT NULL,
	created_by VARCHAR(100) NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_requirement_output_version UNIQUE (node_id, version_no),
	FOREIGN KEY(node_id) REFERENCES requirement_node (id)
);

CREATE TABLE requirement_review (
	id BIGSERIAL NOT NULL,
	node_id BIGINT NOT NULL,
	output_version_id BIGINT NOT NULL,
	input_version_ids JSON NOT NULL,
	decision VARCHAR(16) NOT NULL,
	checklist JSON NOT NULL,
	reviewer VARCHAR(100) NOT NULL,
	reviewer_source VARCHAR(32) NOT NULL,
	comment TEXT NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(node_id) REFERENCES requirement_node (id),
	FOREIGN KEY(output_version_id) REFERENCES requirement_output_version (id)
);

ALTER TABLE requirement_node ADD CONSTRAINT fk_requirement_node_approved_version FOREIGN KEY(approved_output_version_id) REFERENCES requirement_output_version (id);

ALTER TABLE requirement_node ADD CONSTRAINT fk_requirement_node_current_version FOREIGN KEY(current_output_version_id) REFERENCES requirement_output_version (id);

-- 表与字段中文注释
COMMENT ON TABLE public.model_code_logic IS '模型SQL加工逻辑';
COMMENT ON COLUMN public.model_code_logic.id IS '记录主键';
COMMENT ON COLUMN public.model_code_logic.model_name IS '模型英文名，取SQL文件名去掉.sql后缀';
COMMENT ON COLUMN public.model_code_logic.processing_logic IS 'SQL文件完整加工逻辑，保留换行和注释';
COMMENT ON TABLE public.warehouse_model IS '数仓模型元数据';
COMMENT ON COLUMN public.warehouse_model.id IS '记录主键';
COMMENT ON COLUMN public.warehouse_model.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.warehouse_model.model_code IS '模型英文编码，全局唯一';
COMMENT ON COLUMN public.warehouse_model.model_name IS '模型中文展示名称';
COMMENT ON COLUMN public.warehouse_model.model_database_name IS '模型所属数据库名称';
COMMENT ON COLUMN public.warehouse_model.model_table_name IS '模型表英文名称';
COMMENT ON COLUMN public.warehouse_model.model_business_domain IS '模型所属业务域';
COMMENT ON COLUMN public.warehouse_model.model_data_domain IS '模型所属数据域';
COMMENT ON COLUMN public.warehouse_model.layer IS '数仓分层';
COMMENT ON COLUMN public.warehouse_model.subject_domain IS '主题域';
COMMENT ON COLUMN public.warehouse_model.model_type IS '模型类型';
COMMENT ON COLUMN public.warehouse_model.storage_type IS '存储类型';
COMMENT ON COLUMN public.warehouse_model.table_description IS '模型表业务描述';
COMMENT ON COLUMN public.warehouse_model.partition_field IS '分区字段';
COMMENT ON COLUMN public.warehouse_model.owner IS '负责人';
COMMENT ON COLUMN public.warehouse_model.status IS '业务状态';
COMMENT ON COLUMN public.warehouse_model.tags_text IS '模型标签序列化文本';
COMMENT ON COLUMN public.warehouse_model.schedule_cycle IS '调度周期';
COMMENT ON COLUMN public.warehouse_model.refresh_mode IS '数据刷新方式';
COMMENT ON COLUMN public.warehouse_model.core_metric IS '核心指标说明';
COMMENT ON COLUMN public.warehouse_model.remark IS '备注';
COMMENT ON COLUMN public.warehouse_model.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.warehouse_model.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.warehouse_model_project_link IS '数仓模型与项目关联';
COMMENT ON COLUMN public.warehouse_model_project_link.model_id IS '数仓模型主键，关联warehouse_model.id';
COMMENT ON COLUMN public.warehouse_model_project_link.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.warehouse_model_project_link.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.requirement IS '需求分析主信息';
COMMENT ON COLUMN public.requirement.id IS '记录主键';
COMMENT ON COLUMN public.requirement.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.requirement.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.requirement.title IS '标题';
COMMENT ON COLUMN public.requirement.category IS '需求分类：business业务需求、data数据需求、technical技术需求';
COMMENT ON COLUMN public.requirement.deleted_at IS '软删除时间，非空表示已从需求列表移除';
COMMENT ON COLUMN public.requirement.owner IS '负责人';
COMMENT ON COLUMN public.requirement.background IS '需求业务背景';
COMMENT ON COLUMN public.requirement.idea IS '原始需求想法';
COMMENT ON COLUMN public.requirement.due_date IS '期望文档完成日期，格式YYYY-MM-DD';
COMMENT ON COLUMN public.requirement.status IS '需求状态：idle未执行、running执行中、completed已完成、failed执行失败、archived已归档';
COMMENT ON COLUMN public.requirement.current_node IS '当前节点编码：product_design、technical_solution、acceptance_criteria';
COMMENT ON COLUMN public.requirement.revision IS '需求修订号，用于写操作乐观并发校验';
COMMENT ON COLUMN public.requirement.create_key IS '创建需求的全局唯一幂等键';
COMMENT ON COLUMN public.requirement.create_payload IS '首次创建请求快照，用于核对幂等请求内容';
COMMENT ON COLUMN public.requirement.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.requirement.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.requirement_node IS '需求分析三阶段流程节点';
COMMENT ON COLUMN public.requirement_node.id IS '记录主键';
COMMENT ON COLUMN public.requirement_node.requirement_id IS '所属需求主键，关联requirement.id';
COMMENT ON COLUMN public.requirement_node.node_code IS '流程节点编码：product_design、technical_solution、acceptance_criteria';
COMMENT ON COLUMN public.requirement_node.sort_order IS '节点顺序，依次为1、2、3';
COMMENT ON COLUMN public.requirement_node.status IS '节点状态：idle未执行、queued待执行、running执行中、completed已完成、failed执行失败';
COMMENT ON COLUMN public.requirement_node.draft_sections IS '当前可编辑章节JSON对象，以模板章节key索引正文';
COMMENT ON COLUMN public.requirement_node.supplementary_materials IS '补充说明、参考链接或约束';
COMMENT ON COLUMN public.requirement_node.input_snapshot IS '使用时的输入快照，含需求想法或上游文档版本及正文';
COMMENT ON COLUMN public.requirement_node.resource_snapshot IS '辅助资源快照数组，含模型SQL、规范、口径或指标内容';
COMMENT ON COLUMN public.requirement_node.current_output_version_id IS '当前提交版本主键，关联requirement_output_version.id';
COMMENT ON COLUMN public.requirement_node.approved_output_version_id IS '历史审批版本指针，仅兼容旧数据，不参与当前流程';
COMMENT ON TABLE public.requirement_output_version IS '需求文档不可变提交版本';
COMMENT ON COLUMN public.requirement_output_version.id IS '记录主键';
COMMENT ON COLUMN public.requirement_output_version.node_id IS '所属节点主键，关联requirement_node.id';
COMMENT ON COLUMN public.requirement_output_version.version_no IS '所属对象内递增的版本号';
COMMENT ON COLUMN public.requirement_output_version.sections IS '提交时冻结的文档章节JSON对象';
COMMENT ON COLUMN public.requirement_output_version.content IS '提交时生成的Markdown文档完整正文，历史版本不可变';
COMMENT ON COLUMN public.requirement_output_version.input_snapshot IS '使用时的输入快照，含需求想法或上游文档版本及正文';
COMMENT ON COLUMN public.requirement_output_version.resource_snapshot IS '辅助资源快照数组，含模型SQL、规范、口径或指标内容';
COMMENT ON COLUMN public.requirement_output_version.supplementary_materials IS '补充说明、参考链接或约束';
COMMENT ON COLUMN public.requirement_output_version.created_by IS '文档提交人，首版为人工填写';
COMMENT ON COLUMN public.requirement_output_version.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.requirement_review IS '历史需求审批记录，仅归档保留';
COMMENT ON COLUMN public.requirement_review.id IS '记录主键';
COMMENT ON COLUMN public.requirement_review.node_id IS '所属节点主键，关联requirement_node.id';
COMMENT ON COLUMN public.requirement_review.output_version_id IS '本次审批的输出文档版本主键';
COMMENT ON COLUMN public.requirement_review.input_version_ids IS '审批依据版本映射，第3步同时记录产品和技术方案版本';
COMMENT ON COLUMN public.requirement_review.decision IS '审批结论：approve通过，reject退回';
COMMENT ON COLUMN public.requirement_review.checklist IS '人工确认检查项及勾选结果快照';
COMMENT ON COLUMN public.requirement_review.reviewer IS '人工确认人，首版为人工填写';
COMMENT ON COLUMN public.requirement_review.reviewer_source IS '确认人来源，首版为manual_self_review人工自审';
COMMENT ON COLUMN public.requirement_review.comment IS '审批意见，退回时必须填写原因';
COMMENT ON COLUMN public.requirement_review.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.requirement_event IS '需求流程操作事件与幂等记录';
COMMENT ON COLUMN public.requirement_event.id IS '记录主键';
COMMENT ON COLUMN public.requirement_event.requirement_id IS '所属需求主键，关联requirement.id';
COMMENT ON COLUMN public.requirement_event.node_code IS '关联节点编码，需求级操作可为空';
COMMENT ON COLUMN public.requirement_event.event_type IS '事件类型：created、save、submit、withdraw、review、reopen、metadata、archive、generate';
COMMENT ON COLUMN public.requirement_event.operator IS '本次操作人，首版为人工填写';
COMMENT ON COLUMN public.requirement_event.details IS '事件详情JSON对象，记录版本、审批结论、原因或失效范围';
COMMENT ON COLUMN public.requirement_event.idempotency_key IS '请求幂等键，同一需求内唯一';
COMMENT ON COLUMN public.requirement_event.request_payload IS '请求参数快照，用于核对同一幂等键的操作与内容';
COMMENT ON COLUMN public.requirement_event.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.company IS '公司基础信息';
COMMENT ON COLUMN public.company.id IS '记录主键';
COMMENT ON COLUMN public.company.company_name IS '公司名称，全局唯一';
COMMENT ON COLUMN public.company.network_mode IS '公司支持的网络模式，存储为单值文本，由服务层转换接口数组';
COMMENT ON COLUMN public.company.note IS '补充说明';
COMMENT ON COLUMN public.company.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.company.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.incident_card IS '问题卡片';
COMMENT ON COLUMN public.incident_card.id IS '记录主键';
COMMENT ON COLUMN public.incident_card.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.incident_card.title IS '标题';
COMMENT ON COLUMN public.incident_card.incident_type IS '问题分类';
COMMENT ON COLUMN public.incident_card.severity IS '问题严重程度';
COMMENT ON COLUMN public.incident_card.status IS '业务状态';
COMMENT ON COLUMN public.incident_card.symptom_desc IS '问题现象描述';
COMMENT ON COLUMN public.incident_card.impact_scope IS '影响范围';
COMMENT ON COLUMN public.incident_card.root_cause IS '问题根因';
COMMENT ON COLUMN public.incident_card.fix_action IS '修复措施';
COMMENT ON COLUMN public.incident_card.review_note IS '复盘结论';
COMMENT ON COLUMN public.incident_card.discovered_at IS '问题发现时间';
COMMENT ON COLUMN public.incident_card.resolved_at IS '问题解决时间';
COMMENT ON COLUMN public.incident_card.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.incident_card.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.trace_step IS '问题排查步骤';
COMMENT ON COLUMN public.trace_step.id IS '记录主键';
COMMENT ON COLUMN public.trace_step.incident_id IS '所属问题主键，关联incident_card.id';
COMMENT ON COLUMN public.trace_step.step_no IS '问题内排查步骤序号';
COMMENT ON COLUMN public.trace_step.action_type IS '排查动作类型';
COMMENT ON COLUMN public.trace_step.action_desc IS '排查动作描述';
COMMENT ON COLUMN public.trace_step.evidence_ref IS '证据链接或引用';
COMMENT ON COLUMN public.trace_step.intermediate_conclusion IS '本步骤中间结论';
COMMENT ON COLUMN public.trace_step.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.incident_link IS '问题与证据关联';
COMMENT ON COLUMN public.incident_link.id IS '记录主键';
COMMENT ON COLUMN public.incident_link.incident_id IS '所属问题主键，关联incident_card.id';
COMMENT ON COLUMN public.incident_link.target_type IS '关联目标类型';
COMMENT ON COLUMN public.incident_link.target_id IS '关联目标标识，多态引用，不建立物理外键';
COMMENT ON COLUMN public.incident_link.target_ref IS '关联目标外部链接或引用';
COMMENT ON COLUMN public.incident_link.link_role IS '目标在问题中的关联角色';
COMMENT ON COLUMN public.incident_link.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.sql_asset IS 'SQL资产';
COMMENT ON COLUMN public.sql_asset.id IS '记录主键';
COMMENT ON COLUMN public.sql_asset.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.sql_asset.title IS '标题';
COMMENT ON COLUMN public.sql_asset.sql_type IS 'SQL资产分类';
COMMENT ON COLUMN public.sql_asset.content IS '保存的SQL完整正文，仅存储文本，不执行SQL';
COMMENT ON COLUMN public.sql_asset.dialect IS 'SQL方言';
COMMENT ON COLUMN public.sql_asset.summary IS '内容摘要';
COMMENT ON COLUMN public.sql_asset.tags IS 'SQL标签JSON对象';
COMMENT ON COLUMN public.sql_asset.is_favorite IS '是否收藏';
COMMENT ON COLUMN public.sql_asset.status IS '业务状态';
COMMENT ON COLUMN public.sql_asset.source_type IS '来源类型';
COMMENT ON COLUMN public.sql_asset.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.sql_asset.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.sql_snapshot IS 'SQL资产版本快照';
COMMENT ON COLUMN public.sql_snapshot.id IS '记录主键';
COMMENT ON COLUMN public.sql_snapshot.sql_asset_id IS '关联SQL资产主键，关联sql_asset.id';
COMMENT ON COLUMN public.sql_snapshot.version_no IS '所属对象内递增的版本号';
COMMENT ON COLUMN public.sql_snapshot.content IS '创建快照时冻结的SQL正文';
COMMENT ON COLUMN public.sql_snapshot.change_note IS '版本变更说明';
COMMENT ON COLUMN public.sql_snapshot.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.query_run_record IS '查询运行结果记录';
COMMENT ON COLUMN public.query_run_record.id IS '记录主键';
COMMENT ON COLUMN public.query_run_record.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.query_run_record.sql_asset_id IS '关联SQL资产主键，关联sql_asset.id';
COMMENT ON COLUMN public.query_run_record.run_mode IS '查询执行方式，由调用方记录';
COMMENT ON COLUMN public.query_run_record.run_status IS '执行结果状态，由调用方提供';
COMMENT ON COLUMN public.query_run_record.result_type IS '结果类型';
COMMENT ON COLUMN public.query_run_record.result_ref IS '结果引用地址';
COMMENT ON COLUMN public.query_run_record.result_summary IS '执行结果摘要';
COMMENT ON COLUMN public.query_run_record.row_count IS '结果行数';
COMMENT ON COLUMN public.query_run_record.error_message IS '执行错误信息';
COMMENT ON COLUMN public.query_run_record.executed_at IS '执行记录时间，应用按UTC写入';
COMMENT ON TABLE public.workspace_environment IS '工作环境与访问配置';
COMMENT ON COLUMN public.workspace_environment.id IS '记录主键';
COMMENT ON COLUMN public.workspace_environment.environment_code IS '环境唯一编码';
COMMENT ON COLUMN public.workspace_environment.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.workspace_environment.environment_name IS '环境名称，同一公司内唯一';
COMMENT ON COLUMN public.workspace_environment.environment_type IS '环境类型，例如系统、数据库连接';
COMMENT ON COLUMN public.workspace_environment.query_portal_url IS '查询平台入口地址';
COMMENT ON COLUMN public.workspace_environment.account_name IS '环境访问账户名';
COMMENT ON COLUMN public.workspace_environment.account_password IS '环境访问账户密码';
COMMENT ON COLUMN public.workspace_environment.network_mode IS '网络访问模式';
COMMENT ON COLUMN public.workspace_environment.dialect IS 'SQL方言';
COMMENT ON COLUMN public.workspace_environment.timezone IS '业务时区，例如Asia/Shanghai';
COMMENT ON COLUMN public.workspace_environment.description IS '描述信息';
COMMENT ON COLUMN public.workspace_environment.is_active IS '是否启用';
COMMENT ON COLUMN public.workspace_environment.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.workspace_environment.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.knowledge_note IS '知识笔记';
COMMENT ON COLUMN public.knowledge_note.id IS '记录主键';
COMMENT ON COLUMN public.knowledge_note.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.knowledge_note.title IS '标题';
COMMENT ON COLUMN public.knowledge_note.note_type IS '知识笔记分类';
COMMENT ON COLUMN public.knowledge_note.content IS '知识笔记正文';
COMMENT ON COLUMN public.knowledge_note.summary IS '内容摘要';
COMMENT ON COLUMN public.knowledge_note.source_type IS '来源类型';
COMMENT ON COLUMN public.knowledge_note.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.knowledge_note.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.knowledge_standard IS '规范标准';
COMMENT ON COLUMN public.knowledge_standard.id IS '记录主键';
COMMENT ON COLUMN public.knowledge_standard.standard_name IS '规范名称';
COMMENT ON COLUMN public.knowledge_standard.standard_type IS '规范分类';
COMMENT ON COLUMN public.knowledge_standard.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.knowledge_standard.status IS '业务状态';
COMMENT ON COLUMN public.knowledge_standard.rule_content IS '规范规则正文';
COMMENT ON COLUMN public.knowledge_standard.positive_example IS '符合规范的正向示例';
COMMENT ON COLUMN public.knowledge_standard.negative_example IS '不符合规范的反向示例';
COMMENT ON COLUMN public.knowledge_standard.note IS '补充说明';
COMMENT ON COLUMN public.knowledge_standard.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.knowledge_standard.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.standard_project_link IS '规范与项目关联';
COMMENT ON COLUMN public.standard_project_link.standard_id IS '规范主键，关联knowledge_standard.id';
COMMENT ON COLUMN public.standard_project_link.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.standard_project_link.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.business_glossary IS '业务口径';
COMMENT ON COLUMN public.business_glossary.id IS '记录主键';
COMMENT ON COLUMN public.business_glossary.glossary_name IS '业务口径名称';
COMMENT ON COLUMN public.business_glossary.business_domain IS '业务域';
COMMENT ON COLUMN public.business_glossary.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.business_glossary.definition IS '业务定义';
COMMENT ON COLUMN public.business_glossary.statistical_scope IS '统计范围与口径';
COMMENT ON COLUMN public.business_glossary.data_source IS '数据来源';
COMMENT ON COLUMN public.business_glossary.note IS '补充说明';
COMMENT ON COLUMN public.business_glossary.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.business_glossary.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.glossary_project_link IS '业务口径与项目关联';
COMMENT ON COLUMN public.glossary_project_link.glossary_id IS '业务口径主键，关联business_glossary.id';
COMMENT ON COLUMN public.glossary_project_link.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.glossary_project_link.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.metric_definition IS '指标定义';
COMMENT ON COLUMN public.metric_definition.id IS '记录主键';
COMMENT ON COLUMN public.metric_definition.metric_name IS '指标名称';
COMMENT ON COLUMN public.metric_definition.metric_code IS '指标编码';
COMMENT ON COLUMN public.metric_definition.field_type IS '指标字段数据类型';
COMMENT ON COLUMN public.metric_definition.business_domain IS '业务域';
COMMENT ON COLUMN public.metric_definition.metric_category IS '指标分类';
COMMENT ON COLUMN public.metric_definition.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.metric_definition.definition IS '业务定义';
COMMENT ON COLUMN public.metric_definition.calculation_rule IS '指标计算规则';
COMMENT ON COLUMN public.metric_definition.time_granularity IS '统计时间粒度';
COMMENT ON COLUMN public.metric_definition.unit IS '计量单位';
COMMENT ON COLUMN public.metric_definition.note IS '补充说明';
COMMENT ON COLUMN public.metric_definition.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.metric_definition.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.metric_project_link IS '指标与项目关联';
COMMENT ON COLUMN public.metric_project_link.metric_id IS '指标主键，关联metric_definition.id';
COMMENT ON COLUMN public.metric_project_link.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.metric_project_link.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.workspace_project IS '工作项目';
COMMENT ON COLUMN public.workspace_project.id IS '记录主键';
COMMENT ON COLUMN public.workspace_project.project_name IS '项目名称，同一公司内唯一';
COMMENT ON COLUMN public.workspace_project.company_id IS '所属公司主键，关联company.id';
COMMENT ON COLUMN public.workspace_project.description IS '描述信息';
COMMENT ON COLUMN public.workspace_project.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON COLUMN public.workspace_project.updated_at IS '最后更新时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.project_environment_link IS '项目与环境关联';
COMMENT ON COLUMN public.project_environment_link.project_id IS '所属项目标识，关联workspace_project.id';
COMMENT ON COLUMN public.project_environment_link.environment_id IS '所属环境主键，关联workspace_environment.id';
COMMENT ON COLUMN public.project_environment_link.created_at IS '创建时间，应用按UTC写入无时区时间戳';
COMMENT ON TABLE public.entity_change_log IS '业务实体变更历史';
COMMENT ON COLUMN public.entity_change_log.id IS '记录主键';
COMMENT ON COLUMN public.entity_change_log.entity_type IS '发生变更的业务实体类型';
COMMENT ON COLUMN public.entity_change_log.entity_key IS '业务实体标识，名称或主键的字符串形式';
COMMENT ON COLUMN public.entity_change_log.action IS '变更动作，例如创建、更新、删除';
COMMENT ON COLUMN public.entity_change_log.title IS '标题';
COMMENT ON COLUMN public.entity_change_log.description IS '本次变更的详细说明';
COMMENT ON COLUMN public.entity_change_log.created_at IS '创建时间，应用按UTC写入无时区时间戳';

-- 智能问数
CREATE TABLE qa_conversation (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(128) NOT NULL,
    title VARCHAR(50) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_qa_owner_title CHECK (btrim(user_id) <> '' AND btrim(title) <> '')
);
CREATE INDEX ix_qa_recent ON qa_conversation (user_id, updated_at DESC, id DESC);

CREATE TABLE qa_message (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES qa_conversation(id) ON DELETE CASCADE,
    role VARCHAR(16) NOT NULL,
    status VARCHAR(16) NOT NULL,
    content TEXT,
    reply_to_id INTEGER,
    agent_name VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_qa_message_scope UNIQUE (conversation_id, id),
    CONSTRAINT fk_qa_question FOREIGN KEY (conversation_id, reply_to_id)
        REFERENCES qa_message(conversation_id, id) ON DELETE CASCADE,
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
CREATE INDEX ix_qa_history ON qa_message (conversation_id, created_at, id);
CREATE UNIQUE INDEX uq_qa_pending ON qa_message (conversation_id) WHERE status = 'pending';

COMMENT ON TABLE qa_conversation IS '智能问数会话';
COMMENT ON COLUMN qa_conversation.id IS '会话主键';
COMMENT ON COLUMN qa_conversation.user_id IS '登录中间件验证的用户标识';
COMMENT ON COLUMN qa_conversation.title IS '首问自动命名或用户修改的会话名称';
COMMENT ON COLUMN qa_conversation.created_at IS '首问创建时间';
COMMENT ON COLUMN qa_conversation.updated_at IS '会话最近变动时间';
COMMENT ON TABLE qa_message IS '智能问数消息，每次问答两行，重试更新原回复';
COMMENT ON COLUMN qa_message.id IS '消息主键';
COMMENT ON COLUMN qa_message.conversation_id IS '所属会话，删除会话级联删除所有消息';
COMMENT ON COLUMN qa_message.role IS 'user 提问，assistant 回复';
COMMENT ON COLUMN qa_message.status IS 'pending 生成中，completed 已完成，failed 可重试';
COMMENT ON COLUMN qa_message.content IS '纯文本正文，生成中或失败时为空';
COMMENT ON COLUMN qa_message.reply_to_id IS '回复所对应的同会话问题 ID';
COMMENT ON COLUMN qa_message.agent_name IS '生成回复的 LangGraph 节点名称';
COMMENT ON COLUMN qa_message.created_at IS '插入时间，重试不变';
COMMENT ON COLUMN qa_message.updated_at IS '最近状态变化时间，区分同一回复的不同尝试';

-- 代码仓库与知识笔记来源映射。依赖已有 knowledge_note 表，可重复执行。
CREATE TABLE IF NOT EXISTS code_repo (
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
CREATE TABLE IF NOT EXISTS code_repo_note (
    note_id INTEGER PRIMARY KEY REFERENCES knowledge_note(id) ON DELETE CASCADE,
    repo_id BIGINT NOT NULL REFERENCES code_repo(id) ON DELETE CASCADE,
    file_path VARCHAR(2048) NOT NULL,
    CONSTRAINT uq_code_repo_note_path UNIQUE(repo_id, file_path)
);
CREATE INDEX IF NOT EXISTS ix_code_repo_note_repo ON code_repo_note(repo_id);
COMMENT ON TABLE code_repo IS '代码仓库知识库登记信息';
COMMENT ON COLUMN code_repo.id IS '仓库主键';
COMMENT ON COLUMN code_repo.repo_url IS '规范化的HTTP或HTTPS仓库地址，全局唯一';
COMMENT ON COLUMN code_repo.project_desc IS '项目描述';
COMMENT ON COLUMN code_repo.default_branch IS '同步分支，默认main';
COMMENT ON COLUMN code_repo.sync_status IS '同步状态：WAITING待同步、SYNCING同步中、SUCCESS成功、FAILED失败';
COMMENT ON COLUMN code_repo.fail_reason IS '失败原因，不保存仓库凭据或原始命令输出';
COMMENT ON COLUMN code_repo.last_sync_time IS '最近同步成功时间，UTC';
COMMENT ON COLUMN code_repo.created_time IS '登记时间，UTC';
COMMENT ON COLUMN code_repo.updated_time IS '最近修改时间，UTC';
COMMENT ON TABLE code_repo_note IS '仓库与知识笔记来源映射，用于重同步替换及删除清理';
COMMENT ON COLUMN code_repo_note.note_id IS '知识笔记主键';
COMMENT ON COLUMN code_repo_note.repo_id IS '来源仓库主键';
COMMENT ON COLUMN code_repo_note.file_path IS '源码相对路径，空串表示仓库元数据条目';

-- REQ-000011：任务配置和定时策略；可重复执行，不修改已有业务表。
CREATE TABLE IF NOT EXISTS task_config (
	id BIGSERIAL NOT NULL, 
	task_name VARCHAR(64) NOT NULL, 
	task_type VARCHAR(16) NOT NULL, 
	datasource_url VARCHAR(512), 
	sql_text TEXT, 
	fetch_url VARCHAR(512), 
	http_method VARCHAR(8) DEFAULT 'GET' NOT NULL, 
	description VARCHAR(512), 
	status SMALLINT DEFAULT '1' NOT NULL, 
	create_time TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL, 
	update_time TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uk_task_name UNIQUE (task_name), 
	CONSTRAINT ck_task_config_type CHECK (task_type IN ('SQL','FETCH')), 
	CONSTRAINT ck_task_config_status CHECK (status IN (0,1))
);
COMMENT ON TABLE task_config IS 'SQL执行与HTTP数据抓取任务配置';
COMMENT ON COLUMN task_config.id IS '任务主键';
COMMENT ON COLUMN task_config.task_name IS '任务名称，全局唯一';
COMMENT ON COLUMN task_config.task_type IS '任务类型：SQL或FETCH';
COMMENT ON COLUMN task_config.datasource_url IS 'PostgreSQL连接串，仅SQL任务使用，不记录到错误信息';
COMMENT ON COLUMN task_config.sql_text IS '单条SELECT查询，仅SQL任务使用';
COMMENT ON COLUMN task_config.fetch_url IS 'HTTP或HTTPS抓取地址，仅FETCH任务使用';
COMMENT ON COLUMN task_config.http_method IS '请求方式，当前只支持GET';
COMMENT ON COLUMN task_config.description IS '任务描述';
COMMENT ON COLUMN task_config.status IS '任务开关：1启用、0停用';
COMMENT ON COLUMN task_config.create_time IS '创建时间，UTC';
COMMENT ON COLUMN task_config.update_time IS '修改时间，UTC';
CREATE TABLE IF NOT EXISTS cron_job (
	id BIGSERIAL NOT NULL, 
	job_name VARCHAR(64) NOT NULL, 
	task_id BIGINT NOT NULL, 
	cron_expr VARCHAR(64) NOT NULL, 
	status SMALLINT DEFAULT '0' NOT NULL, 
	last_exec_time TIMESTAMP WITHOUT TIME ZONE, 
	last_exec_status VARCHAR(16), 
	last_error VARCHAR(1024), 
	create_time TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL, 
	update_time TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_cron_job_status CHECK (status IN (0,1)), 
	CONSTRAINT ck_cron_job_exec_status CHECK (last_exec_status IS NULL OR last_exec_status IN ('SUCCESS','FAIL','SKIP')), 
	FOREIGN KEY(task_id) REFERENCES task_config (id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_task_id ON cron_job (task_id);
COMMENT ON TABLE cron_job IS '六段cron定时策略及最近一次触发结果';
COMMENT ON COLUMN cron_job.id IS '定时策略主键';
COMMENT ON COLUMN cron_job.job_name IS '定时策略名称';
COMMENT ON COLUMN cron_job.task_id IS '关联任务主键，禁止删除被引用任务';
COMMENT ON COLUMN cron_job.cron_expr IS '秒、分、时、日、月、周六段cron表达式';
COMMENT ON COLUMN cron_job.status IS '策略开关：1启用、0停用，默认停用';
COMMENT ON COLUMN cron_job.last_exec_time IS '最近触发时间，UTC';
COMMENT ON COLUMN cron_job.last_exec_status IS '最近执行结果：SUCCESS成功、FAIL失败、SKIP重入跳过';
COMMENT ON COLUMN cron_job.last_error IS '最近错误或跳过原因，最多1000字符，不记录凭据';
COMMENT ON COLUMN cron_job.create_time IS '创建时间，UTC';
COMMENT ON COLUMN cron_job.update_time IS '修改时间，UTC';

COMMIT;
