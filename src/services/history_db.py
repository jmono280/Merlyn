import sqlite3
import os
import time


class HistoryManager:
    def __init__(self, db_path=None):
        if db_path is None:
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            db_path = os.path.join(project_root, "chroma_db/chat_history.db")

        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS conversations (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    title      TEXT    NOT NULL DEFAULT 'Nueva conversación',
                    created_at REAL    NOT NULL,
                    updated_at REAL    NOT NULL
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS messages (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER REFERENCES conversations(id),
                    role            TEXT    NOT NULL,
                    content         TEXT    NOT NULL,
                    elapsed_time    REAL,
                    timestamp       REAL    NOT NULL
                )
            ''')

            # Migración: si messages existía sin conversation_id, añadir la columna
            cursor.execute("PRAGMA table_info(messages)")
            columns = [row[1] for row in cursor.fetchall()]
            if "conversation_id" not in columns:
                cursor.execute("ALTER TABLE messages ADD COLUMN conversation_id INTEGER REFERENCES conversations(id)")
                # Asignar mensajes huérfanos a una conversación de historial anterior
                now = time.time()
                cursor.execute(
                    "INSERT INTO conversations (title, created_at, updated_at) VALUES (?, ?, ?)",
                    ("Historial anterior", now, now),
                )
                legacy_id = cursor.lastrowid
                cursor.execute(
                    "UPDATE messages SET conversation_id = ? WHERE conversation_id IS NULL",
                    (legacy_id,),
                )

            # Migración: distinguir conversaciones de chat normal vs. del agente
            # (el sidebar de "Conversaciones" solo debe listar las de kind='chat').
            cursor.execute("PRAGMA table_info(conversations)")
            conv_columns = [row[1] for row in cursor.fetchall()]
            if "kind" not in conv_columns:
                cursor.execute("ALTER TABLE conversations ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat'")

            conn.commit()

    # ── Conversaciones ─────────────────────────────────────────────────────────

    def create_conversation(self, title: str = "Nueva conversación", kind: str = "chat") -> int:
        now = time.time()
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO conversations (title, created_at, updated_at, kind) VALUES (?, ?, ?, ?)",
                (title, now, now, kind),
            )
            conn.commit()
            return cursor.lastrowid

    def get_conversations(self, kind: str = "chat") -> list:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, title, updated_at FROM conversations WHERE kind = ? ORDER BY updated_at DESC",
                (kind,),
            )
            return [dict(row) for row in cursor.fetchall()]

    def rename_conversation(self, conversation_id: int, title: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (title, time.time(), conversation_id),
            )
            conn.commit()

    def delete_conversation(self, conversation_id: int):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            cursor.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
            conn.commit()

    # ── Mensajes ───────────────────────────────────────────────────────────────

    def save_message(self, conversation_id: int, role: str, content: str, elapsed_time: float = 0):
        now = time.time()
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO messages (conversation_id, role, content, elapsed_time, timestamp) VALUES (?, ?, ?, ?, ?)",
                (conversation_id, role, content, elapsed_time, now),
            )
            cursor.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            conn.commit()

    def get_history(self, conversation_id: int, limit: int = 50) -> list:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT role, content, elapsed_time FROM messages "
                "WHERE conversation_id = ? ORDER BY timestamp ASC LIMIT ?",
                (conversation_id, limit),
            )
            return [dict(row) for row in cursor.fetchall()]

    def clear_history(self, conversation_id: int):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            conn.commit()

    def search_messages(self, texto: str, kind: str = "chat", limit: int = 20) -> list:
        """Busca `texto` en el contenido de los mensajes de conversaciones
        de tipo `kind` (por defecto 'chat', nunca 'agent' salvo que se pida
        explicitamente). Se usa para la tool buscar_en_historial: el filtro
        por kind es lo que impide que el agente encuentre sus propias
        conversaciones al buscar -- si no filtrara, una afirmacion erronea
        que el agente guardo ayer volveria hoy como si fuera un hallazgo del
        historial del usuario.

        Devuelve una lista de dicts con conversation_title, role, content y
        timestamp, ordenados del mas reciente al mas antiguo.

        `texto` se pasa siempre como parametro ligado (nunca interpolado en
        el SQL) y los comodines de LIKE ('%', '_') que pudiera contener se
        escapan antes de la consulta, de forma que se buscan como texto
        literal y no como patrones."""
        comodin = (
            texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        patron = f"%{comodin}%"
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT c.title AS conversation_title, m.role AS role, "
                "m.content AS content, m.timestamp AS timestamp "
                "FROM messages m JOIN conversations c ON m.conversation_id = c.id "
                "WHERE c.kind = ? AND m.content LIKE ? ESCAPE '\\' "
                "ORDER BY m.timestamp DESC LIMIT ?",
                (kind, patron, limit),
            )
            return [dict(row) for row in cursor.fetchall()]
