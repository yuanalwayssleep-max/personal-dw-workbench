-- 仓库级凭据加密存储；旧记录保持空值，可重复执行。
ALTER TABLE t_git_repo ADD COLUMN IF NOT EXISTS access_token TEXT;
COMMENT ON COLUMN t_git_repo.access_token IS '仓库GitHub访问凭据的Fernet密文，不通过接口回显';
