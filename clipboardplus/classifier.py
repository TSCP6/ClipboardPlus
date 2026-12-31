"""Text classification for captured clipboard content.

Returns one of the builtin category names: 链接 / 代码 / 文字.
Tweak the scoring rules in `classify` if code detection misfires.
"""
import re

LINK = '链接'
CODE = '代码'
TEXT = '文字'

_URL = re.compile(r'^(https?|ftp)://\S+$|^www\.\S+\.\S{2,}$', re.I)

_RULES = [
    # line ends with ; { }  or a line starts with }
    re.compile(r'[;{}][ \t]*$|^\s*}', re.M),
    # keyword at line start
    re.compile(
        r'^\s*(def|class|import|from|function|const|let|var|return|public|private|protected|'
        r'static|async|await|using|package|namespace|interface|struct|enum|fn|func|impl|'
        r'#include|#define|#pragma|SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER)\b',
        re.M),
    # common operators / HTML tags
    re.compile(r'(=>|->|::|===|!==|&&|\|\||\+=|-=|\(\)|</?[a-zA-Z][\w-]*[^>]*>)'),
    # function call / member access
    re.compile(r'[A-Za-z_]\w*(\.[A-Za-z_]\w*)*\([^()]*\)'),
    # comments
    re.compile(r'^\s*(//|/\*|\*/|<!--)', re.M),
]
_INDENTED = re.compile(r'^( {2,}|\t)\S', re.M)
_CJK = re.compile(r'[㐀-鿿＀-￯]')


def classify(text: str) -> str:
    s = text.strip()
    if _URL.match(s):
        return LINK

    score = sum(1 for rule in _RULES if rule.search(s))
    if '\n' in s and _INDENTED.search(s):
        score += 1

    # mostly-Chinese content is more likely prose
    non_space = len(re.sub(r'\s', '', s))
    if non_space and len(_CJK.findall(s)) / non_space > 0.3:
        score -= 1

    return CODE if score >= 2 else TEXT
