-- 主业务表。在相应 schema 的初始化事务内、建表之前执行。
-- 按 OID 原地改名，不复制记录，不改变外键、索引和序列的名称及归属。
DO $table_names$
DECLARE
    pair record;
    ns name := current_schema();
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('business-table-names:' || ns, 0));
    FOR pair IN SELECT * FROM (VALUES
        ('auth_session', 't_sys_user_session'),
        ('auth_user', 't_sys_user'),
        ('business_glossary', 't_kb_business_glossary'),
        ('code_dev_task', 't_dev_code_task'),
        ('code_dev_task_file', 't_dev_code_task_file'),
        ('code_repo', 't_git_repo'),
        ('code_repo_note', 't_git_repo_note_rel'),
        ('company', 't_org_company'),
        ('cron_job', 't_job_schedule'),
        ('docker_image', 't_env_image'),
        ('docker_image_layer_detail', 't_env_image_layer'),
        ('docker_image_pull_item', 't_env_image_pull_item'),
        ('docker_image_pull_task', 't_env_image_pull_task'),
        ('entity_change_log', 't_audit_entity_change_log'),
        ('env_container', 't_env_container_instance'),
        ('env_container_image', 't_env_container_image_rel'),
        ('env_container_template', 't_env_container_template'),
        ('env_container_template_image', 't_env_container_template_image_rel'),
        ('env_db_connection', 't_env_db_connection'),
        ('glossary_project_link', 't_kb_glossary_project_rel'),
        ('incident_card', 't_audit_incident'),
        ('incident_link', 't_audit_incident_evidence_rel'),
        ('knowledge_note', 't_kb_note'),
        ('knowledge_standard', 't_kb_standard'),
        ('metric_definition', 't_dw_metric'),
        ('metric_project_link', 't_dw_metric_project_rel'),
        ('model_code_logic', 't_dw_model_code_logic'),
        ('project_environment_link', 't_project_environment_rel'),
        ('qa_conversation', 't_qa_conversation'),
        ('qa_message', 't_qa_message'),
        ('query_run_record', 't_sql_query_run'),
        ('requirement', 't_req_requirement'),
        ('requirement_event', 't_req_requirement_event'),
        ('requirement_node', 't_req_requirement_node'),
        ('requirement_output_version', 't_req_output_version'),
        ('requirement_review', 't_req_review'),
        ('sandbox_instance', 't_env_sandbox_instance'),
        ('sandbox_instance_container', 't_env_sandbox_instance_container_rel'),
        ('sandbox_instance_image', 't_env_sandbox_instance_image_rel'),
        ('sandbox_server', 't_env_server'),
        ('sandbox_template', 't_env_sandbox_template'),
        ('sandbox_template_container', 't_env_sandbox_template_container_rel'),
        ('sandbox_template_image', 't_env_sandbox_template_image_rel'),
        ('sql_asset', 't_sql_asset'),
        ('sql_snapshot', 't_sql_asset_snapshot'),
        ('standard_project_link', 't_kb_standard_project_rel'),
        ('agent_prompt', 't_agent_prompt'),
        ('task_config', 't_job_task_config'),
        ('trace_step', 't_audit_incident_trace_step'),
        ('warehouse_model', 't_dw_model'),
        ('warehouse_model_project_link', 't_dw_model_project_rel'),
        ('workspace_environment', 't_env_workspace'),
        ('workspace_project', 't_project_workspace')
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
