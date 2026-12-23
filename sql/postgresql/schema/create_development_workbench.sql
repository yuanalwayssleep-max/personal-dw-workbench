-- 由工作台部署事务在 public 或隔离测试 schema 内执行。
CREATE TABLE IF NOT EXISTS t_dev_task (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, body JSON NOT NULL,
    dev_server_id BIGINT, dev_server_name VARCHAR(128)
);
ALTER TABLE t_dev_task ADD COLUMN IF NOT EXISTS task_name TEXT,
    ADD COLUMN IF NOT EXISTS project_id TEXT, ADD COLUMN IF NOT EXISTS status TEXT,
    ADD COLUMN IF NOT EXISTS revision BIGINT;
CREATE INDEX IF NOT EXISTS ix_dev_task_owner ON t_dev_task(owner);
CREATE INDEX IF NOT EXISTS ix_dev_task_project_status ON t_dev_task(project_id,status);

CREATE TABLE IF NOT EXISTS t_dev_task_node (
    task_id TEXT NOT NULL REFERENCES t_dev_task(id) ON DELETE CASCADE,
    node_code TEXT NOT NULL, parent_code TEXT, sort_no INTEGER NOT NULL CHECK (sort_no > 0),
    node_name TEXT NOT NULL, status TEXT NOT NULL, attributes JSONB NOT NULL,
    PRIMARY KEY (task_id,node_code),
    FOREIGN KEY (task_id,parent_code) REFERENCES t_dev_task_node(task_id,node_code) ON DELETE CASCADE,
    UNIQUE NULLS NOT DISTINCT (task_id,parent_code,sort_no) DEFERRABLE INITIALLY DEFERRED,
    CHECK (parent_code IS DISTINCT FROM node_code)
);
CREATE TABLE IF NOT EXISTS t_dev_task_node_run (
    task_id TEXT NOT NULL, node_code TEXT NOT NULL, attempt_no INTEGER NOT NULL CHECK (attempt_no > 0),
    status TEXT NOT NULL, payload JSONB NOT NULL,
    PRIMARY KEY (task_id,node_code,attempt_no),
    FOREIGN KEY (task_id,node_code) REFERENCES t_dev_task_node(task_id,node_code) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_dev_node_attempt_status ON t_dev_task_node_run(node_code,status);

CREATE TABLE IF NOT EXISTS t_dev_task_message (
    id BIGSERIAL PRIMARY KEY, requirement_id TEXT NOT NULL REFERENCES t_dev_task(id),
    role TEXT NOT NULL CHECK(role IN ('user','assistant','system')),
    content TEXT NOT NULL, create_time TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_requirement_message_time
    ON t_dev_task_message(requirement_id,create_time,id);
CREATE TABLE IF NOT EXISTS t_dev_task_file (
    id BIGSERIAL PRIMARY KEY, requirement_id TEXT REFERENCES t_dev_task(id),
    source_node_id TEXT, file_path TEXT NOT NULL, create_time TEXT NOT NULL,
    digest TEXT NOT NULL, content BYTEA NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_requirement_file_path
    ON t_dev_task_file(requirement_id,file_path,id);

CREATE TABLE IF NOT EXISTS t_dev_sub_stage (
    id BIGSERIAL PRIMARY KEY, task_id TEXT NOT NULL REFERENCES t_dev_task(id) ON DELETE CASCADE,
    parent_node_code TEXT NOT NULL CHECK(parent_node_code='development'),
    node_code TEXT NOT NULL, name TEXT NOT NULL, sort_no INTEGER NOT NULL CHECK(sort_no BETWEEN 1 AND 5),
    output_hint TEXT NOT NULL, prompt_text TEXT NOT NULL,
    status INTEGER NOT NULL DEFAULT 0 CHECK(status IN (0,1,2)),
    current_version_no INTEGER NOT NULL DEFAULT 0 CHECK(current_version_no >= 0),
    create_time TEXT NOT NULL, update_time TEXT NOT NULL,
    UNIQUE(task_id, node_code), UNIQUE(task_id, parent_node_code, sort_no)
);
CREATE TABLE IF NOT EXISTS t_dev_sub_stage_version (
    id BIGSERIAL PRIMARY KEY, task_id TEXT NOT NULL, node_code TEXT NOT NULL,
    version_no INTEGER NOT NULL CHECK(version_no > 0), content TEXT NOT NULL, create_time TEXT NOT NULL,
    FOREIGN KEY(task_id,node_code) REFERENCES t_dev_sub_stage(task_id,node_code) ON DELETE CASCADE,
    UNIQUE(task_id,node_code,version_no)
);
CREATE TABLE IF NOT EXISTS t_dev_sub_stage_generation_log (
    id BIGSERIAL PRIMARY KEY, task_id TEXT NOT NULL, node_code TEXT NOT NULL,
    input_summary TEXT NOT NULL CHECK(length(input_summary) <= 1000), output_content TEXT,
    call_status INTEGER NOT NULL CHECK(call_status IN (0,1)), cost_ms INTEGER NOT NULL,
    create_time TEXT NOT NULL,
    FOREIGN KEY(task_id,node_code) REFERENCES t_dev_sub_stage(task_id,node_code) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_dev_sub_stage_node_time
    ON t_dev_sub_stage_generation_log(task_id,node_code,create_time);

CREATE TABLE IF NOT EXISTS t_dev_flow_run (
    id BIGSERIAL PRIMARY KEY, req_id TEXT NOT NULL REFERENCES t_dev_task(id), tech_doc_id TEXT NOT NULL,
    project_id TEXT NOT NULL, repo_url TEXT NOT NULL, branch TEXT NOT NULL,
    task_type TEXT NOT NULL CHECK(task_type IN ('DEV_PREPARE','CODING','SELF_CHECK')),
    status TEXT NOT NULL CHECK(status IN ('PENDING','RUNNING','SUCCESS','FAILED','TIMEOUT')),
    workspace_path TEXT NOT NULL, commit_id TEXT, steps_json TEXT NOT NULL, config_json TEXT,
    diff_summary_json TEXT, diff_file TEXT, diff_content BYTEA, self_check_json TEXT, log_file TEXT,
    fail_step TEXT, fail_reason TEXT, start_time TEXT, end_time TEXT,
    created_by TEXT NOT NULL, create_time TEXT NOT NULL, update_time TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_req_type_time ON t_dev_flow_run(req_id,task_type,id);
CREATE UNIQUE INDEX IF NOT EXISTS uk_dev_flow_running ON t_dev_flow_run(req_id)
    WHERE status IN ('PENDING','RUNNING');

CREATE TABLE IF NOT EXISTS t_dev_task_node_log (
    id BIGSERIAL PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES t_dev_task(id) ON DELETE CASCADE,
    node_code TEXT NOT NULL, attempt_no INTEGER NOT NULL,
    event_time TEXT NOT NULL, kind TEXT NOT NULL, content TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_task_log_attempt ON t_dev_task_node_log(task_id,node_code,attempt_no,id);
CREATE TABLE IF NOT EXISTS t_dev_flow_log (
    flow_id BIGINT NOT NULL REFERENCES t_dev_flow_run(id) ON DELETE CASCADE,
    byte_offset BIGINT NOT NULL, content BYTEA NOT NULL, PRIMARY KEY(flow_id,byte_offset)
);
CREATE TABLE IF NOT EXISTS t_dev_migration_history (
    version TEXT PRIMARY KEY, completed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 工作台表和字段说明
COMMENT ON TABLE t_dev_flow_log IS '开发子流程输出分块';
COMMENT ON COLUMN t_dev_flow_log.byte_offset IS '日志字节偏移';
COMMENT ON COLUMN t_dev_flow_log.content IS '脱敏日志分块';
COMMENT ON COLUMN t_dev_flow_log.flow_id IS '开发子流程执行编号';
COMMENT ON TABLE t_dev_flow_run IS '代码开发子流程的独立执行记录';
COMMENT ON COLUMN t_dev_flow_run.branch IS '仓库分支';
COMMENT ON COLUMN t_dev_flow_run.commit_id IS 'Git 提交标识';
COMMENT ON COLUMN t_dev_flow_run.config_json IS '脱敏配置快照';
COMMENT ON COLUMN t_dev_flow_run.create_time IS '业务创建时间，UTC';
COMMENT ON COLUMN t_dev_flow_run.diff_content IS '差异文件二进制内容';
COMMENT ON COLUMN t_dev_flow_run.diff_file IS '历史差异文件路径';
COMMENT ON COLUMN t_dev_flow_run.diff_summary_json IS '文件差异摘要';
COMMENT ON COLUMN t_dev_flow_run.end_time IS '执行结束时间，UTC';
COMMENT ON COLUMN t_dev_flow_run.fail_reason IS '失败原因';
COMMENT ON COLUMN t_dev_flow_run.fail_step IS '失败步骤';
COMMENT ON COLUMN t_dev_flow_run.id IS '记录主键';
COMMENT ON COLUMN t_dev_flow_run.log_file IS '历史日志文件路径';
COMMENT ON COLUMN t_dev_flow_run.project_id IS '项目编号';
COMMENT ON COLUMN t_dev_flow_run.repo_url IS '代码仓库地址快照';
COMMENT ON COLUMN t_dev_flow_run.req_id IS '所属开发任务编号';
COMMENT ON COLUMN t_dev_flow_run.self_check_json IS '自测结果快照';
COMMENT ON COLUMN t_dev_flow_run.start_time IS '执行开始时间，UTC';
COMMENT ON COLUMN t_dev_flow_run.status IS '当前状态';
COMMENT ON COLUMN t_dev_flow_run.steps_json IS '步骤执行结果快照';
COMMENT ON COLUMN t_dev_flow_run.task_type IS '开发子流程编码';
COMMENT ON COLUMN t_dev_flow_run.tech_doc_id IS '执行所依据的技术方案版本';
COMMENT ON COLUMN t_dev_flow_run.update_time IS '业务更新时间，UTC';
COMMENT ON COLUMN t_dev_flow_run.workspace_path IS '工作目录快照';
COMMENT ON TABLE t_dev_task_node_run IS '节点单次执行的状态与交付快照';
COMMENT ON COLUMN t_dev_task_node_run.attempt_no IS '节点内从一开始的执行轮次';
COMMENT ON COLUMN t_dev_task_node_run.node_code IS '节点编码';
COMMENT ON COLUMN t_dev_task_node_run.payload IS '本轮输入输出、时间及证据快照';
COMMENT ON COLUMN t_dev_task_node_run.status IS '当前状态';
COMMENT ON COLUMN t_dev_task_node_run.task_id IS '所属任务编号';
COMMENT ON TABLE t_dev_sub_stage IS '任务下的开发文档子阶段';
COMMENT ON COLUMN t_dev_sub_stage.create_time IS '业务创建时间，UTC';
COMMENT ON COLUMN t_dev_sub_stage.current_version_no IS '当前版本号';
COMMENT ON COLUMN t_dev_sub_stage.id IS '记录主键';
COMMENT ON COLUMN t_dev_sub_stage.name IS '开发子阶段名称';
COMMENT ON COLUMN t_dev_sub_stage.node_code IS '节点编码';
COMMENT ON COLUMN t_dev_sub_stage.output_hint IS '产出要求';
COMMENT ON COLUMN t_dev_sub_stage.parent_node_code IS '父阶段编码';
COMMENT ON COLUMN t_dev_sub_stage.prompt_text IS '提示词快照';
COMMENT ON COLUMN t_dev_sub_stage.sort_no IS '同级展示顺序';
COMMENT ON COLUMN t_dev_sub_stage.status IS '当前状态';
COMMENT ON COLUMN t_dev_sub_stage.task_id IS '所属任务编号';
COMMENT ON COLUMN t_dev_sub_stage.update_time IS '业务更新时间，UTC';
COMMENT ON TABLE t_dev_sub_stage_generation_log IS '开发子阶段生成调用记录';
COMMENT ON COLUMN t_dev_sub_stage_generation_log.call_status IS '调用结果，1 成功，0 失败';
COMMENT ON COLUMN t_dev_sub_stage_generation_log.cost_ms IS '执行耗时，毫秒';
COMMENT ON COLUMN t_dev_sub_stage_generation_log.create_time IS '业务创建时间，UTC';
COMMENT ON COLUMN t_dev_sub_stage_generation_log.id IS '记录主键';
COMMENT ON COLUMN t_dev_sub_stage_generation_log.input_summary IS '输入摘要';
COMMENT ON COLUMN t_dev_sub_stage_generation_log.node_code IS '节点编码';
COMMENT ON COLUMN t_dev_sub_stage_generation_log.output_content IS '模型输出内容';
COMMENT ON COLUMN t_dev_sub_stage_generation_log.task_id IS '所属任务编号';
COMMENT ON TABLE t_dev_sub_stage_version IS '开发子阶段提交版本';
COMMENT ON COLUMN t_dev_sub_stage_version.content IS '记录正文';
COMMENT ON COLUMN t_dev_sub_stage_version.create_time IS '业务创建时间，UTC';
COMMENT ON COLUMN t_dev_sub_stage_version.id IS '记录主键';
COMMENT ON COLUMN t_dev_sub_stage_version.node_code IS '节点编码';
COMMENT ON COLUMN t_dev_sub_stage_version.task_id IS '所属任务编号';
COMMENT ON COLUMN t_dev_sub_stage_version.version_no IS '提交版本号';
COMMENT ON TABLE t_dev_task IS '开发任务及当前流程状态';
COMMENT ON COLUMN t_dev_task.body IS '任务输入及配置快照，节点和执行轮次独立存储';
COMMENT ON COLUMN t_dev_task.dev_server_id IS '开发服务器编号';
COMMENT ON COLUMN t_dev_task.dev_server_name IS '开发服务器名称快照';
COMMENT ON COLUMN t_dev_task.id IS '记录主键';
COMMENT ON COLUMN t_dev_task.owner IS '任务所属用户编号';
COMMENT ON COLUMN t_dev_task.project_id IS '项目编号';
COMMENT ON COLUMN t_dev_task.revision IS '乐观锁版本';
COMMENT ON COLUMN t_dev_task.status IS '当前状态';
COMMENT ON COLUMN t_dev_task.task_name IS '任务名称';
COMMENT ON TABLE t_dev_task_node_log IS '工作台节点逐轮事件日志';
COMMENT ON COLUMN t_dev_task_node_log.attempt_no IS '节点内从一开始的执行轮次';
COMMENT ON COLUMN t_dev_task_node_log.content IS '记录正文';
COMMENT ON COLUMN t_dev_task_node_log.event_time IS '事件发生时间，UTC';
COMMENT ON COLUMN t_dev_task_node_log.id IS '记录主键';
COMMENT ON COLUMN t_dev_task_node_log.kind IS '事件类型';
COMMENT ON COLUMN t_dev_task_node_log.node_code IS '节点编码';
COMMENT ON COLUMN t_dev_task_node_log.task_id IS '所属任务编号';
COMMENT ON TABLE t_dev_task_node IS '开发任务的阶段和子节点';
COMMENT ON COLUMN t_dev_task_node.attributes IS '节点专用配置和执行摘要';
COMMENT ON COLUMN t_dev_task_node.node_code IS '节点编码';
COMMENT ON COLUMN t_dev_task_node.node_name IS '节点名称快照';
COMMENT ON COLUMN t_dev_task_node.parent_code IS '父节点编码，阶段为空';
COMMENT ON COLUMN t_dev_task_node.sort_no IS '同级展示顺序';
COMMENT ON COLUMN t_dev_task_node.status IS '节点状态';
COMMENT ON COLUMN t_dev_task_node.task_id IS '所属任务编号';
COMMENT ON TABLE t_dev_migration_history IS '工作台数据迁移版本';
COMMENT ON COLUMN t_dev_migration_history.completed_at IS '迁移完成时间';
COMMENT ON COLUMN t_dev_migration_history.version IS '迁移版本标识';
COMMENT ON TABLE t_dev_task_file IS '开发任务文件版本快照';
COMMENT ON COLUMN t_dev_task_file.content IS '文件原始内容';
COMMENT ON COLUMN t_dev_task_file.create_time IS '业务创建时间，UTC';
COMMENT ON COLUMN t_dev_task_file.digest IS '文件内容摘要';
COMMENT ON COLUMN t_dev_task_file.file_path IS '相对文件路径';
COMMENT ON COLUMN t_dev_task_file.id IS '记录主键';
COMMENT ON COLUMN t_dev_task_file.requirement_id IS '所属开发任务编号';
COMMENT ON COLUMN t_dev_task_file.source_node_id IS '产出节点编码';
COMMENT ON TABLE t_dev_task_message IS '开发任务对话消息';
COMMENT ON COLUMN t_dev_task_message.content IS '记录正文';
COMMENT ON COLUMN t_dev_task_message.create_time IS '业务创建时间，UTC';
COMMENT ON COLUMN t_dev_task_message.id IS '记录主键';
COMMENT ON COLUMN t_dev_task_message.requirement_id IS '所属开发任务编号';
COMMENT ON COLUMN t_dev_task_message.role IS '消息角色';
