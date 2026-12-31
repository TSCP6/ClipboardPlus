"""One-off migration: import text items from the old CopyQ-based setup.

Usage:  python -m clipboardplus.import_copyq [path\\to\\copyq.exe]
Images are not imported. Run it while CopyQ is still running.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import session
from .storage import ALL, BUILTIN, Storage

_EXPORT_JS = r"""
var pinMime = 'application/x-copyq-item-pinned';
var out = {permanent: [], tabs: []};
try { out.permanent = JSON.parse(settings('cbp_permanent_tabs') || '[]'); } catch (e) {}
var names = tab();
for (var t = 0; t < names.length; t++) {
    tab(names[t]);
    var items = [];
    for (var i = 0; i < size(); i++) {
        var text = str(read('text/plain', i));
        if (!text.trim()) continue;
        items.push({
            text: text,
            note: str(read('application/x-copyq-item-notes', i)),
            pinned: str(read('?', i)).split('\n').indexOf(pinMime) !== -1
        });
    }
    out.tabs.push({name: names[t], items: items});
}
print(JSON.stringify(out));
"""

# CopyQ's own default tab and the v1 "全部" view: their items get auto-classified.
_CLASSIFY_TABS = {ALL, '剪贴板(&C)', '&clipboard', 'clipboard'}


def find_copyq() -> Path | None:
    candidates = [
        Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/CopyQ/copyq.exe',
        Path(os.environ.get('ProgramFiles', '')) / 'CopyQ/copyq.exe',
        Path(os.environ.get('ProgramFiles(x86)', '')) / 'CopyQ/copyq.exe',
    ]
    return next((p for p in candidates if p.is_file()), None)


def export_from_copyq(exe: Path) -> dict:
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as f:
        f.write(_EXPORT_JS)
        script = f.name
    try:
        res = subprocess.run([str(exe), 'source', script], capture_output=True, timeout=60)
    finally:
        os.unlink(script)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode('utf-8', 'replace').strip() or f'exit {res.returncode}')
    return json.loads(res.stdout.decode('utf-8'))


def import_data(storage: Storage, data: dict) -> int:
    permanent = set(data.get('permanent', []))
    count = 0
    for tab in data.get('tabs', []):
        name = tab['name'].strip()
        if name in _CLASSIFY_TABS:
            cat_id = None
        elif name in BUILTIN:
            cat_id = storage.category_by_name(name).id
        else:
            cat = storage.category_by_name(name) or storage.add_category(name, name in permanent)
            cat_id = cat.id
        if name in permanent and cat_id is not None:
            storage.set_permanent(cat_id, True)
        # CopyQ lists newest first; add oldest first so the order is preserved
        for it in reversed(tab['items']):
            if cat_id is None:
                item = storage.capture_text(it['text'])
            else:
                item = storage.add_text(cat_id, it['text'])
            if item is None:
                continue
            if it.get('note') and not item.note:
                storage.set_note(item.id, it['note'])
            if it.get('pinned'):
                storage.set_pinned(item.id, True)
            count += 1
    return count


def main(argv: list[str]) -> int:
    from .app import DATA_DIR
    exe = Path(argv[1]) if len(argv) > 1 else find_copyq()
    if exe is None or not exe.is_file():
        print('未找到 copyq.exe，跳过导入')
        return 0
    try:
        data = export_from_copyq(exe)
    except Exception as err:
        print(f'从 CopyQ 读取失败：{err}')
        return 1
    storage = Storage(DATA_DIR)
    try:
        n = import_data(storage, data)
        # mark the current session as seen, so the first launch does not clear what was just imported
        storage.set_setting('last_session', json.dumps(session.current_session()))
    finally:
        storage.close()
    print(f'已从 CopyQ 导入 {n} 条文本')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
