import psycopg2

DB_CONFIG = {
    "host": "localhost",
    "database": "nas_monitor_db",
    "user": "petr_shvedov",
    "password": "09azPeter2007@",
    "port": "5432"
}

def init_db():
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    chat_id BIGINT PRIMARY KEY,
                    name TEXT NOT NULL
                )
            ''')
        conn.commit()

def check_user(chat_id):
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM users WHERE chat_id = %s LIMIT 1",
                    (chat_id,)
                )
                exists = bool(cur.fetchone()[0])
        conn.commit()
        return exists
    except Exception as e:
        return False

def add_user(chat_id, name):
    result = ""
    try:
        if check_user(chat_id=chat_id):
            return "Уже был"
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (chat_id, name) VALUES (%s, %s) "
                    "ON CONFLICT (chat_id) DO UPDATE SET name = EXCLUDED.name",
                    (chat_id, name)
                )
                result = "Добавлен"
            conn.commit()
    except Exception as e:
        result = "Ошибка"
    return result

def remove_user(chat_id):
    result = ""
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE chat_id = %s", (chat_id,))
                if cur.rowcount > 0:
                    result = "Удален"
                else:
                    result = "Не найден в базе"
            
            conn.commit()
    except Exception as e:
        result = "Ошибка"
    return result

def get_all_users():
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT chat_id FROM users")
            return [row[0] for row in cur.fetchall()]