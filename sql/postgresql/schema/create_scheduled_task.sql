-- REQ-000011：任务配置和定时策略；可重复执行，不修改已有业务表。
BEGIN;
CREATE TABLE IF NOT EXISTS t_job_task_config (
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
COMMENT ON TABLE t_job_task_config IS 'SQL执行与HTTP数据抓取任务配置';
COMMENT ON COLUMN t_job_task_config.id IS '任务主键';
COMMENT ON COLUMN t_job_task_config.task_name IS '任务名称，全局唯一';
COMMENT ON COLUMN t_job_task_config.task_type IS '任务类型：SQL或FETCH';
COMMENT ON COLUMN t_job_task_config.datasource_url IS 'PostgreSQL连接串，仅SQL任务使用，不记录到错误信息';
COMMENT ON COLUMN t_job_task_config.sql_text IS '单条SELECT查询，仅SQL任务使用';
COMMENT ON COLUMN t_job_task_config.fetch_url IS 'HTTP或HTTPS抓取地址，仅FETCH任务使用';
COMMENT ON COLUMN t_job_task_config.http_method IS '请求方式，当前只支持GET';
COMMENT ON COLUMN t_job_task_config.description IS '任务描述';
COMMENT ON COLUMN t_job_task_config.status IS '任务开关：1启用、0停用';
COMMENT ON COLUMN t_job_task_config.create_time IS '创建时间，UTC';
COMMENT ON COLUMN t_job_task_config.update_time IS '修改时间，UTC';
CREATE TABLE IF NOT EXISTS t_job_schedule (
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
	FOREIGN KEY(task_id) REFERENCES t_job_task_config (id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_task_id ON t_job_schedule (task_id);
COMMENT ON TABLE t_job_schedule IS '六段cron定时策略及最近一次触发结果';
COMMENT ON COLUMN t_job_schedule.id IS '定时策略主键';
COMMENT ON COLUMN t_job_schedule.job_name IS '定时策略名称';
COMMENT ON COLUMN t_job_schedule.task_id IS '关联任务主键，禁止删除被引用任务';
COMMENT ON COLUMN t_job_schedule.cron_expr IS '秒、分、时、日、月、周六段cron表达式';
COMMENT ON COLUMN t_job_schedule.status IS '策略开关：1启用、0停用，默认停用';
COMMENT ON COLUMN t_job_schedule.last_exec_time IS '最近触发时间，UTC';
COMMENT ON COLUMN t_job_schedule.last_exec_status IS '最近执行结果：SUCCESS成功、FAIL失败、SKIP重入跳过';
COMMENT ON COLUMN t_job_schedule.last_error IS '最近错误或跳过原因，最多1000字符，不记录凭据';
COMMENT ON COLUMN t_job_schedule.create_time IS '创建时间，UTC';
COMMENT ON COLUMN t_job_schedule.update_time IS '修改时间，UTC';
-- 兼容开发期间已经由ORM创建、但尚未带数据库时间默认值的新表。
ALTER TABLE t_job_task_config ALTER COLUMN create_time SET DEFAULT (now() AT TIME ZONE 'UTC');
ALTER TABLE t_job_task_config ALTER COLUMN update_time SET DEFAULT (now() AT TIME ZONE 'UTC');
ALTER TABLE t_job_schedule ALTER COLUMN create_time SET DEFAULT (now() AT TIME ZONE 'UTC');
ALTER TABLE t_job_schedule ALTER COLUMN update_time SET DEFAULT (now() AT TIME ZONE 'UTC');
COMMIT;
