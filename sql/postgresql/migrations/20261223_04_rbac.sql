-- 表由同版本 ORM 迁移创建。保留原账号字段，admin 映射超级管理员，未分配账号使用普通用户。
INSERT INTO t_sys_role(code,name) VALUES
 ('super_admin','超级管理员'),('system_admin','系统管理员'),('project_admin','项目管理员'),
 ('developer','开发人员'),('user','普通用户') ON CONFLICT DO NOTHING;

WITH grants(role_code, codes) AS (VALUES
 ('super_admin', '*'),
 ('user', 'home.read qa.read qa.create qa.delete project.read project.create project.update project.delete company.read agent.chat'),
 ('developer', 'requirement.read requirement.create requirement.update workbench.read workbench.create workbench.update code.read code.create sandbox.read sandbox.create sandbox.update sandbox.delete repo.read server.options image.options agent.requirement agent.code'),
 ('project_admin', 'requirement.delete workbench.deploy'),
 ('system_admin', 'users.read users.manage server.options server.reveal repo.sync image.options sandbox.all')
), expanded AS (
 SELECT role_code, unnest(string_to_array(codes,' ')) AS permission FROM grants
 UNION ALL
 SELECT 'system_admin', resource || '.' || action
 FROM unnest(ARRAY['server','database','environment','image','sandbox','repo','company','project','prompt','schedule']) resource
 CROSS JOIN unnest(ARRAY['read','create','update','delete']) action
), assigned AS (
 SELECT role_code,permission FROM expanded
 UNION SELECT 'project_admin',permission FROM expanded WHERE role_code='developer'
 UNION SELECT r.code,e.permission FROM t_sys_role r CROSS JOIN expanded e
 WHERE e.role_code='user' AND r.code IN ('system_admin','project_admin','developer')
), seeded AS (
 INSERT INTO t_sys_permission(code) SELECT DISTINCT permission FROM assigned ON CONFLICT DO NOTHING
)
INSERT INTO t_sys_role_permission(role_code,permission) SELECT role_code,permission FROM assigned ON CONFLICT DO NOTHING;

-- 上线时仅认领已核对的三条历史记录。已有创建人和后续项目不受影响。
DO $legacy$
DECLARE
    legacy_ids text[] := ARRAY['proj-1797734250687','proj-1797739757758','proj-1797862226864'];
    admin_id text;
BEGIN
    IF EXISTS (SELECT FROM t_project_workspace WHERE id = ANY(legacy_ids) AND created_by IS NULL) THEN
        SELECT id::text INTO STRICT admin_id FROM t_sys_user WHERE username='admin' AND role='admin';
        UPDATE t_project_workspace SET created_by=admin_id
        WHERE id = ANY(legacy_ids) AND created_by IS NULL;
    END IF;
END $legacy$;
