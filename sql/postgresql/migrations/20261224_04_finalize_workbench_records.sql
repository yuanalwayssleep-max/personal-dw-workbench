-- 部署事务已持有工作台锁。旧 PostgreSQL 任务拆分并回读核对后再建立约束。
SET CONSTRAINTS ALL IMMEDIATE;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM t_dev_migration_history WHERE version='task-records-v2') THEN
        ALTER TABLE t_dev_task ALTER COLUMN task_name SET NOT NULL,
            ALTER COLUMN revision SET NOT NULL, ALTER COLUMN status SET NOT NULL;
        INSERT INTO t_dev_migration_history(version) VALUES ('task-records-v2');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='t_dev_task_node_log'::regclass
                   AND conname='fk_execution_log_attempt') THEN
        ALTER TABLE t_dev_task_node_log ADD CONSTRAINT fk_execution_log_attempt
            FOREIGN KEY (task_id,node_code,attempt_no)
            REFERENCES t_dev_task_node_run(task_id,node_code,attempt_no);
    END IF;
END $$;
SET CONSTRAINTS ALL DEFERRED;
