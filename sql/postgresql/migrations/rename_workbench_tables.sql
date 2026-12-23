-- 开发工作台表。在相应 schema 的初始化事务内、建表之前执行。
-- 按 OID 原地改名，不复制记录，不改变外键、索引和序列的名称及归属。
DO $table_names$
DECLARE
    pair record;
    ns name := current_schema();
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('business-table-names:' || ns, 0));
    FOR pair IN SELECT * FROM (VALUES
        ('dev_flow_execution_log', 't_dev_flow_log'),
        ('dev_flow_run', 't_dev_flow_run'),
        ('dev_node_attempt', 't_dev_task_node_run'),
        ('dev_sub_stage', 't_dev_sub_stage'),
        ('dev_sub_stage_gen_log', 't_dev_sub_stage_generation_log'),
        ('dev_sub_stage_version', 't_dev_sub_stage_version'),
        ('dev_task', 't_dev_task'),
        ('dev_task_execution_log', 't_dev_task_node_log'),
        ('dev_task_node', 't_dev_task_node'),
        ('migration_history', 't_dev_migration_history'),
        ('requirement_file', 't_dev_task_file'),
        ('requirement_message', 't_dev_task_message')
    ) AS mapping(old_name, new_name)
    LOOP
        IF EXISTS (SELECT FROM pg_class WHERE relnamespace=ns::regnamespace
                   AND relname=pair.old_name AND relkind IN ('r','p')) THEN
            IF EXISTS (SELECT FROM pg_class WHERE relnamespace=ns::regnamespace AND relname=pair.new_name) THEN
                RAISE EXCEPTION USING MESSAGE='新旧表名冲突，停止迁移: ' || ns || '.' || pair.old_name || ' / ' || pair.new_name;
            END IF;
            EXECUTE 'ALTER TABLE ' || quote_ident(ns) || '.' || quote_ident(pair.old_name)
                    || ' RENAME TO ' || quote_ident(pair.new_name);
        END IF;
    END LOOP;
END $table_names$;

-- 原地改名，保留数据、外键和序列。新旧表并存时拒绝猜测数据来源。
DO $rename$
BEGIN
    IF EXISTS (SELECT FROM pg_class WHERE relnamespace=current_schema()::regnamespace AND relname='tasks') THEN
        ALTER TABLE tasks RENAME TO t_dev_task;
        ALTER INDEX IF EXISTS ix_tasks_owner RENAME TO ix_dev_task_owner;
    END IF;
    IF EXISTS (SELECT FROM pg_class WHERE relnamespace=current_schema()::regnamespace AND relname='t_requirement_message') THEN
        ALTER TABLE t_requirement_message RENAME TO t_dev_task_message;
    END IF;
    IF EXISTS (SELECT FROM pg_class WHERE relnamespace=current_schema()::regnamespace AND relname='dw_dev_flow_task') THEN
        ALTER TABLE dw_dev_flow_task RENAME TO t_dev_flow_run;
    END IF;
END $rename$;
