-- 三节点需求文档流程增量表结构；表已存在时不要重复执行。
-- 应用启动也会通过ORM补建这些表。无需清空或重建现有业务表。
BEGIN;
SET LOCAL search_path TO public;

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

COMMIT;
