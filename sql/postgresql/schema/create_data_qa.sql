-- 智能问数增量建表。由库所有者连接目标数据库后执行，可重复运行。
BEGIN;
CREATE TABLE IF NOT EXISTS t_qa_conversation (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(128) NOT NULL,
    title VARCHAR(50) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_qa_conversation_user UNIQUE (user_id),
    CONSTRAINT ck_qa_owner_title CHECK (btrim(user_id) <> '' AND btrim(title) <> '')
);
CREATE INDEX IF NOT EXISTS ix_qa_recent ON t_qa_conversation (user_id, updated_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS t_qa_message (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES t_qa_conversation(id) ON DELETE CASCADE,
    role VARCHAR(16) NOT NULL,
    status VARCHAR(16) NOT NULL,
    content TEXT,
    reply_to_id INTEGER,
    agent_name VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_qa_message_scope UNIQUE (conversation_id, id),
    CONSTRAINT fk_qa_question FOREIGN KEY (conversation_id, reply_to_id)
        REFERENCES t_qa_message(conversation_id, id) ON DELETE CASCADE,
    CONSTRAINT uq_qa_reply UNIQUE (reply_to_id),
    CONSTRAINT ck_qa_role CHECK (
        (role = 'user' AND status = 'completed' AND reply_to_id IS NULL AND agent_name IS NULL AND char_length(content) <= 1000)
        OR (role = 'assistant' AND reply_to_id IS NOT NULL AND reply_to_id < id)
    ),
    CONSTRAINT ck_qa_content CHECK (
        (status = 'completed' AND content IS NOT NULL AND btrim(content) <> '')
        OR (status IN ('pending', 'failed') AND content IS NULL AND agent_name IS NULL)
    )
);
CREATE INDEX IF NOT EXISTS ix_qa_history ON t_qa_message (conversation_id, created_at, id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_qa_pending ON t_qa_message (conversation_id) WHERE status = 'pending';

COMMENT ON TABLE t_qa_conversation IS '智能问数会话';
COMMENT ON COLUMN t_qa_conversation.id IS '会话主键';
COMMENT ON COLUMN t_qa_conversation.user_id IS '登录中间件验证的用户标识';
COMMENT ON COLUMN t_qa_conversation.title IS '首问自动命名或用户修改的会话名称';
COMMENT ON COLUMN t_qa_conversation.created_at IS '首问创建时间';
COMMENT ON COLUMN t_qa_conversation.updated_at IS '会话最近变动时间';
COMMENT ON TABLE t_qa_message IS '智能问数消息，每次问答两行，重试更新原回复';
COMMENT ON COLUMN t_qa_message.id IS '消息主键';
COMMENT ON COLUMN t_qa_message.conversation_id IS '所属会话，删除会话级联删除所有消息';
COMMENT ON COLUMN t_qa_message.role IS 'user 提问，assistant 回复';
COMMENT ON COLUMN t_qa_message.status IS 'pending 生成中，completed 已完成，failed 可重试';
COMMENT ON COLUMN t_qa_message.content IS '纯文本正文，生成中或失败时为空';
COMMENT ON COLUMN t_qa_message.reply_to_id IS '回复所对应的同会话问题 ID';
COMMENT ON COLUMN t_qa_message.agent_name IS '生成回复的 LangGraph 节点名称';
COMMENT ON COLUMN t_qa_message.created_at IS '插入时间，重试不变';
COMMENT ON COLUMN t_qa_message.updated_at IS '最近状态变化时间，区分同一回复的不同尝试';
COMMIT;
