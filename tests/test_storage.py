import json

import pytest

from clipboardplus.session import is_new_session
from clipboardplus.storage import Storage


@pytest.fixture
def st(tmp_path):
    s = Storage(tmp_path, limit=5)
    yield s
    s.close()


def cat(st, name):
    return st.category_by_name(name).id


def test_builtin_categories(st):
    assert [c.name for c in st.categories()] == ['图片', '文字', '代码', '链接']


def test_capture_classifies_and_all_view(st):
    st.capture_text('hello world')
    st.capture_text('https://example.com')
    st.capture_text('def f():\n    return 1')
    assert [i.text for i in st.items(cat(st, '链接'))] == ['https://example.com']
    assert len(st.items(cat(st, '代码'))) == 1
    assert len(st.items(None)) == 3


def test_duplicate_moves_to_top(st):
    st.capture_text('a')
    st.capture_text('b')
    st.capture_text('a')
    assert [i.text for i in st.items(cat(st, '文字'))] == ['a', 'b']


def test_permanent_items_follow_copy_order(st):
    first = st.capture_text('example A')
    second = st.capture_text('example B')
    link = st.capture_text('https://example.com')
    for pinned in (True, False, True):
        st.set_pinned(first.id, pinned)
        assert [i.id for i in st.items()] == [link.id, second.id, first.id]
        assert [i.id for i in st.items(first.category_id, 'example')] == [second.id, first.id]
    st.capture_text(first.text)
    assert [i.id for i in st.items()] == [first.id, link.id, second.id]
    assert st.item(first.id).pinned


def test_limit_keeps_pinned(st):
    first = st.capture_text('item0')
    st.set_pinned(first.id, True)
    for n in range(1, 10):
        st.capture_text(f'item{n}')
    texts = [i.text for i in st.items(cat(st, '文字'))]
    assert len(texts) == 6  # 5 unpinned + 1 pinned
    assert texts == ['item9', 'item8', 'item7', 'item6', 'item5', 'item0']


def test_search_matches_note(st):
    item = st.capture_text('some content')
    st.set_note(item.id, '重要密码')
    st.capture_text('other')
    assert [i.id for i in st.items(None, '密码')] == [item.id]
    assert st.items(None, '100%') == []


def test_custom_category_and_copy(st):
    fav = st.add_category('常用回复', permanent=True)
    item = st.capture_text('收到，谢谢')
    st.set_note(item.id, 'reply')
    copied = st.copy_to(item.id, fav.id)
    assert copied.id != item.id and copied.note == 'reply'
    with pytest.raises(ValueError):
        st.add_category('常用回复')
    with pytest.raises(ValueError):
        st.add_category('全部')


def test_clear_all_keeps_permanent_and_pinned(st):
    fav = st.add_category('永久')
    tmp = st.add_category('临时', permanent=False)
    keep = st.capture_text('pinned text')
    st.set_pinned(keep.id, True)
    st.capture_text('gone')
    st.add_text(fav.id, 'fav text')
    st.add_text(tmp.id, 'tmp text')

    assert st.clear_all() == 2
    assert [i.text for i in st.items(None)] == ['pinned text']
    assert [i.text for i in st.items(fav.id)] == ['fav text']
    assert st.items(tmp.id) == []


def test_clear_category(st):
    tmp = st.add_category('临时', permanent=False)
    st.add_text(tmp.id, 'x')
    st.capture_text('y')
    assert st.clear_category(tmp.id) == 1
    assert len(st.items(None)) == 1
    assert st.clear_category(None) == 1


def test_images_are_shared_and_garbage_collected(st):
    fav = st.add_category('图库', permanent=True)
    img = st.capture_image(b'\x89PNG fake')
    copied = st.copy_to(img.id, fav.id)
    path = st.image_file(img)
    assert path.exists()
    st.delete_item(img.id)
    assert path.exists()  # still used by the copy
    st.delete_category(fav.id)
    assert not path.exists()
    assert st.item(copied.id) is None


def test_builtin_category_protected(st):
    with pytest.raises(ValueError):
        st.delete_category(cat(st, '文字'))
    with pytest.raises(ValueError):
        st.rename_category(cat(st, '文字'), 'x')


def test_settings(st):
    assert st.get_setting('k', 'd') == 'd'
    st.set_setting('k', 'v')
    assert st.get_setting('k') == 'v'


def test_is_new_session():
    now = {'logon': '0:1', 'boot': 1000.0}
    assert is_new_session('', now)
    assert is_new_session('garbage', now)
    assert not is_new_session(json.dumps({'logon': '0:1', 'boot': 1030.0}), now)
    assert is_new_session(json.dumps({'logon': '0:1', 'boot': 5000.0}), now)
    assert is_new_session(json.dumps({'logon': '0:2', 'boot': 1000.0}), now)
