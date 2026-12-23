-- 仅正式业务 schema 的迁移可以操作同库 dw。存在额外对象或外部依赖时终止事务。
DO $retire_dw$
BEGIN
    IF current_schema() = 'public' AND to_regnamespace('dw') IS NOT NULL THEN
        DROP VIEW IF EXISTS dw.fact_flow_run, dw.fact_node_execution, dw.dim_requirement,
            dw.dim_node, dw.dim_stage, dw.dim_task, dw.dim_project, dw.dim_company RESTRICT;
        DROP SCHEMA dw RESTRICT;
    END IF;
END $retire_dw$;
