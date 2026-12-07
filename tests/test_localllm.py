"""The local model (app/localllm.py, app/localjobs.py, 2026-12-07). No model and no download: llama-server is never
started, the answers come from a stand-in for localllm.ask. Same safety as test_app.py (imported first)."""
import os
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402
from test_app import AppTest, make_job, server  # noqa: E402
import localjobs  # noqa: E402
import localllm  # noqa: E402


def answers(*outs):
    """A stand-in for localllm.ask: returns the given dicts in turn and keeps what it was asked."""
    seen = []

    def ask(system, user, schema, **kw):
        seen.append({'system': system, 'user': user, 'schema': schema})
        return outs[len(seen) - 1] if len(seen) <= len(outs) else None
    ask.seen = seen
    return ask


class Files(unittest.TestCase):
    def test_files_are_under_the_test_folder(self):
        self.assertTrue(os.path.realpath(localllm.LLM_DIR).startswith(os.path.realpath(test_app._TMP) + os.sep))

    def test_pinned_downloads(self):
        for f in localllm.FILES.values():
            self.assertTrue(f['url'].startswith(('https://github.com/ggml-org/llama.cpp/releases/download/',
                                                 'https://huggingface.co/lmstudio-community/')), f['url'])
            self.assertRegex(f['sha256'], r'^[0-9a-f]{64}$')

    def test_not_installed_means_no_answer(self):
        self.assertFalse(localllm.installed())
        self.assertIsNone(localllm.ask('s', 'u', {'type': 'object'}))       # never tries to start anything
        self.assertIsNone(localllm.STATE['proc'])

    def test_a_zip_cannot_write_outside_its_folder(self):
        os.makedirs(localllm.LLM_DIR, exist_ok=True)
        z = os.path.join(localllm.LLM_DIR, 'bad.zip')
        with zipfile.ZipFile(z, 'w') as f:
            f.writestr('../../evil.txt', 'x')
        try:
            with self.assertRaises(ValueError):
                localllm._unzip(z)
            self.assertFalse(os.path.exists(os.path.join(os.path.dirname(localllm.LLM_DIR), 'evil.txt')))
        finally:
            os.remove(z)


class GpuSwitch(unittest.TestCase):
    def tasks(self, names):
        out = '\n'.join('"%s","123","Console","1","10,000 K"' % n for n in names)
        return mock.patch.object(localllm.subprocess, 'run', lambda *a, **k: mock.Mock(stdout=out))

    def test_blender_or_painter_means_cpu(self):
        with self.tasks(['explorer.exe', 'MenaProp.exe']):
            self.assertFalse(localllm.gpu_busy())
        for app in ('blender.exe', 'Adobe Substance 3D Painter.exe'):
            with self.tasks(['explorer.exe', app]):
                self.assertTrue(localllm.gpu_busy(), app)

    def test_unknown_is_the_safe_side(self):
        def fail(*a, **k):
            raise OSError('no tasklist')
        with mock.patch.object(localllm.subprocess, 'run', fail):
            self.assertTrue(localllm.gpu_busy())

    def test_restart_only_when_the_place_changes(self):
        started = []
        running = mock.Mock(poll=lambda: None)

        def start(gpu):
            started.append(gpu)
            localllm.STATE.update(proc=running, gpu=gpu)
        try:
            with mock.patch.object(localllm, '_start', start), mock.patch.object(localllm, 'stop', lambda: None):
                for busy in (False, False, True, True, False):
                    with mock.patch.object(localllm, 'gpu_busy', lambda b=busy: b):
                        localllm._ensure()
        finally:
            localllm.STATE.update(proc=None, gpu=None)
        self.assertEqual(started, [True, False, True])


class Jobs(unittest.TestCase):
    def test_tab_title(self):
        msgs = [{'role': 'user', 'text': 'kapağı daha koyu yap'}, {'role': 'assistant', 'text': 'Tamam.'}]
        with mock.patch.object(localllm, 'ask', answers({'title': '  "Darker Lid."  '})) as a:
            self.assertEqual(localjobs.tab_title(msgs), 'Darker Lid')
        self.assertIn('kapağı daha koyu yap', a.seen[0]['user'])
        self.assertIn('ALWAYS in English', a.seen[0]['system'])
        with mock.patch.object(localllm, 'ask', answers(None)):
            self.assertIsNone(localjobs.tab_title(msgs))
        self.assertIsNone(localjobs.tab_title([]))
        with mock.patch.object(localllm, 'ask', answers({'title': 'x' * 90})):
            self.assertEqual(len(localjobs.tab_title(msgs)), 40)

    def test_note_kind(self):
        with mock.patch.object(localllm, 'ask', answers({'kind': 'idea'}, {'kind': 'feature'}, None)):
            self.assertEqual(localjobs.note_kind('a before/after slider'), 'idea')
            self.assertIsNone(localjobs.note_kind('x'))           # not one of the three
            self.assertIsNone(localjobs.note_kind('x'))           # no answer

    def test_publish_comment_uses_the_last_messages(self):
        msgs = [{'role': 'user', 'text': 'old %d' % i} for i in range(12)] + [{'role': 'assistant', 'text': 'oxide down'}]
        with mock.patch.object(localllm, 'ask', answers({'comment': 'Less oxide.'})) as a:
            self.assertEqual(localjobs.publish_comment(msgs), 'Less oxide')
        self.assertIn('oxide down', a.seen[0]['user'])
        self.assertNotIn('old 0', a.seen[0]['user'])


