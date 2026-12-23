-- 适用于旧版 24 表结构。以表所有者在 PostgreSQL 15+ 中执行一次。
-- 执行前备份并停止写入。发现无法无损转换的业务数据时，中止整个事务。
BEGIN;
SET LOCAL search_path TO public;
SET LOCAL lock_timeout TO '5s';

LOCK TABLE company, workspace_environment, environment_entrypoint, capability_profile,
    file_artifact, external_asset_ref, workspace_project, warehouse_model, knowledge_standard,
    business_glossary, metric_definition, entity_change_log IN ACCESS EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (SELECT FROM file_artifact) OR EXISTS (SELECT FROM external_asset_ref)
       OR EXISTS (SELECT FROM capability_profile) THEN
        RAISE EXCEPTION '文件、外部资产或能力配置仍有数据，请先归档并处理';
    END IF;
    IF EXISTS (SELECT FROM environment_entrypoint WHERE entry_type <> 'query_portal')
       OR EXISTS (SELECT FROM environment_entrypoint GROUP BY environment_id HAVING count(*) > 1) THEN
        RAISE EXCEPTION '环境含额外入口，无法合并为单一查询地址';
    END IF;
    IF EXISTS (SELECT FROM warehouse_model WHERE model_layer IS NOT NULL AND model_layer <> model_type
                OR model_database_name IS NULL OR model_table_name IS NULL
                OR table_name <> concat_ws('.', nullif(model_database_name, ''), model_table_name)) THEN
        RAISE EXCEPTION '模型类型或表名存在冲突，请先核对旧字段';
    END IF;
    IF EXISTS (SELECT FROM workspace_environment e WHERE NOT EXISTS
               (SELECT FROM company c WHERE c.company_name = e.company_name)) THEN
        RAISE EXCEPTION '环境缺少对应公司';
    END IF;
    IF EXISTS (SELECT FROM entity_change_log h WHERE h.entity_type = 'company'
               AND NOT EXISTS (SELECT FROM company c WHERE c.company_name = h.entity_key)) THEN
        RAISE EXCEPTION '存在无法映射到公司 ID 的旧公司历史';
    END IF;
END
$$;

ALTER TABLE workspace_environment ADD COLUMN query_portal_url text;
UPDATE workspace_environment e SET query_portal_url = p.entry_url
FROM environment_entrypoint p WHERE p.environment_id = e.id;
DROP TABLE environment_entrypoint, capability_profile, file_artifact, external_asset_ref;

UPDATE entity_change_log h SET entity_key = c.id::text
FROM company c WHERE h.entity_type = 'company' AND h.entity_key = c.company_name;

-- 项目、环境和模型必须归属公司。知识类记录允许公司为空，表示通用范围。
DO $$
DECLARE
    tbl text;
    missing boolean;
BEGIN
    FOREACH tbl IN ARRAY ARRAY['workspace_project','workspace_environment','warehouse_model',
                               'knowledge_standard','business_glossary','metric_definition']
    LOOP
        EXECUTE format('ALTER TABLE %I ADD COLUMN company_id integer REFERENCES company(id)', tbl);
        EXECUTE format('UPDATE %I t SET company_id = c.id FROM company c WHERE t.company_name = c.company_name', tbl);
        EXECUTE format('SELECT EXISTS (SELECT FROM %I WHERE company_name IS NOT NULL AND company_id IS NULL)', tbl)
            INTO missing;
        IF missing THEN
            RAISE EXCEPTION '% 存在无法匹配的公司', tbl;
        END IF;
        IF tbl IN ('workspace_project','workspace_environment','warehouse_model') THEN
            EXECUTE format('ALTER TABLE %I ALTER COLUMN company_id SET NOT NULL', tbl);
        END IF;
        EXECUTE format('ALTER TABLE %I DROP COLUMN company_name', tbl);
    END LOOP;
END
$$;

-- 前端使用毫秒时间戳作为模型 ID，关联列和自增序列也使用 64 位整数。
ALTER TABLE warehouse_model_project_link ALTER COLUMN model_id TYPE bigint;
ALTER SEQUENCE warehouse_model_id_seq AS bigint;
ALTER TABLE warehouse_model
    ALTER COLUMN id TYPE bigint,
    ALTER COLUMN model_database_name SET NOT NULL,
    ALTER COLUMN model_table_name SET NOT NULL,
    ALTER COLUMN model_type TYPE varchar(64),
    DROP COLUMN model_layer,
    DROP COLUMN table_name;

ALTER TABLE workspace_project ADD CONSTRAINT uq_project_company_name UNIQUE (company_id, project_name);
ALTER TABLE workspace_environment ADD CONSTRAINT uq_environment_company_name UNIQUE (company_id, environment_name);
ALTER TABLE sql_snapshot ADD CONSTRAINT uq_sql_snapshot_version UNIQUE (sql_asset_id, version_no);
ALTER TABLE trace_step ADD CONSTRAINT uq_trace_step_number UNIQUE (incident_id, step_no);
ALTER TABLE knowledge_standard ADD CONSTRAINT uq_company_standard_type_name UNIQUE NULLS NOT DISTINCT (company_id, standard_type, standard_name);
ALTER TABLE business_glossary ADD CONSTRAINT uq_company_glossary_name UNIQUE NULLS NOT DISTINCT (company_id, glossary_name);
ALTER TABLE metric_definition ADD CONSTRAINT uq_company_metric_code UNIQUE NULLS NOT DISTINCT (company_id, metric_code);
ALTER TABLE metric_definition ADD CONSTRAINT uq_company_metric_name UNIQUE NULLS NOT DISTINCT (company_id, metric_name);

CREATE INDEX ix_project_environment_link_environment_id ON project_environment_link (environment_id);
CREATE INDEX ix_sql_asset_environment_updated ON sql_asset (environment_id, updated_at);
CREATE INDEX ix_run_asset_executed ON query_run_record (sql_asset_id, executed_at);
CREATE INDEX ix_run_environment_executed ON query_run_record (environment_id, executed_at);
CREATE INDEX ix_warehouse_model_company ON warehouse_model (company_id);
CREATE INDEX ix_warehouse_model_project_link_project_id ON warehouse_model_project_link (project_id);
CREATE INDEX ix_incident_environment_updated ON incident_card (environment_id, updated_at);
CREATE INDEX ix_incident_link_incident_id ON incident_link (incident_id, id);
CREATE INDEX ix_knowledge_note_environment ON knowledge_note (environment_id);
CREATE INDEX ix_standard_project_link_project_id ON standard_project_link (project_id);
CREATE INDEX ix_glossary_project_link_project_id ON glossary_project_link (project_id);
CREATE INDEX ix_metric_project_link_project_id ON metric_project_link (project_id);
CREATE INDEX ix_history_entity_time ON entity_change_log (entity_type, entity_key, created_at, id);

DROP INDEX ix_entity_change_log_created_at, ix_entity_change_log_entity_key, ix_entity_change_log_entity_type;
COMMIT;
