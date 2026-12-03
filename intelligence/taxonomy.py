"""Persistent two-level monitoring categories. Writes share the caller's transaction."""
import json
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id TEXT PRIMARY KEY NOT NULL,
    parent_id TEXT REFERENCES categories(id) ON DELETE RESTRICT,
    name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 120),
    CHECK(parent_id IS NULL OR parent_id != id)
);
CREATE UNIQUE INDEX IF NOT EXISTS category_roots ON categories(name) WHERE parent_id IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS category_children ON categories(parent_id, name) WHERE parent_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS keyword_categories (
    keyword_id TEXT PRIMARY KEY NOT NULL REFERENCES keywords(id) ON DELETE CASCADE,
    category_id TEXT NOT NULL REFERENCES categories(id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS keyword_category_members ON keyword_categories(category_id);
"""


def _name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120:
        raise ValueError("分类名须为 1 至 120 个字符")
    return value.strip()


def _category(c, cid):
    if not isinstance(cid, str) or not cid:
        raise ValueError("分类 ID 无效")
    row = c.execute("SELECT id, parent_id, name FROM categories WHERE id=?", (cid,)).fetchone()
    if row is None:
        raise ValueError("分类不存在")
    return row


def _named(c, name, parent):
    return c.execute("SELECT id FROM categories WHERE name=? AND parent_id IS ?", (name, parent)).fetchone()


def create_category(c, name, parent_id=None):
    name = _name(name)
    if parent_id is not None and _category(c, parent_id)["parent_id"] is not None:
        raise ValueError("二级分类不能再创建子分类")
    if _named(c, name, parent_id):
        raise ValueError("同级分类名已存在")
    cid = uuid.uuid4().hex
    c.execute("INSERT INTO categories(id, parent_id, name) VALUES (?,?,?)", (cid, parent_id, name))
    return cid


def sync_keyword(c, kid, obj):
    """Link a saved keyword to a leaf; retain empty categories when moving it."""
    parent_name = _name(obj.get("category"))
    child_name = _name(obj.get("subcategory"))
    if not c.execute("SELECT 1 FROM keywords WHERE id=?", (kid,)).fetchone():
        raise ValueError("关键词不存在")
    parent = _named(c, parent_name, None)
    parent_id = parent["id"] if parent else create_category(c, parent_name)
    child = _named(c, child_name, parent_id)
    child_id = child["id"] if child else create_category(c, child_name, parent_id)
    c.execute("""INSERT INTO keyword_categories(keyword_id, category_id) VALUES (?,?)
                 ON CONFLICT(keyword_id) DO UPDATE SET category_id=excluded.category_id""", (kid, child_id))
    return child_id


def bootstrap(c):
    """Backfill only unlinked legacy rows. Run after installing SCHEMA and seeding keywords."""
    rows = c.execute("""SELECT k.id, k.body FROM keywords k
                        LEFT JOIN keyword_categories m ON m.keyword_id=k.id
                        WHERE m.keyword_id IS NULL""").fetchall()
    for row in rows:
        sync_keyword(c, row["id"], json.loads(row["body"]))


def list_categories(c):
    """Flat parent-first inventory. A root's keyword count includes its children."""
    rows = c.execute("""SELECT n.id, n.parent_id, n.name,
                               CASE WHEN n.parent_id IS NULL THEN 1 ELSE 2 END AS level,
                               COUNT(m.keyword_id) AS keyword_count
                        FROM categories n
                        LEFT JOIN categories parent ON parent.id=n.parent_id
                        LEFT JOIN categories leaf ON leaf.id=n.id OR leaf.parent_id=n.id
                        LEFT JOIN keyword_categories m ON m.category_id=leaf.id
                        GROUP BY n.id, n.parent_id, n.name, parent.name
                        ORDER BY COALESCE(parent.name, n.name), n.parent_id IS NOT NULL, n.name""")
    return [dict(r) for r in rows]


def rename_category(c, cid, name):
    name = _name(name)
    row = _category(c, cid)
    if row["name"] == name:
        return cid
    if _named(c, name, row["parent_id"]):
        raise ValueError("同级分类名已存在")
    c.execute("UPDATE categories SET name=? WHERE id=?", (name, cid))
    if row["parent_id"] is None:
        c.execute("""UPDATE keywords SET body=json_set(body, '$.category', ?)
                     WHERE id IN (SELECT m.keyword_id FROM keyword_categories m
                                  JOIN categories leaf ON leaf.id=m.category_id WHERE leaf.parent_id=?)""",
                  (name, cid))
    else:
        c.execute("""UPDATE keywords SET body=json_set(body, '$.subcategory', ?)
                     WHERE id IN (SELECT keyword_id FROM keyword_categories WHERE category_id=?)""",
                  (name, cid))
    return cid


def delete_category(c, cid):
    _category(c, cid)
    if c.execute("SELECT 1 FROM categories WHERE parent_id=? LIMIT 1", (cid,)).fetchone():
        raise ValueError("请先移除子分类")
    if c.execute("SELECT 1 FROM keyword_categories WHERE category_id=? LIMIT 1", (cid,)).fetchone():
        raise ValueError("分类下仍有关联关键词")
    c.execute("DELETE FROM categories WHERE id=?", (cid,))
