-- 补齐现有业务表的说明，审计字段说明由 table_standards.sql 维护。
COMMENT ON TABLE t_sys_user_session IS '登录会话与过期时间';
COMMENT ON COLUMN t_sys_user_session.expires_at IS '过期时间';
COMMENT ON COLUMN t_sys_user_session.token_hash IS '会话令牌哈希';
COMMENT ON COLUMN t_sys_user_session.user_id IS '用户编号';
COMMENT ON TABLE t_sys_user IS '用户账号与登录状态';
COMMENT ON COLUMN t_sys_user.failed_attempts IS '连续登录失败次数';
COMMENT ON COLUMN t_sys_user.id IS '记录主键';
COMMENT ON COLUMN t_sys_user.locked_until IS '登录锁定截止时间';
COMMENT ON COLUMN t_sys_user.password_hash IS '登录密码哈希';
COMMENT ON COLUMN t_sys_user.role IS '账号角色';
COMMENT ON COLUMN t_sys_user.status IS '当前状态';
COMMENT ON COLUMN t_sys_user.username IS '登录账号';
COMMENT ON COLUMN t_env_image_pull_item.duration_ms IS '执行耗时，毫秒';
COMMENT ON COLUMN t_env_image_pull_item.finished_at IS '执行结束时间';
COMMENT ON COLUMN t_env_image_pull_item.id IS '记录主键';
COMMENT ON COLUMN t_env_image_pull_item.image_key IS '镜像预设编码';
COMMENT ON COLUMN t_env_image_pull_item.image_name IS '镜像名称快照';
COMMENT ON COLUMN t_env_image_pull_item.message IS '执行消息';
COMMENT ON COLUMN t_env_image_pull_item.started_at IS '执行开始时间';
COMMENT ON COLUMN t_env_image_pull_item.status IS '当前状态';
COMMENT ON COLUMN t_env_image_pull_item.sync_warning IS '同步告警';
COMMENT ON COLUMN t_env_image_pull_item.task_id IS '所属任务编号';
COMMENT ON COLUMN t_env_image_pull_task.finished_at IS '执行结束时间';
COMMENT ON COLUMN t_env_image_pull_task.id IS '记录主键';
COMMENT ON COLUMN t_env_image_pull_task.server_name IS '服务器名称快照';
COMMENT ON COLUMN t_env_image_pull_task.started_at IS '执行开始时间';
COMMENT ON COLUMN t_env_image_pull_task.status IS '当前状态';

-- 主键已有唯一索引。仅补充原先没有可用前导列的外键；
-- t_qa_message 的 reply_to_id 已有唯一约束，可直接定位被回复的记录。
CREATE INDEX IF NOT EXISTS ix_requirement_project ON t_req_requirement(project_id);
