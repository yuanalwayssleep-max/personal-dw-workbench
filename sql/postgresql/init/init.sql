-- 在仓库根目录以本机 PostgreSQL 管理员身份执行一次。
-- psql -X -h /tmp -p 5432 -d postgres -f sql/postgresql/init/init.sql
-- 根据提示两次输入新用户的密码。已有同名数据库或角色时停止，保留现有对象。
\set ON_ERROR_STOP on

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_database WHERE datname = 'personal_dw_workbench') THEN
        RAISE EXCEPTION '数据库 personal_dw_workbench 已存在，初始化已停止';
    END IF;
END
$$;

BEGIN;
SET LOCAL password_encryption = 'scram-sha-256';
CREATE ROLE personal_dw_app LOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\password personal_dw_app
COMMIT;

-- CREATE DATABASE 必须在事务之外执行。
CREATE DATABASE personal_dw_workbench
    OWNER personal_dw_app TEMPLATE template0 ENCODING 'UTF8';
REVOKE ALL ON DATABASE personal_dw_workbench FROM PUBLIC;

\connect personal_dw_workbench
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO personal_dw_app;
SET ROLE personal_dw_app;
\ir schema.sql
BEGIN;
\ir ../migrations/20261223_01_agent_usage.sql
\ir ../migrations/20261223_03_qa_attachment.sql
\ir ../maintenance/business_metadata.sql
\ir ../maintenance/table_standards.sql
COMMIT;
RESET ROLE;