class InTheApp(AppTest):
    def on(self):
        server.settings_set(local_llm=True)
        return mock.patch.object(localllm, 'installed', lambda: True)

    def inline(self):
        """Background threads run at once, so the result is there when the call returns."""
        return mock.patch.object(server.threading, 'Thread',
                                 lambda target, args, daemon: mock.Mock(start=lambda: target(*args)))

    def test_settings_actions(self):
        with mock.patch.object(localllm, 'install', lambda: None):
            r = server.app_settings({'local': 'install'})
        self.assertTrue(r['local']['enabled'])
        self.assertFalse(r['local']['installed'])
        self.assertFalse(server.local_on())                      # on, but no files yet
        with self.on():
            self.assertTrue(server.local_on())
            self.assertFalse(server.app_settings({'local': 'off'})['local']['enabled'])
            self.assertFalse(server.local_on())
        with self.assertRaises(ValueError):
            server.app_settings({'local': 'nonsense'})
        self.assertFalse(server.remote.allowed('POST', '/api/settings'))              # this PC only
        self.assertFalse(server.remote.allowed('POST', '/api/jobs/0123456789/prismnote'))

    def test_new_tab_gets_a_title_once(self):
        j = make_job()
        tid = server.threads_act(j, {'action': 'add'})['id']
        self.assertTrue(server.thread_get(j, tid).get('auto_title'))
        server.chat_add(j, 'user', 'kapağı daha koyu yap', th=tid)
        with self.on(), mock.patch.object(localllm, 'ask', answers({'title': 'Darker Lid'}, {'title': 'Other'})):
            server.local_title(j, tid)
            self.assertEqual(server.thread_get(j, tid)['title'], 'Darker Lid')
            server.local_title(j, tid)                           # named already: stays
        self.assertEqual(server.thread_get(j, tid)['title'], 'Darker Lid')

    def test_a_name_the_user_gave_wins(self):
        j = make_job()
        tid = server.threads_act(j, {'action': 'add', 'title': 'Cam'})['id']
        self.assertFalse(server.thread_get(j, tid).get('auto_title'))
        t2 = server.threads_act(j, {'action': 'add'})['id']
        server.threads_act(j, {'action': 'rename', 'id': t2, 'title': 'Glass'})
        server.chat_add(j, 'user', 'x', th=t2)
        with self.on(), mock.patch.object(localllm, 'ask', answers({'title': 'Model Title'})):
            server.local_title(j, t2)
        self.assertEqual([t['title'] for t in server.public(j)['threads']], ['Main', 'Cam', 'Glass'])

    def test_note_sorted_only_when_left_on_the_default(self):
        with self.on(), mock.patch.object(localllm, 'ask', answers({'kind': 'idea'})) as a, self.inline():
            server.app_notes_change({'action': 'add', 'text': 'a before/after slider', 'kind': 'bug', 'auto_kind': True})
            server.app_notes_change({'action': 'add', 'text': 'crash on save', 'kind': 'bug'})   # the user picked it
        kinds = {n['text']: n['kind'] for n in server.app_notes(force=True)}
        self.assertEqual(kinds, {'a before/after slider': 'idea', 'crash on save': 'bug'})
        self.assertEqual(len(a.seen), 1)

    def test_off_means_no_calls(self):
        j = make_job(chat=[{'role': 'user', 'text': 'oksidi azalt'}, {'role': 'assistant', 'text': 'Oxide 0.6.'}])
        with mock.patch.object(localllm, 'ask', answers({'comment': 'x'}, {'kind': 'idea'})) as a, self.inline():
            self.assertEqual(server.local_comment(j), {'comment': None})
            server.app_notes_change({'action': 'add', 'text': 'n', 'kind': 'bug', 'auto_kind': True})
        self.assertEqual(a.seen, [])

    def test_prism_note_draft(self):
        j = make_job(chat=[{'role': 'user', 'text': 'oksidi azalt'}, {'role': 'assistant', 'text': 'Oxide 0.6.'}])
        with self.on(), mock.patch.object(localllm, 'ask', answers({'comment': 'Less oxide'})):
            self.assertEqual(server.local_comment(j), {'comment': 'Less oxide'})


if __name__ == '__main__':
    unittest.main()

