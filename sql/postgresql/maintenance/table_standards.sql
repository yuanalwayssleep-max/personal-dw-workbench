-- 仅在当前 schema 处理清单内的业务表。框架表、第三方表不参与。
CREATE OR REPLACE FUNCTION stamp_row_audit() RETURNS trigger LANGUAGE plpgsql
SET timezone TO 'UTC' AS $audit$
DECLARE
    actor text := nullif(current_setting('app.actor_id', true), '');
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.created_at IS NULL THEN NEW.created_at := statement_timestamp(); END IF;
        IF NEW.created_by IS NULL THEN
            IF TG_TABLE_NAME='t_dev_task' THEN NEW.created_by := NEW.owner;
            ELSIF TG_TABLE_NAME='t_agent_prompt' THEN NEW.created_by := NEW.create_by;
            ELSIF TG_TABLE_NAME='t_env_server' THEN NEW.created_by := actor::bigint;
            ELSE NEW.created_by := coalesce(actor,'system');
            END IF;
        END IF;
        IF NEW.updated_at IS NULL THEN NEW.updated_at := NEW.created_at; END IF;
        IF NEW.updated_by IS NULL THEN NEW.updated_by := NEW.created_by; END IF;
    ELSE
        NEW.created_at := coalesce(OLD.created_at,NEW.created_at);
        NEW.created_by := coalesce(OLD.created_by,NEW.created_by);
        IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
            NEW.updated_at := statement_timestamp();
        END IF;
        IF TG_TABLE_NAME='t_env_server' THEN
            IF actor IS NOT NULL THEN NEW.updated_by := actor::bigint; END IF;
        ELSIF actor IS NOT NULL OR NEW.updated_by IS NOT DISTINCT FROM OLD.updated_by THEN
            NEW.updated_by := coalesce(actor,'system');
        END IF;
    END IF;
    RETURN NEW;
END $audit$;

DO $standards$
DECLARE
    target record;
    col record;
    business_tables text[] := ARRAY[
        't_sys_role','t_sys_permission','t_sys_role_permission','t_sys_user_role','t_llm_model_config',
        't_sys_schema_migration','t_sys_user_session','t_sys_user','t_kb_business_glossary',
        't_git_repo','t_git_repo_note_rel','t_org_company','t_job_schedule','t_env_image','t_env_image_layer',
        't_env_image_pull_item','t_env_image_pull_task','t_audit_entity_change_log','t_env_db_connection',
        't_kb_glossary_project_rel','t_audit_incident','t_audit_incident_evidence_rel','t_kb_note','t_kb_standard',
        't_dw_metric','t_dw_metric_project_rel','t_dw_model_code_logic','t_project_environment_rel',
        't_qa_conversation','t_qa_message','t_qa_attachment','t_sql_query_run','t_req_requirement',
        't_env_server','t_env_sandbox','t_env_sandbox_service','t_sql_asset','t_sql_asset_snapshot',
        't_agent_run','t_agent_model_call','t_agent_model_log','t_kb_standard_project_rel','t_agent_prompt','t_job_task_config','t_audit_incident_trace_step','t_dw_model',
        't_dw_model_project_rel','t_env_workspace','t_project_workspace'
    ];
    agent_tables text[] := ARRAY['t_agent_task','t_agent_task_run','t_agent_task_step','t_agent_task_file_change'];
    workbench_tables text[] := ARRAY[
        't_dev_task','t_dev_task_node','t_dev_task_node_run','t_dev_task_message','t_dev_task_file',
        't_dev_sub_stage','t_dev_sub_stage_version','t_dev_sub_stage_generation_log','t_dev_flow_run',
        't_dev_task_node_log','t_dev_flow_log','t_dev_migration_history'
    ];
BEGIN
    FOR target IN SELECT oid,relname FROM pg_class WHERE relnamespace=current_schema()::regnamespace
        AND relkind='r' AND relname=ANY(CASE WHEN current_setting('app.table_scope', true)='workbench'
            THEN workbench_tables WHEN current_setting('app.table_scope', true)='agent-tasks'
            THEN agent_tables ELSE business_tables END) ORDER BY relname
    LOOP
        IF NOT EXISTS (SELECT FROM pg_index WHERE indrelid=target.oid AND indisprimary AND indisvalid) THEN
            RAISE EXCEPTION '缺少有效主键索引，需确认业务唯一键后再迁移: %',target.relname;
        END IF;
        IF EXISTS (SELECT FROM pg_trigger WHERE tgrelid=target.oid AND tgname='trg_row_audit') THEN
            CONTINUE;
        END IF;
        -- 历史记录缺失的信息保留 NULL，不用本次升级时间冒充创建时间。
        EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS created_at timestamptz,
            ADD COLUMN IF NOT EXISTS updated_at timestamptz, ADD COLUMN IF NOT EXISTS created_by text,
            ADD COLUMN IF NOT EXISTS updated_by text',target.relname);
        IF target.relname IN ('t_agent_prompt','t_job_schedule','t_job_task_config') THEN
            EXECUTE format('UPDATE %I SET created_at=create_time AT TIME ZONE ''UTC'' WHERE created_at IS NULL',target.relname);
            EXECUTE format('UPDATE %I SET updated_at=update_time AT TIME ZONE ''UTC'' WHERE updated_at IS NULL',target.relname);
        END IF;
        IF target.relname='t_agent_prompt' THEN
            UPDATE t_agent_prompt SET created_by=create_by WHERE created_by IS NULL;
        ELSIF target.relname='t_git_repo' THEN
            UPDATE t_git_repo SET created_at=created_time AT TIME ZONE 'UTC', updated_at=updated_time AT TIME ZONE 'UTC'
                WHERE created_at IS NULL AND updated_at IS NULL;
        ELSIF target.relname='t_dev_task' THEN
            UPDATE t_dev_task SET created_by=owner WHERE created_by IS NULL;
        END IF;
        FOR col IN SELECT * FROM (VALUES ('created_at','记录创建时间'),('updated_at','记录最近修改时间'),
            ('created_by','创建人标识，system 表示系统任务'),('updated_by','最近修改人标识，system 表示系统任务')
        ) AS notes(field,description)
        LOOP
            IF EXISTS (SELECT FROM pg_attribute WHERE attrelid=target.oid AND attname=col.field
                       AND col_description(attrelid,attnum) IS NULL) THEN
                EXECUTE format('COMMENT ON COLUMN %I.%I IS %L',target.relname,col.field,col.description);
            END IF;
        END LOOP;
        EXECUTE format('CREATE TRIGGER trg_row_audit BEFORE INSERT OR UPDATE ON %I
                        FOR EACH ROW EXECUTE FUNCTION %I.stamp_row_audit()',target.relname,current_schema());
    END LOOP;
END $standards$;
