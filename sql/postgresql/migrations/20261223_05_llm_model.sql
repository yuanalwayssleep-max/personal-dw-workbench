-- 同版本 ORM 创建配置表，超级管理员已具备通配权限。
INSERT INTO t_sys_permission(code) VALUES ('llm_model.read'), ('llm_model.manage')
ON CONFLICT DO NOTHING;

INSERT INTO t_sys_role_permission(role_code, permission)
VALUES ('system_admin', 'llm_model.read'), ('system_admin', 'llm_model.manage')
ON CONFLICT DO NOTHING;
