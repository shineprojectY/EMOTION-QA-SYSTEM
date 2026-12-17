-- 在选定的业务库中执行。Docker 首次启动时自动选择 MYSQL_DATABASE。
CREATE TABLE IF NOT EXISTS users (
    user_id VARCHAR(64) PRIMARY KEY,
    username VARCHAR(64) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('student', 'admin') NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_users_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS documents (
    doc_id VARCHAR(64) PRIMARY KEY,
    title LONGTEXT NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    file_path TEXT NOT NULL,
    file_type ENUM('pdf', 'txt', 'md') NOT NULL,
    status ENUM('PROCESSING', 'READY', 'FAILED') NOT NULL DEFAULT 'PROCESSING',
    page_count INT UNSIGNED NOT NULL DEFAULT 0,
    chunk_count INT UNSIGNED NOT NULL DEFAULT 0,
    error_msg LONGTEXT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_documents_file_name (file_name),
    KEY ix_documents_created (created_at DESC, doc_id),
    KEY ix_documents_status_created (status, created_at DESC, doc_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS qa_turns (
    turn_id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    session_id LONGTEXT NOT NULL,
    question VARCHAR(500) NOT NULL,
    mode ENUM('qa', 'hybrid', 'dense') NOT NULL,
    status ENUM('OK', 'NO_HITS', 'INSUFFICIENT_EVIDENCE', 'ANSWER_UNAVAILABLE') NOT NULL,
    answer LONGTEXT NULL,
    notice LONGTEXT NULL,
    timing_ms JSON NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT fk_qa_turns_user FOREIGN KEY (user_id) REFERENCES users (user_id),
    KEY ix_qa_turns_user_created (user_id, created_at, turn_id),
    KEY ix_qa_turns_user_session_created (user_id, session_id(128), created_at, turn_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS qa_evidences (
    turn_id VARCHAR(64) NOT NULL,
    evidence_no INT UNSIGNED NOT NULL,
    chunk_id VARCHAR(128) NOT NULL,
    doc_id VARCHAR(64) NOT NULL,
    source VARCHAR(255) NOT NULL,
    page INT UNSIGNED NULL,
    score DOUBLE NOT NULL,
    score_type ENUM('RRF', 'COSINE') NOT NULL,
    ranks JSON NULL,
    excerpt LONGTEXT NOT NULL,
    PRIMARY KEY (turn_id, evidence_no),
    CONSTRAINT fk_qa_evidences_turn FOREIGN KEY (turn_id) REFERENCES qa_turns (turn_id) ON DELETE CASCADE,
    CONSTRAINT ck_qa_evidences_no CHECK (evidence_no > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
