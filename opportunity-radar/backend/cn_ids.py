"""Keep domestic ids stable across deletes, including on pre-existing SQLite tables."""

_TABLES = ("cn_published", "cn_replies", "cn_xianyu_listings")


def migrate(db):
    # Retrofitting AUTOINCREMENT by replacing a parent table could cascade to
    # replies, snapshots and experiments. Seed a single counter per table instead.
    db.execute("""CREATE TABLE IF NOT EXISTS cn_id_counters(
        name TEXT PRIMARY KEY, last_id INTEGER NOT NULL)""")
    for table in _TABLES:
        db.execute(f"""INSERT OR IGNORE INTO cn_id_counters(name,last_id)
                       SELECT ?, COALESCE(MAX(id),0) FROM {table}""", (table,))


def next_id(db, table):
    """Reserve an id in the same write transaction as its INSERT."""
    if table not in _TABLES or not db.in_transaction:
        raise ValueError("编号需要在对应记录的写入事务中分配")
    db.execute(f"""UPDATE cn_id_counters
                   SET last_id=MAX(last_id, COALESCE((SELECT MAX(id) FROM {table}),0))+1
                   WHERE name=?""", (table,))
    return db.execute("SELECT last_id FROM cn_id_counters WHERE name=?", (table,)).fetchone()[0]
