"""SQLite persistence for categories, items and settings.

Images are stored as PNG files under <data_dir>/images, named by content hash,
and may be shared by several rows (e.g. after "copy to category").
"""
import hashlib
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .classifier import classify

ALL = '全部'
IMAGE = '图片'
BUILTIN = [IMAGE, '文字', '代码', '链接']
DEFAULT_LIMIT = 300

_SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL UNIQUE,
    permanent INTEGER NOT NULL DEFAULT 0,
    builtin   INTEGER NOT NULL DEFAULT 0,
    sort      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    text        TEXT NOT NULL DEFAULT '',
    image_path  TEXT NOT NULL DEFAULT '',
    hash        TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    pinned      INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_category ON items(category_id, created_at);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


@dataclass
class Category:
    id: int
    name: str
    permanent: bool
    builtin: bool
    sort: int


@dataclass
class Item:
    id: int
    category_id: int
    kind: str          # 'text' | 'image'
    text: str
    image_path: str
    hash: str
    note: str
    pinned: bool
    created_at: float


def _hash(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _like(s: str) -> str:
    return '%' + s.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


class Storage:
    def __init__(self, data_dir: Path, limit: int = DEFAULT_LIMIT):
        self.dir = Path(data_dir)
        self.images_dir = self.dir / 'images'
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.limit = limit
        self.db = sqlite3.connect(str(self.dir / 'data.db'))
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys = ON')
        self.db.executescript(_SCHEMA)
        for i, name in enumerate(BUILTIN):
            self.db.execute(
                'INSERT OR IGNORE INTO categories(name, builtin, sort) VALUES (?, 1, ?)', (name, i))
        self.db.commit()

    def close(self):
        self.db.close()

    # ----- settings -----
    def get_setting(self, key: str, default: str = '') -> str:
        row = self.db.execute('SELECT value FROM settings WHERE key = ?', (key,)).fetchone()
        return row['value'] if row else default

    def set_setting(self, key: str, value: str):
        self.db.execute('INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)', (key, value))
        self.db.commit()

    # ----- categories -----
    def categories(self) -> list[Category]:
        rows = self.db.execute(
            'SELECT * FROM categories ORDER BY builtin DESC, sort, id').fetchall()
        return [self._category(r) for r in rows]

    def category(self, category_id: int) -> Category | None:
        row = self.db.execute('SELECT * FROM categories WHERE id = ?', (category_id,)).fetchone()
        return self._category(row) if row else None

    def category_by_name(self, name: str) -> Category | None:
        row = self.db.execute('SELECT * FROM categories WHERE name = ?', (name,)).fetchone()
        return self._category(row) if row else None

    def _validate_name(self, name: str) -> str:
        name = name.strip()
        if not name:
            raise ValueError('分类名称不能为空')
        if name == ALL or self.category_by_name(name):
            raise ValueError(f'分类「{name}」已存在')
        return name

    def add_category(self, name: str, permanent: bool = True) -> Category:
        name = self._validate_name(name)
        sort = self.db.execute('SELECT COALESCE(MAX(sort), 0) + 1 FROM categories').fetchone()[0]
        cur = self.db.execute(
            'INSERT INTO categories(name, permanent, sort) VALUES (?, ?, ?)',
            (name, int(permanent), sort))
        self.db.commit()
        return self.category(cur.lastrowid)

    def rename_category(self, category_id: int, name: str):
        cat = self.category(category_id)
        if cat is None or cat.builtin:
            raise ValueError('内置分类不能重命名')
        if name.strip() == cat.name:
            return
        name = self._validate_name(name)
        self.db.execute('UPDATE categories SET name = ? WHERE id = ?', (name, category_id))
        self.db.commit()

    def set_permanent(self, category_id: int, permanent: bool):
        self.db.execute(
            'UPDATE categories SET permanent = ? WHERE id = ?', (int(permanent), category_id))
        self.db.commit()

    def delete_category(self, category_id: int):
        cat = self.category(category_id)
        if cat is None or cat.builtin:
            raise ValueError('内置分类不能删除')
        paths = self._image_paths('category_id = ?', (category_id,))
        self.db.execute('DELETE FROM items WHERE category_id = ?', (category_id,))
        self.db.execute('DELETE FROM categories WHERE id = ?', (category_id,))
        self.db.commit()
        self._gc_images(paths)

    # ----- items: query -----
    def items(self, category_id: int | None = None, search: str = '') -> list[Item]:
        """category_id=None means the virtual "全部" view (all builtin categories)."""
        if category_id is None:
            where = 'category_id IN (SELECT id FROM categories WHERE builtin = 1)'
            args: list = []
        else:
            where = 'category_id = ?'
            args = [category_id]
        if search.strip():
            where += r" AND (text LIKE ? ESCAPE '\' OR note LIKE ? ESCAPE '\')"
            args += [_like(search.strip())] * 2
        rows = self.db.execute(
            f'SELECT * FROM items WHERE {where} ORDER BY created_at DESC, id DESC',
            args).fetchall()
        return [self._item(r) for r in rows]

    def item(self, item_id: int) -> Item | None:
        row = self.db.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()
        return self._item(row) if row else None

    # ----- items: add -----
    def capture_text(self, text: str) -> Item | None:
        if not text.strip():
            return None
        cat = self.category_by_name(classify(text))
        return self.add_text(cat.id, text)

    def capture_image(self, png: bytes) -> Item:
        cat = self.category_by_name(IMAGE)
        return self.add_image(cat.id, png)

    def add_text(self, category_id: int, text: str, note: str = '') -> Item:
        return self._add(category_id, 'text', text, '', _hash(text.encode('utf-8')), note)

    def add_image(self, category_id: int, png: bytes, note: str = '') -> Item:
        h = _hash(png)
        path = self.images_dir / f'{h}.png'
        if not path.exists():
            path.write_bytes(png)
        return self._add(category_id, 'image', '', path.name, h, note)

    def copy_to(self, item_id: int, category_id: int) -> Item:
        src = self.item(item_id)
        return self._add(category_id, src.kind, src.text, src.image_path, src.hash, src.note)

    def _add(self, category_id, kind, text, image_path, h, note) -> Item:
        now = self._now()
        row = self.db.execute(
            'SELECT id FROM items WHERE category_id = ? AND hash = ?', (category_id, h)).fetchone()
        if row:
            # same content already in this category: move it to the top
            self.db.execute('UPDATE items SET created_at = ? WHERE id = ?', (now, row['id']))
            if note:
                self.db.execute(
                    "UPDATE items SET note = ? WHERE id = ? AND note = ''", (note, row['id']))
            self.db.commit()
            return self.item(row['id'])
        cur = self.db.execute(
            'INSERT INTO items(category_id, kind, text, image_path, hash, note, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            (category_id, kind, text, image_path, h, note, now))
        self.db.commit()
        self._enforce_limit(category_id)
        return self.item(cur.lastrowid)

    def _enforce_limit(self, category_id: int):
        rows = self.db.execute(
            'SELECT id FROM items WHERE category_id = ? AND pinned = 0 '
            'ORDER BY created_at DESC LIMIT -1 OFFSET ?', (category_id, self.limit)).fetchall()
        if rows:
            self._delete_ids([r['id'] for r in rows])

    # ----- items: modify -----
    def set_note(self, item_id: int, note: str):
        self.db.execute('UPDATE items SET note = ? WHERE id = ?', (note.strip(), item_id))
        self.db.commit()

    def set_pinned(self, item_id: int, pinned: bool):
        self.db.execute('UPDATE items SET pinned = ? WHERE id = ?', (int(pinned), item_id))
        self.db.commit()

    def delete_item(self, item_id: int):
        self._delete_ids([item_id])

    # ----- clearing -----
    def clear_category(self, category_id: int | None) -> int:
        """Delete unpinned items of one category.

        None = the "全部" view: every builtin category that is not permanent.
        """
        if category_id is None:
            where, args = ('category_id IN '
                           '(SELECT id FROM categories WHERE builtin = 1 AND permanent = 0)', ())
        else:
            where, args = 'category_id = ?', (category_id,)
        rows = self.db.execute(f'SELECT id FROM items WHERE pinned = 0 AND {where}', args).fetchall()
        return self._delete_ids([r['id'] for r in rows])

    def clear_all(self) -> int:
        """Delete unpinned items of every non-permanent category."""
        rows = self.db.execute(
            'SELECT id FROM items WHERE pinned = 0 AND category_id IN '
            '(SELECT id FROM categories WHERE permanent = 0)').fetchall()
        return self._delete_ids([r['id'] for r in rows])

    # ----- helpers -----
    def _now(self) -> float:
        # strictly increasing, so items added in quick succession keep their order
        self._last_ts = max(time.time(), getattr(self, '_last_ts', 0.0) + 1e-6)
        return self._last_ts

    def _delete_ids(self, ids: list[int]) -> int:
        if not ids:
            return 0
        marks = ','.join('?' * len(ids))
        paths = self._image_paths(f'id IN ({marks})', ids)
        self.db.execute(f'DELETE FROM items WHERE id IN ({marks})', ids)
        self.db.commit()
        self._gc_images(paths)
        return len(ids)

    def _image_paths(self, where: str, args) -> set[str]:
        rows = self.db.execute(
            f"SELECT DISTINCT image_path FROM items WHERE image_path != '' AND {where}", args)
        return {r['image_path'] for r in rows}

    def _gc_images(self, paths: set[str]):
        for p in paths:
            used = self.db.execute(
                'SELECT 1 FROM items WHERE image_path = ? LIMIT 1', (p,)).fetchone()
            if not used:
                (self.images_dir / p).unlink(missing_ok=True)

    def image_file(self, item: Item) -> Path:
        return self.images_dir / item.image_path

    @staticmethod
    def _category(r) -> Category:
        return Category(r['id'], r['name'], bool(r['permanent']), bool(r['builtin']), r['sort'])

    @staticmethod
    def _item(r) -> Item:
        return Item(r['id'], r['category_id'], r['kind'], r['text'], r['image_path'], r['hash'],
                    r['note'], bool(r['pinned']), r['created_at'])
