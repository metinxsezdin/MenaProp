"""Notes (app/notes.py): changes to a list, the shared app notes file, what the object's Claude sees."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import notes  # noqa: E402


class NoteTests(unittest.TestCase):
    def test_add_edit_done_delete(self):
        n = notes.apply([], {'action': 'add', 'text': '  fix the hinge  ', 'kind': 'bug'}, 'PC / ece')
        self.assertEqual((n[0]['text'], n[0]['kind'], n[0]['done'], n[0]['by']), ('fix the hinge', 'bug', False, 'PC / ece'))
        self.assertEqual(notes.apply(n, {'action': 'add', 'text': 'x', 'kind': 'weird'}, 'a')[1]['kind'], 'note')
        nid = n[0]['id']
        n = notes.apply(n, {'action': 'edit', 'id': nid, 'text': 'fix the lid hinge'}, 'b')
        self.assertTrue(n[0]['edited'])
        n = notes.apply(n, {'action': 'done', 'id': nid, 'done': True}, 'b')
        self.assertTrue(n[0]['done'])
        self.assertEqual(notes.apply(n, {'action': 'delete', 'id': nid}, 'b'), [])
        for bad in ({'action': 'add', 'text': ' '}, {'action': 'add', 'text': 'x' * 2001}, {'action': 'done', 'id': 'nope'},
                    {'action': 'explode', 'id': nid}):
            with self.assertRaises(ValueError, msg=bad):
                notes.apply(n, bad, 'b')

    def test_the_file_is_read_again_before_each_change(self):
        p = os.path.join(tempfile.mkdtemp(prefix='menaprop_notes_'), 'shared', 'app_notes.json')
        notes.change(p, {'action': 'add', 'text': 'from computer A'}, 'A')
        other = notes.load(p) + [{'id': 'zz', 'text': 'from computer B', 'kind': 'idea', 'done': False, 'by': 'B', 't': 1}]
        import json
        with open(p, 'w', encoding='utf-8') as f:            # B wrote meanwhile
            json.dump({'notes': other}, f)
        out = notes.change(p, {'action': 'add', 'text': 'A again'}, 'A')
        self.assertEqual([x['text'] for x in out], ['from computer A', 'from computer B', 'A again'])
        self.assertEqual(notes.app_file('C:/app', None), os.path.join('C:/app', 'app_notes.json'))
        self.assertEqual(notes.app_file('C:/app', 'P:/shared'), os.path.join('P:/shared', 'app_notes.json'))

    def test_claude_sees_only_open_notes(self):
        n = [{'id': 'a', 'text': 'open one', 'kind': 'note', 'done': False, 'by': 'x'},
             {'id': 'b', 'text': 'done one', 'kind': 'note', 'done': True, 'by': 'x'}]
        self.assertEqual([x['text'] for x in notes.open_for_claude(n)], ['open one'])


if __name__ == '__main__':
    unittest.main()
