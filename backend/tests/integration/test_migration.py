import sqlite3

from sqlalchemy import create_engine

from app.database.migrate import prepare

OLD = """
CREATE TABLE conversations (id INTEGER NOT NULL, title VARCHAR NOT NULL, updated_at DATETIME NOT NULL, PRIMARY KEY (id));
CREATE TABLE messages (id INTEGER NOT NULL, conversation_id INTEGER NOT NULL, role VARCHAR NOT NULL,
  content TEXT NOT NULL, created_at DATETIME NOT NULL, PRIMARY KEY (id),
  FOREIGN KEY(conversation_id) REFERENCES conversations (id));
CREATE INDEX ix_messages_conversation_id ON messages (conversation_id);
INSERT INTO conversations VALUES (1, 'keep me', '2026-01-01 00:00:00');
INSERT INTO messages VALUES (1, 1, 'user', 'kept', '2026-01-01 00:00:00');
INSERT INTO messages VALUES (2, 9, 'user', 'orphan of a deleted chat', '2026-01-01 00:00:00');
"""


def test_old_database_is_upgraded_without_losing_chats(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as con:
        con.executescript(OLD)
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    prepare(engine)
    prepare(engine)  # safe to run on every start
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT content FROM messages").fetchall() == [("kept",)]
        assert con.execute("SELECT title FROM conversations").fetchall() == [("keep me",)]
        schema = " ".join(r[0] or "" for r in con.execute("SELECT sql FROM sqlite_master"))
    assert "AUTOINCREMENT" in schema and "ON DELETE CASCADE" in schema and "_old" not in schema
    assert (tmp_path / "old.db.bak").is_file()
