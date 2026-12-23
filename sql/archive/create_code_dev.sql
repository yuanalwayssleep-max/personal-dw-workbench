-- REQ-000013 增量建表；可重复执行，不修改既有仓库知识库或业务数据。

CREATE TABLE IF NOT EXISTS t_dev_code_task (
    id BIGSERIAL NOT NULL,
    task_name VARCHAR(128) NOT NULL,
    repo_url VARCHAR(512) NOT NULL,
    branch VARCHAR(128) NOT NULL,
    access_token TEXT,
    requirement_text TEXT NOT NULL,
    build_cmd VARCHAR(512) NOT NULL,
    test_cmd VARCHAR(512),
    status VARCHAR(16) DEFAULT 'pending' NOT NULL,
    stage VARCHAR(16),
    error_msg VARCHAR(1024),
    work_dir VARCHAR(512) NOT NULL,
    diff_path VARCHAR(512),
    build_exit_code INTEGER,
    test_exit_code INTEGER,
    build_cost_ms INTEGER,
    test_cost_ms INTEGER,
    cost_ms INTEGER,
    created_by VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL,
    started_at TIMESTAMP WITHOUT TIME ZONE,
    finished_at TIMESTAMP WITHOUT TIME ZONE,
    updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_code_dev_status CHECK (status IN ('pending','running','success','failed')),
    CONSTRAINT ck_code_dev_stage CHECK (stage IS NULL OR stage IN ('clone','generate','build','test'))
);

CREATE INDEX IF NOT EXISTS idx_code_dev_creator_create ON t_dev_code_task (created_by, created_at);

CREATE INDEX IF NOT EXISTS idx_code_dev_status_create ON t_dev_code_task (status, created_at);

CREATE TABLE IF NOT EXISTS t_dev_code_task_file (
    id BIGSERIAL NOT NULL,
    task_id BIGINT NOT NULL,
    file_path VARCHAR(512) NOT NULL,
    change_type VARCHAR(16) NOT NULL,
    diff_text TEXT NOT NULL,
    add_lines INTEGER DEFAULT '0' NOT NULL,
    del_lines INTEGER DEFAULT '0' NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_code_dev_file UNIQUE (task_id, file_path),
    CONSTRAINT ck_code_dev_file_type CHECK (change_type IN ('added','modified','deleted')),
    FOREIGN KEY(task_id) REFERENCES t_dev_code_task (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_code_dev_file_task ON t_dev_code_task_file (task_id);

COMMENT ON TABLE t_dev_code_task IS '手动提交的自动化代码开发任务，单执行器串行消费';
COMMENT ON COLUMN t_dev_code_task.id IS '任务主键';
COMMENT ON COLUMN t_dev_code_task.task_name IS '任务名称';
COMMENT ON COLUMN t_dev_code_task.repo_url IS '不含凭据的 GitHub HTTPS 地址';
COMMENT ON COLUMN t_dev_code_task.branch IS '克隆目标分支';
COMMENT ON COLUMN t_dev_code_task.access_token IS '表单凭据的 Fernet 密文，平台凭据或无凭据时为空';
COMMENT ON COLUMN t_dev_code_task.requirement_text IS '提交的需求文档正文';
COMMENT ON COLUMN t_dev_code_task.build_cmd IS '已确定的构建命令';
COMMENT ON COLUMN t_dev_code_task.test_cmd IS '可选测试命令，空值表示跳过';
COMMENT ON COLUMN t_dev_code_task.status IS '队列状态 pending、running、success 或 failed';
COMMENT ON COLUMN t_dev_code_task.stage IS '当前阶段或终态的最后阶段';
COMMENT ON COLUMN t_dev_code_task.error_msg IS '脱敏的失败摘要';
COMMENT ON COLUMN t_dev_code_task.work_dir IS '任务独立仓库目录';
COMMENT ON COLUMN t_dev_code_task.diff_path IS '最终补丁路径，无产物时为空';
COMMENT ON COLUMN t_dev_code_task.build_exit_code IS '构建退出码，未执行时为空';
COMMENT ON COLUMN t_dev_code_task.test_exit_code IS '测试退出码，未执行时为空';
COMMENT ON COLUMN t_dev_code_task.build_cost_ms IS '构建耗时，毫秒';
COMMENT ON COLUMN t_dev_code_task.test_cost_ms IS '测试耗时，毫秒';
COMMENT ON COLUMN t_dev_code_task.cost_ms IS '任务总耗时，毫秒';
COMMENT ON COLUMN t_dev_code_task.created_by IS '创建用户 ID';
COMMENT ON COLUMN t_dev_code_task.created_at IS '提交时间，UTC';
COMMENT ON COLUMN t_dev_code_task.started_at IS '本次执行开始时间，UTC';
COMMENT ON COLUMN t_dev_code_task.finished_at IS '本次执行结束时间，UTC';
COMMENT ON COLUMN t_dev_code_task.updated_at IS '最近状态更新时间，UTC';

COMMENT ON TABLE t_dev_code_task_file IS '任务最终补丁的逐文件差异，重试时替换';
COMMENT ON COLUMN t_dev_code_task_file.id IS '变更文件主键';
COMMENT ON COLUMN t_dev_code_task_file.task_id IS '所属开发任务 ID';
COMMENT ON COLUMN t_dev_code_task_file.file_path IS '仓库内相对路径';
COMMENT ON COLUMN t_dev_code_task_file.change_type IS '变更类型 added、modified 或 deleted';
COMMENT ON COLUMN t_dev_code_task_file.diff_text IS '单文件 unified diff';
COMMENT ON COLUMN t_dev_code_task_file.add_lines IS '新增行数';
COMMENT ON COLUMN t_dev_code_task_file.del_lines IS '删除行数';
