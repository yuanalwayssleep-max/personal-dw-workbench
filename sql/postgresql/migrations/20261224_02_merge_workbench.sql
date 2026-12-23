-- 在主库版本事务内执行。自定义测试 schema 不能触碰同库正式数据。
DO $merge$
DECLARE
    tbl text;
    targets constant text[] := ARRAY[
        't_dev_task','t_dev_task_node','t_dev_task_node_run','t_dev_task_node_log',
        't_dev_task_message','t_dev_task_file','t_dev_flow_run','t_dev_flow_log',
        't_dev_sub_stage','t_dev_sub_stage_version','t_dev_sub_stage_generation_log',
        't_dev_migration_history'
    ];
BEGIN
    IF current_schema() <> 'public' OR to_regnamespace('workbench') IS NULL THEN
        RETURN;
    END IF;
    IF NOT pg_try_advisory_xact_lock(hashtextextended('development:workbench',0)) THEN
        RAISE EXCEPTION '工作台正在使用，请先停止后端再迁移';
    END IF;
    IF to_regprocedure('public.stamp_row_audit()') IS NULL OR NOT EXISTS (
        SELECT FROM pg_proc w JOIN pg_proc p ON p.prosrc=w.prosrc
        WHERE w.oid=to_regprocedure('workbench.stamp_row_audit()')
          AND p.oid=to_regprocedure('public.stamp_row_audit()')
    ) THEN
        RAISE EXCEPTION '工作台与主库审计函数缺失或不一致，请核对版本';
    END IF;
    FOREACH tbl IN ARRAY targets LOOP
        IF to_regclass(format('public.%I',tbl)) IS NOT NULL THEN
            RAISE EXCEPTION '目标表已存在，拒绝覆盖 public.%',tbl;
        END IF;
        EXECUTE format('LOCK TABLE workbench.%I IN ACCESS EXCLUSIVE MODE',tbl);
        IF NOT EXISTS (SELECT FROM pg_trigger
            WHERE tgrelid=to_regclass(format('workbench.%I',tbl)) AND tgname='trg_row_audit'
              AND tgfoid=to_regprocedure('workbench.stamp_row_audit()') AND tgenabled='O') THEN
            RAISE EXCEPTION '工作台审计触发器异常 %',tbl;
        END IF;
    END LOOP;
    IF EXISTS (SELECT FROM workbench.t_dev_task WHERE status='running')
       OR EXISTS (SELECT FROM workbench.t_dev_flow_run WHERE status='RUNNING') THEN
        RAISE EXCEPTION '存在未结束的工作台任务，请确认状态后再迁移';
    END IF;
    FOREACH tbl IN ARRAY targets LOOP
        -- 索引、约束和归属序列随表移动。保留表 OID，避免复制正文和日志。
        EXECUTE format('ALTER TABLE workbench.%I SET SCHEMA public',tbl);
        EXECUTE format('CREATE OR REPLACE TRIGGER trg_row_audit BEFORE INSERT OR UPDATE ON public.%I
                        FOR EACH ROW EXECUTE FUNCTION public.stamp_row_audit()',tbl);
    END LOOP;
    DROP FUNCTION workbench.stamp_row_audit() RESTRICT;
    DROP SCHEMA workbench RESTRICT;
END $merge$;
