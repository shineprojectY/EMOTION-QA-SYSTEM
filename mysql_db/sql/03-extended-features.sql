CREATE TABLE IF NOT EXISTS document_metadata (
    doc_id VARCHAR(64) PRIMARY KEY,
    root_id VARCHAR(64) NOT NULL,
    visibility ENUM('current','draft','archived') NOT NULL DEFAULT 'current',
    topic VARCHAR(80) NOT NULL DEFAULT '',
    KEY ix_document_versions (root_id, visibility),
    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON UPDATE CASCADE,
    FOREIGN KEY (root_id) REFERENCES documents(doc_id) ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS favorites (
    user_id VARCHAR(64) NOT NULL,
    doc_id VARCHAR(64) NOT NULL,
    chunk_id VARCHAR(128) NOT NULL DEFAULT '',
    evidence JSON NULL,
    PRIMARY KEY (user_id, doc_id, chunk_id),
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS feedback (
    feedback_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    doc_id VARCHAR(64) NOT NULL,
    chunk_id VARCHAR(128) NOT NULL DEFAULT '',
    message VARCHAR(1000) NOT NULL,
    status ENUM('open','resolved') NOT NULL DEFAULT 'open',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
