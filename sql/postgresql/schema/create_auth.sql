-- REQ-000007: 增量建表；可重复执行，不修改业务表。


CREATE TABLE IF NOT EXISTS t_sys_user (
	id SERIAL NOT NULL, 
	username VARCHAR(20) NOT NULL, 
	password_hash VARCHAR(256) NOT NULL, 
	role VARCHAR(16) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	failed_attempts INTEGER NOT NULL, 
	locked_until TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_auth_role CHECK (role IN ('admin','user')), 
	CONSTRAINT ck_auth_status CHECK (status IN ('pending','active','disabled')), 
	CONSTRAINT ck_auth_failed_attempts CHECK (failed_attempts >= 0), 
	UNIQUE (username)
)

;


CREATE TABLE IF NOT EXISTS t_sys_user_session (
	token_hash VARCHAR(64) NOT NULL, 
	user_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (token_hash), 
	FOREIGN KEY(user_id) REFERENCES t_sys_user (id) ON DELETE CASCADE
)

;

CREATE INDEX IF NOT EXISTS ix_auth_session_expires_at ON t_sys_user_session (expires_at);

CREATE INDEX IF NOT EXISTS ix_auth_session_user_id ON t_sys_user_session (user_id);
