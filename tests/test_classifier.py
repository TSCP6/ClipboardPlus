import pytest

from clipboardplus.classifier import CODE, LINK, TEXT, classify


@pytest.mark.parametrize('text', [
    'https://github.com/hluk/CopyQ',
    '  http://example.com/a?b=1  ',
    'www.baidu.com',
])
def test_links(text):
    assert classify(text) == LINK


@pytest.mark.parametrize('text', [
    'def hello(name):\n    print(f"hi {name}")\n    return name',
    'const x = items.map(i => i.id);\nconsole.log(x);',
    'SELECT id, name FROM users WHERE age > 18;',
    '#include <stdio.h>\nint main() {\n    return 0;\n}',
    'public class Foo {\n    private int a;\n}',
    '<div class="card">\n  <span>hi</span>\n</div>',
])
def test_code(text):
    assert classify(text) == CODE


@pytest.mark.parametrize('text', [
    '今天下午三点开会，请大家准时参加。',
    'Hello, nice to meet you.',
    '这个函数 foo() 的作用是返回用户列表，记得在调用前先登录。',
    'npm install',
    '会议纪要：\n1. 讨论需求\n2. 确认排期',
    'see https://example.com for details',
])
def test_text(text):
    assert classify(text) == TEXT
