-- 由版本迁移事务执行。只处理当前业务 schema，保留需求主表及全部 Agent 调用统计。
DO $retire$
DECLARE
    ns text := current_schema();
    tbl text;
BEGIN
    IF ns = 'public' AND to_regclass('public.t_req_requirement_event') IS NOT NULL THEN
        DROP VIEW IF EXISTS dw.fact_requirement_event;
    END IF;
    FOREACH tbl IN ARRAY ARRAY['checkpoint_writes','checkpoint_blobs','checkpoints'] LOOP
        IF to_regclass(format('%I.%I', ns, tbl)) IS NOT NULL THEN
            EXECUTE format('DELETE FROM %I.%I WHERE starts_with(thread_id, $1)', ns, tbl)
                USING 'requirement:';
        END IF;
    END LOOP;

    -- 同一 DROP 语句处理节点、版本之间的环形外键，其他依赖存在时整笔回滚。
    EXECUTE format('DROP TABLE IF EXISTS %1$I.t_req_review, %1$I.t_req_requirement_event,
                    %1$I.t_req_requirement_node, %1$I.t_req_output_version RESTRICT', ns);
END $retire$;

DELETE FROM t_agent_model_log l USING t_agent_model_call c, t_agent_run r
WHERE l.request_id = c.request_id AND c.run_id = r.run_id AND r.source_type = 'requirement';

DELETE FROM t_sys_role_permission WHERE permission IN
    ('requirement.read','requirement.create','requirement.update','requirement.delete');
DELETE FROM t_sys_permission WHERE code IN
    ('requirement.read','requirement.create','requirement.update','requirement.delete');
