-- 智能问答代码任务。对外时间戳保留毫秒精度，审计时间由公共触发器维护。
CREATE TABLE IF NOT EXISTS t_agent_task (
    task_id text PRIMARY KEY, user_id text NOT NULL, task_name text NOT NULL,
    requirement text NOT NULL, repo_url text NOT NULL, branch text,
    sandbox_config jsonb NOT NULL, workspace_id text NOT NULL, reusable boolean NOT NULL DEFAULT false,
    workdir text NOT NULL DEFAULT '/workspace/repo', timeout_seconds integer NOT NULL,
    status text NOT NULL CHECK (status IN ('running','success','failed','timeout','cancelled')),
    summary text NOT NULL DEFAULT '', test_result jsonb NOT NULL, deploy_result jsonb NOT NULL,
    codex_version text, submitted_ms bigint NOT NULL, finished_at bigint,
    project_id text, project_name text, repo_id bigint, source text NOT NULL DEFAULT 'unknown',
    started_at bigint, run_id integer NOT NULL DEFAULT 1 CHECK (run_id > 0), actual_branch text,
    base_commit text, cleanup_pending boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS t_agent_task_run (
    task_id text NOT NULL REFERENCES t_agent_task(task_id), run_id integer NOT NULL,
    user_id text NOT NULL, idempotency_key text, fingerprint text,
    requirement_number text, requirement_versions jsonb NOT NULL DEFAULT '{}',
    historical boolean NOT NULL DEFAULT false, archived jsonb,
    has_snapshot boolean NOT NULL DEFAULT false, patch bytea, patch_error text,
    PRIMARY KEY(task_id, run_id), UNIQUE(user_id, idempotency_key)
);
CREATE TABLE IF NOT EXISTS t_agent_task_step (
    id text PRIMARY KEY, task_id text NOT NULL, run_id integer NOT NULL,
    seq integer NOT NULL, tool_name text NOT NULL, args_json jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('success','failed')),
    result_summary text NOT NULL, exit_code integer, submitted_ms bigint NOT NULL,
    finished_at bigint NOT NULL, truncated boolean NOT NULL DEFAULT false, full_output text,
    UNIQUE(task_id, seq), FOREIGN KEY(task_id,run_id) REFERENCES t_agent_task_run(task_id,run_id)
);
CREATE TABLE IF NOT EXISTS t_agent_task_file_change (
    id text PRIMARY KEY, task_id text NOT NULL, run_id integer NOT NULL,
    file_path text NOT NULL, change_type text NOT NULL, diff_text text NOT NULL,
    truncated boolean NOT NULL DEFAULT false, full_diff text,
    file_order bigint GENERATED ALWAYS AS IDENTITY,
    FOREIGN KEY(task_id,run_id) REFERENCES t_agent_task_run(task_id,run_id)
);
CREATE INDEX IF NOT EXISTS ix_agent_task_snapshot ON t_agent_task_file_change(task_id,run_id,file_order);
CREATE INDEX IF NOT EXISTS ix_agent_task_owner_project ON t_agent_task(user_id,project_id,COALESCE(started_at,submitted_ms) DESC,task_id DESC);
CREATE INDEX IF NOT EXISTS ix_agent_task_step_run ON t_agent_task_step(task_id,run_id);

COMMENT ON TABLE t_agent_task IS '智能问答代码任务';
COMMENT ON COLUMN t_agent_task.task_id IS '任务标识';
COMMENT ON COLUMN t_agent_task.user_id IS '提交人标识';
COMMENT ON COLUMN t_agent_task.task_name IS '任务名称';
COMMENT ON COLUMN t_agent_task.requirement IS '需求正文';
COMMENT ON COLUMN t_agent_task.repo_url IS '仓库地址';
COMMENT ON COLUMN t_agent_task.branch IS '指定分支';
COMMENT ON COLUMN t_agent_task.sandbox_config IS '沙箱配置快照';
COMMENT ON COLUMN t_agent_task.workspace_id IS '工作区标识';
COMMENT ON COLUMN t_agent_task.reusable IS '是否可续跑';
COMMENT ON COLUMN t_agent_task.workdir IS '工作目录';
COMMENT ON COLUMN t_agent_task.timeout_seconds IS '超时秒数';
COMMENT ON COLUMN t_agent_task.status IS '执行状态';
COMMENT ON COLUMN t_agent_task.summary IS '结果摘要';
COMMENT ON COLUMN t_agent_task.test_result IS '测试结果';
COMMENT ON COLUMN t_agent_task.deploy_result IS '部署结果';
COMMENT ON COLUMN t_agent_task.codex_version IS '历史执行器版本';
COMMENT ON COLUMN t_agent_task.submitted_ms IS '提交时间戳（毫秒）';
COMMENT ON COLUMN t_agent_task.finished_at IS '完成时间戳（毫秒）';
COMMENT ON COLUMN t_agent_task.project_id IS '历史项目标识';
COMMENT ON COLUMN t_agent_task.project_name IS '历史项目名称';
COMMENT ON COLUMN t_agent_task.repo_id IS '历史仓库编号';
COMMENT ON COLUMN t_agent_task.source IS '提交入口';
COMMENT ON COLUMN t_agent_task.started_at IS '开始时间戳（毫秒）';
COMMENT ON COLUMN t_agent_task.run_id IS '执行轮次';
COMMENT ON COLUMN t_agent_task.actual_branch IS '实际分支';
COMMENT ON COLUMN t_agent_task.base_commit IS '基准提交';
COMMENT ON COLUMN t_agent_task.cleanup_pending IS '是否待回收';

