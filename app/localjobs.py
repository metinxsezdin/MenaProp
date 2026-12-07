# The small jobs the local model does (app/localllm.py). Each returns a clean value or None; the caller keeps what
# it had when the answer is None. The prompts were tried on real chats of this app (2026-12-07, D:/menaprop_llmtest).
import re

import localllm


def _clean(s, n):
    s = re.sub(r'\s+', ' ', str(s or '')).strip().strip('"\'.')
    return s[:n] if s else None


TITLE_SYSTEM = (
    'You name a chat tab in MenaProp, an app where artists make 3D game props. The user messages may be in Turkish; '
    'the title is ALWAYS in English. Name the concrete thing the USER asks for or complains about in their first '
    'message (a colour, a material, a polygon count, a broken map), not the tools the assistant mentions. '
    '2 to 5 words, Title Case, no quotes, no full stop.\n'
    'Examples:\n'
    'user: kapağı daha koyu yap -> Darker Lid\n'
    'user: normal map de dikiş izleri var -> Normal Map Seams\n'
    'user: 8000 poly olsun -> 8000 Polygon Low-Poly')


def tab_title(messages):
    """A tab title from the first messages of a conversation ([{role, text}]), or None."""
    said = '\n'.join('%s: %s' % (m['role'], str(m['text'])[:300]) for m in messages[:3] if m.get('text'))
    if not said:
        return None
    out = localllm.ask(TITLE_SYSTEM, said, {'type': 'object', 'properties': {'title': {'type': 'string'}}, 'required': ['title']},
                       max_tokens=40)
    return _clean((out or {}).get('title'), 40)


NOTE_SYSTEM = ('Sort a note about the MenaProp app. kind: bug (something is broken or wrong), idea (a wish or '
               'improvement) or note (anything else).')


def note_kind(text):
    """'bug', 'idea' or 'note' for an app note, or None."""
    out = localllm.ask(NOTE_SYSTEM, str(text)[:1500],
                       {'type': 'object', 'properties': {'kind': {'enum': ['bug', 'idea', 'note']}}, 'required': ['kind']},
                       max_tokens=20)
    k = (out or {}).get('kind')
    return k if k in ('bug', 'idea', 'note') else None


COMMENT_SYSTEM = ('Write the version comment for publishing this 3D prop to Prism: one line, under 90 characters, '
                  'English, what changed. Use only what the conversation says.')


def publish_comment(messages):
    """A Prism version note drafted from the last messages of the object's chat, or None."""
    said = '\n'.join('%s: %s' % (m['role'], str(m['text'])[:300]) for m in messages[-8:] if m.get('text'))
    if not said:
        return None
    out = localllm.ask(COMMENT_SYSTEM, said,
                       {'type': 'object', 'properties': {'comment': {'type': 'string'}}, 'required': ['comment']}, max_tokens=60)
    return _clean((out or {}).get('comment'), 120)
