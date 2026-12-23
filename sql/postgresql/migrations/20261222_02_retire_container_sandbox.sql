-- 仅下线旧容器、沙箱管理。由主库升级事务执行，不级联删除其他业务对象。
ALTER TABLE IF EXISTS t_project_workspace DROP COLUMN IF EXISTS sandbox_instance_id;
DROP TABLE IF EXISTS
    t_env_sandbox_instance_container_rel,
    t_env_sandbox_instance_image_rel,
    t_env_sandbox_template_container_rel,
    t_env_sandbox_template_image_rel,
    t_env_sandbox_instance,
    t_env_sandbox_template,
    t_env_container_image_rel,
    t_env_container_instance,
    t_env_container_template_image_rel,
    t_env_container_template
RESTRICT;
