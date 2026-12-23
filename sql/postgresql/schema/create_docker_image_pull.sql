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
