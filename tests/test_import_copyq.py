from clipboardplus.import_copyq import import_data
from clipboardplus.storage import Storage


def test_import_copyq_tabs(tmp_path):
    st = Storage(tmp_path)
    data = {
        'permanent': ['工作'],
        'tabs': [
            {'name': '全部', 'items': [
                {'text': 'https://example.com', 'note': '', 'pinned': False},
                {'text': '一段普通文字', 'note': '旧备注', 'pinned': True},
            ]},
            {'name': '文字', 'items': [{'text': '一段普通文字', 'note': '', 'pinned': False}]},
            {'name': '工作', 'items': [
                {'text': 'newest', 'note': '', 'pinned': False},
                {'text': 'oldest', 'note': '', 'pinned': False},
            ]},
        ],
    }
    assert import_data(st, data) == 5

    work = st.category_by_name('工作')
    assert work.permanent
    assert [i.text for i in st.items(work.id)] == ['newest', 'oldest']

    text_items = st.items(st.category_by_name('文字').id)
    assert len(text_items) == 1                      # de-duplicated
    assert text_items[0].note == '旧备注' and text_items[0].pinned
    assert st.items(st.category_by_name('链接').id)[0].text == 'https://example.com'
    st.close()