COMMENT ON TABLE t_agent_task_run IS '代码任务执行轮次';
COMMENT ON COLUMN t_agent_task_run.task_id IS '任务标识';
COMMENT ON COLUMN t_agent_task_run.run_id IS '执行轮次';
COMMENT ON COLUMN t_agent_task_run.user_id IS '提交人标识';
COMMENT ON COLUMN t_agent_task_run.idempotency_key IS '幂等键';
COMMENT ON COLUMN t_agent_task_run.fingerprint IS '请求指纹';
COMMENT ON COLUMN t_agent_task_run.requirement_number IS '历史需求编号';
COMMENT ON COLUMN t_agent_task_run.requirement_versions IS '历史需求版本';
COMMENT ON COLUMN t_agent_task_run.historical IS '是否为历史汇总';
COMMENT ON COLUMN t_agent_task_run.archived IS '历史轮次报告';
COMMENT ON COLUMN t_agent_task_run.has_snapshot IS '是否存在变更快照';
COMMENT ON COLUMN t_agent_task_run.patch IS '完整补丁';
COMMENT ON COLUMN t_agent_task_run.patch_error IS '补丁缺失原因';

COMMENT ON TABLE t_agent_task_step IS '代码任务工具步骤';
COMMENT ON COLUMN t_agent_task_step.id IS '记录标识';
COMMENT ON COLUMN t_agent_task_step.task_id IS '任务标识';
COMMENT ON COLUMN t_agent_task_step.run_id IS '执行轮次';
COMMENT ON COLUMN t_agent_task_step.seq IS '任务内步骤序号';
COMMENT ON COLUMN t_agent_task_step.tool_name IS '工具名称';
COMMENT ON COLUMN t_agent_task_step.args_json IS '工具参数';
COMMENT ON COLUMN t_agent_task_step.status IS '执行状态';
COMMENT ON COLUMN t_agent_task_step.result_summary IS '执行摘要';
COMMENT ON COLUMN t_agent_task_step.exit_code IS '退出码';
COMMENT ON COLUMN t_agent_task_step.submitted_ms IS '提交时间戳（毫秒）';
COMMENT ON COLUMN t_agent_task_step.finished_at IS '完成时间戳（毫秒）';
COMMENT ON COLUMN t_agent_task_step.truncated IS '是否截断';
COMMENT ON COLUMN t_agent_task_step.full_output IS '完整输出';

COMMENT ON TABLE t_agent_task_file_change IS '代码任务变更快照';
COMMENT ON COLUMN t_agent_task_file_change.id IS '记录标识';
COMMENT ON COLUMN t_agent_task_file_change.task_id IS '任务标识';
COMMENT ON COLUMN t_agent_task_file_change.run_id IS '执行轮次';
COMMENT ON COLUMN t_agent_task_file_change.file_path IS '文件路径';
COMMENT ON COLUMN t_agent_task_file_change.change_type IS '变更类型';
COMMENT ON COLUMN t_agent_task_file_change.diff_text IS '差异预览';
COMMENT ON COLUMN t_agent_task_file_change.truncated IS '是否截断';
COMMENT ON COLUMN t_agent_task_file_change.full_diff IS '完整差异';
COMMENT ON COLUMN t_agent_task_file_change.file_order IS '文件排序序号';
