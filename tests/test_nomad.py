"""Nomad Sculpt link (app/nomad.py, 2026-12-08): framing, OBJ <-> mesh_full, the connection against a stand-in Nomad
on localhost (PROTOCOL.md: hello, pairing, texture, mesh_full / mesh_ack, request_mesh, request_selection, Send), and
"Open in Nomad" / "Use edit" in the app. Nomad itself never runs here. Same temp-folder safety as test_app."""
import os
import socket
import sys
import threading
import time
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402,F401  (redirects every app path into a temp folder before the app is imported)
from test_app import AppTest, RUNS, _TMP, make_job  # noqa: E402
import server  # noqa: E402
import nomad  # noqa: E402

CUBE = """o cube
v -1 -1 1
v 1 -1 1
v 1 1 1
v -1 1 1
v 0 2 0
vt 0 0
vt 1 0
vt 1 1
vt 0 1
vt 0.5 0.5
f 1/1 2/2 3/3 4/4
f 4/4 3/3 5/5
f 1/1 2/2 3/3 5/5 4/4
"""


def obj_file(text=CUBE, name='m.obj'):
    p = os.path.join(_TMP, name)
    with open(p, 'w') as f:
        f.write(text)
    return p


class Framing(unittest.TestCase):
    def test_round_trip_and_partial_frames(self):
        data = nomad.frame({'type': 'hello', 'x': 1}) + nomad.frame({'type': 'texture'}, b'\x89PNG')
        buf = bytearray(data[:10])
        self.assertEqual(nomad.unframe(buf), [])                              # incomplete: nothing yet
        buf += data[10:]
        got = nomad.unframe(buf)
        self.assertEqual(got, [({'type': 'hello', 'x': 1}, b''), ({'type': 'texture'}, b'\x89PNG')])
        self.assertEqual(buf, bytearray())

    def test_addresses(self):
        self.assertEqual(nomad.parse_host('192.168.1.20'), ('192.168.1.20', 48312))
        self.assertEqual(nomad.parse_host(' 10.0.0.5:5000 '), ('10.0.0.5', 5000))
        self.assertIsNone(nomad.parse_host(''))


class Meshes(unittest.TestCase):
    def test_obj_faces_are_tris_and_quads(self):
        m = nomad.read_obj(obj_file())
        self.assertEqual(m['positions'].shape, (5, 3))
        # a quad, a triangle and a pentagon fanned into three triangles
        self.assertEqual(m['faces'].tolist(), [[0, 1, 2, 3], [3, 2, 4, -1], [0, 1, 2, -1], [0, 2, 4, -1], [0, 4, 3, -1]])
        self.assertEqual(m['face_uv'][2].tolist(), [0, 1, 2, -1])

    def test_mesh_full_layout_and_round_trip(self):
        m = nomad.read_obj(obj_file())
        h, b = nomad.to_full(m, 'obj', 'mid', 'gid', 'rid', material=nomad.color_material('tid', 'a.png'))
        self.assertEqual(h['binary_size'], len(b))
        self.assertEqual((h['vertex_count'], h['face_count'], h['face_format'], h['coordinate_system']), (5, 5, 'int32x4', 'nomad_y_up'))
        self.assertEqual(h['texcoord_count'], 5)                              # welded: one index per distinct uv
        tc = np.frombuffer(b, '<f4', 10, h['texcoord_offset']).reshape(-1, 2)
        self.assertIn([0.0, 1.0], tc.tolist())                               # v flipped to Nomad's top-left origin
        self.assertEqual(h['material']['textures']['color']['texture_id'], 'tid')
        back = nomad.from_full(h, b)
        np.testing.assert_allclose(back['positions'], m['positions'])
        self.assertEqual(back['faces'].tolist(), m['faces'].tolist())
        for f in range(len(m['faces'])):                                     # every corner keeps its uv
            for k in range(4):
                if m['faces'][f][k] >= 0:
                    np.testing.assert_allclose(back['uv'][back['face_uv'][f][k]], m['uv'][m['face_uv'][f][k]], atol=1e-6)

    def test_world_matrix_and_obj_written_back(self):
        m = nomad.read_obj(obj_file())
        h, b = nomad.to_full(m, 'obj', 'mid', 'gid', 'rid')
        h['world_matrix'] = [2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 2, 0, 1, 0, 0, 1]   # scale 2, then x + 1 (column-major)
        back = nomad.from_full(h, b)
        np.testing.assert_allclose(back['positions'][0], [-1.0, -2.0, 2.0])
        out = os.path.join(_TMP, 'back.obj')
        nomad.write_obj(out, back, 'my obj')
        again = nomad.read_obj(out)
        np.testing.assert_allclose(again['positions'], back['positions'], atol=1e-5)
        self.assertEqual(again['faces'].tolist(), back['faces'].tolist())
        with open(out) as f:
            self.assertIn('\no my_obj\n', f.read())

    def test_without_uvs_and_ngon_corners(self):
        m = nomad.read_obj(obj_file('v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nv -1 1 0\nf 1 2 3 4 5\n', 'nouv.obj'))
        self.assertIsNone(m['uv'])
        h, b = nomad.to_full(m, 'n', 'a', 'b', 'c')
        self.assertNotIn('texcoord_count', h)
        # Nomad's own n-gon layout (§7.1.1): one pentagon as corners
        pos = m['positions'].tobytes()
        sizes = np.array([5], '<i4').tobytes()
        corners = np.arange(5, dtype='<i4').tobytes()
        hc = {'vertex_count': 5, 'face_count': 1, 'position_offset': 0, 'face_format': 'corners', 'corner_count': 5,
              'face_size_offset': len(pos), 'corner_vertex_offset': len(pos) + 4}
        back = nomad.from_full(hc, pos + sizes + corners)
        self.assertEqual(back['faces'].tolist(), [[0, 1, 2, -1], [0, 2, 3, -1], [0, 3, 4, -1]])
        self.assertIsNone(back['uv'])


class Match(unittest.TestCase):
    """The sculpted mesh against the one that was sent."""

    def setUp(self):
        self.low = nomad.read_obj(obj_file(CUBE.rsplit('f ', 1)[0]))         # a quad and a triangle over 5 points
        self.up = self.low['positions'] + np.array([0, 0.5, 0], 'f4')

    def test_same_order(self):
        pos, same = nomad.match(self.low, dict(self.low, positions=self.up))
        self.assertTrue(same)
        np.testing.assert_allclose(pos, self.up)

    def test_points_in_another_order_are_found_by_their_uv(self):
        order = np.array([3, 0, 4, 1, 2])                                    # new index -> old index
        back = np.argsort(order)
        faces = np.where(self.low['faces'] >= 0, back[self.low['faces']], -1).astype('<i4')
        pos, same = nomad.match(self.low, dict(self.low, positions=self.up[order], faces=faces))
        self.assertTrue(same)
        np.testing.assert_allclose(pos, self.up)

    def test_more_points_still_tell_the_move(self):
        more = dict(self.low, positions=np.vstack([self.up, [[9, 9, 9]]]).astype('<f4'),
                    faces=np.vstack([self.low['faces'], [[0, 1, 5, -1]]]).astype('<i4'),
                    uv=np.vstack([self.low['uv'], [[0.9, 0.1]]]).astype('<f4'),
                    face_uv=np.vstack([self.low['face_uv'], [[0, 1, len(self.low['uv']), -1]]]).astype('<i4'))
        pos, same = nomad.match(self.low, more)
        self.assertFalse(same)                                               # the maps fit, but it is another low
        np.testing.assert_allclose(pos, self.up)

    def test_a_remesh_does_not_match(self):
        self.assertIsNone(nomad.match(self.low, dict(self.low, faces=self.low['faces'][:1], uv=None, face_uv=None)))
        self.assertIsNone(nomad.match(self.low, dict(self.low, faces=self.low['faces'][::-1].copy(), uv=self.low['uv'] * 0.5)))


class FakeNomad:
    """A stand-in Nomad on localhost: pairs on the first hello, acks meshes, answers request_mesh for ids it knows,
    and answers request_selection with what `selection` holds."""

    def __init__(self, caps=('texture',)):
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        self.caps, self.got, self.meshes, self.selection, self.conn = list(caps), [], {}, [], None
        threading.Thread(target=self.serve, daemon=True).start()

    def send(self, h, b=b''):
        self.conn.sendall(nomad.frame(h, b))

    def serve(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            self.conn, buf = c, bytearray()
            try:
                while True:
                    d = c.recv(1 << 20)
                    if not d:
                        break
                    buf += d
                    for h, b in nomad.unframe(buf):
                        self.handle(h, b)
            except OSError:
                pass

    def handle(self, h, b):
        self.got.append(h)
        t = h['type']
        if t == 'hello':
            if h.get('pair_token') == 'tok1':
                self.send({'type': 'hello', 'protocol': 1, 'nomad_version': '2.x', 'capabilities': self.caps})
            else:
                self.send({'type': 'pairing_pending'})
                time.sleep(0.3)                                              # the user taps Accept
                self.send({'type': 'hello', 'protocol': 1, 'nomad_version': '2.x', 'capabilities': self.caps, 'pair_token': 'tok1'})
        elif t == 'mesh_full':
            self.meshes['nomad-' + h['mesh_id'][:4]] = (dict(h), b)
            self.send({'type': 'mesh_ack', 'mesh_id': 'nomad-' + h['mesh_id'][:4], 'request_id': h['request_id']})
        elif t == 'request_mesh':
            if h['link_id'] in self.meshes:
                mh, mb = self.meshes[h['link_id']]
                pos = np.frombuffer(mb, '<f4', mh['vertex_count'] * 3).copy() * 2      # "sculpted": twice as big
                self.send(dict(mh, mesh_id=h['link_id'], request_id=h['request_id']), pos.astype('<f4').tobytes() + mb[len(pos) * 4:])
            else:
                self.send({'type': 'error', 'message': 'unknown link', 'request_id': h['request_id']})
        elif t == 'request_selection':
            for mh, mb in self.selection:
                self.send(mh, mb)

    def close(self):
        self.srv.close()
        if self.conn:
            self.conn.close()


class Connection(unittest.TestCase):
    def setUp(self):
        self.nomad = FakeNomad()
        self.addCleanup(self.nomad.close)
        self.token, self.notes, self.sent = [''], [], []
        self.link = nomad.Link(lambda: self.token[0], lambda t: self.token.__setitem__(0, t),
                               host=lambda: '127.0.0.1:%d' % self.nomad.port, on_mesh=lambda *a: self.sent.append(a))
        self.addCleanup(self.link.close)
        self.mesh = nomad.read_obj(obj_file())

    def test_pairing_push_and_fetch(self):
        png = os.path.join(_TMP, 'albedo.png')
        with open(png, 'wb') as f:
            f.write(b'\x89PNG fake')
        mid = self.link.push(self.mesh, 'obj', 'abcd1234', 'g1', png, note=lambda: self.notes.append('approve'))
        self.assertEqual(mid, 'nomad-abcd')                                  # Nomad's id is the link id from then on
        self.assertEqual(self.token[0], 'tok1')                              # kept for silent reconnects
        self.assertEqual(self.notes, ['approve'])                            # the user was told to approve once
        kinds = [h['type'] for h in self.nomad.got]
        self.assertEqual(kinds, ['hello', 'texture', 'mesh_full'])           # the texture before its first use
        full = self.nomad.got[-1]
        self.assertEqual(full['material']['textures']['color']['texture_id'], self.nomad.got[1]['texture_id'])
        self.assertEqual(self.nomad.got[0]['client_name'], 'MenaProp')
        back = self.link.fetch(mid, 'obj')
        np.testing.assert_allclose(back['positions'], self.mesh['positions'] * 2)
        self.assertEqual(back['faces'].tolist(), self.mesh['faces'].tolist())
        self.assertEqual(self.link.status()['state'], 'on')

    def test_no_texture_to_a_nomad_without_it(self):
        self.nomad.caps = []
        self.token[0] = 'tok1'
        png = os.path.join(_TMP, 'albedo.png')
        with open(png, 'wb') as f:
            f.write(b'\x89PNG fake')
        self.link.push(self.mesh, 'obj', 'abcd1234', 'g1', png)
        self.assertEqual([h['type'] for h in self.nomad.got], ['hello', 'mesh_full'])
        self.assertNotIn('material', self.nomad.got[-1])

    def test_unknown_link_falls_back_to_the_selection(self):
        self.token[0] = 'tok1'
        h, b = nomad.to_full(self.mesh, 'obj', 'other', 'g', 'r')
        self.nomad.selection = [(h, b)]
        back = self.link.fetch('gone', 'obj')
        self.assertEqual(len(back['faces']), len(self.mesh['faces']))
        self.nomad.selection = [(dict(h, name='a'), b), (dict(h, name='b'), b)]
        with self.assertRaises(nomad.NomadError) as e:
            self.link.fetch('gone', 'obj')
        self.assertIn('select only', str(e.exception))

    def test_send_from_nomad_reaches_the_app(self):
        self.token[0] = 'tok1'
        self.link.ready(5)
        h, b = nomad.to_full(self.mesh, 'obj', 'nomad-abcd', 'g', 'r')
        h.pop('request_id')
        self.nomad.send(h, b)
        end = time.monotonic() + 5
        while not self.sent and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(self.sent[0][:2], ('nomad-abcd', 'obj'))

    def test_not_found_says_what_to_do(self):
        self.nomad.close()
        with mock.patch.object(nomad, 'RETRY', 0.1):
            with self.assertRaises(nomad.NomadError) as e:
                self.link.ready(0.5)
        self.assertIn('same Wi-Fi', str(e.exception))


class AppNomad(AppTest):
    def setUp(self):
        super().setUp()
        self.exe = os.path.join(_TMP, 'fake_tool.exe')
        open(self.exe, 'wb').close()
        self.cfg = {'runs': RUNS, 'blender': self.exe, 'painter': self.exe, 'zbrush': ''}
        for p in (mock.patch.object(server, 'config', side_effect=lambda: self.cfg),
                  mock.patch.object(server, 'NOMAD')):
            p.start()
            self.addCleanup(p.stop)
        self.link = server.NOMAD
        self.link.status.return_value = {'state': 'off', 'error': '', 'address': '', 'nomad': ''}

    def hd_job(self, **kw):
        j = make_job(**kw)
        open(os.path.join(j['out_dir'], 'obj_low.fbx'), 'wb').close()
        return j

    def test_state_and_refusals(self):
        j = self.hd_job()
        self.assertEqual(server.edit_state(j)['nomad'], {'file': False, 'new': False, 'linked': False})
        with self.assertRaises(ValueError) as e:
            server.edit_action(j, 'nomad', 'apply')
        self.assertIn('Open it in Nomad first', str(e.exception))
        self.cfg['blender'] = ''
        with self.assertRaises(ValueError) as e:
            server.edit_action(j, 'nomad', 'open')
        self.assertIn('Blender not found', str(e.exception))

    def test_open_sends_the_low_with_its_colour(self):
        j = self.hd_job()

        def fake_run(cmd, **kw):
            self.assertEqual(cmd[-1], '--uv')
            with open(cmd[cmd.index('--') + 2], 'w') as f:
                f.write(CUBE)
            return mock.Mock(returncode=0, stdout='OBJ 3\n', stderr='')
        self.link.push.return_value = 'nomad-xyz'
        with mock.patch.object(server.subprocess, 'run', side_effect=fake_run):
            server.EDIT_OPENING.add(j['id'])
            server.nomad_open_edit(j)
        args = self.link.push.call_args
        self.assertEqual(args[0][1], 'obj')
        self.assertTrue(args[0][4].endswith(os.path.join('substance', 'obj_AlbedoTransparency.png')))
        self.assertEqual(j['nomad']['mesh_id'], 'nomad-xyz')
        self.assertTrue(server.edit_state(j)['nomad']['new'])                # "Use edit" shows while it is in Nomad
        self.assertIn('Use edit', self.notes(j)[-1])
        self.assertNotIn(j['id'], server.EDIT_OPENING)
        self.link.push.side_effect = nomad.NomadError('Nomad was not found on the network.')
        with mock.patch.object(server.subprocess, 'run', side_effect=fake_run):
            server.nomad_open_edit(j)
        self.assertEqual(self.notes(j)[-1], 'Nomad was not found on the network.')

    def sent(self, j, text=CUBE):
        """The low as it was sent to Nomad (newer than the low: Blender does not make it again)."""
        p = server.edit_paths(j)
        os.makedirs(p['dir'], exist_ok=True)
        with open(p['nsrc'], 'w') as f:
            f.write(text)
        t = os.path.getmtime(os.path.join(j['out_dir'], 'obj_low.fbx')) + 5
        os.utime(p['nsrc'], (t, t))
        return p, nomad.read_obj(p['nsrc'])

    def test_use_edit_keeps_the_maps_or_bakes(self):
        j = self.hd_job(nomad={'mesh_id': 'nomad-xyz', 'geometry_id': 'g'})
        p, low = self.sent(j)
        self.link.fetch.return_value = dict(low, positions=low['positions'] + 0.1)
        for bake, kind in ((False, 'edit_nomad_keep'), (True, 'edit_nomad')):
            with mock.patch.object(server, 'schedule', return_value=True) as sch:
                server.nomad_apply(j, bake)
            self.assertEqual(sch.call_args[0][1], kind)
        self.assertEqual(self.link.fetch.call_args[0][:2], ('nomad-xyz', 'obj'))
        self.assertTrue(os.path.isfile(p['nobj']))
        self.link.fetch.return_value = dict(low, faces=low['faces'][:2], uv=None, face_uv=None)          # remeshed there
        with mock.patch.object(server, 'schedule', return_value=True) as sch:
            server.nomad_apply(j)
            sch.assert_not_called()                                          # never a bake the user did not choose
            self.assertEqual(self.notes(j)[-1], server.NOMAD_NEEDS_BAKE)
            server.nomad_apply(j, True)
            self.assertEqual(sch.call_args[0][1], 'edit_nomad')
        big = {'positions': np.zeros((3, 3), '<f4'), 'faces': np.zeros((server.NOMAD_MAX_FACES + 1, 4), '<i4'), 'uv': None, 'face_uv': None}
        self.link.fetch.return_value = big
        with mock.patch.object(server, 'schedule', return_value=True) as sch:
            server.nomad_apply(j)
        sch.assert_not_called()
        self.assertIn('Lower its resolution', self.notes(j)[-1])

    def test_a_send_from_nomad_is_kept_for_use_edit(self):
        j = self.hd_job(nomad={'mesh_id': 'nomad-xyz', 'geometry_id': 'g'}, edit={'nobj_made': 0})
        self.sent(j)
        with server.LOCK:
            server.JOBS.insert(0, j)
        self.addCleanup(lambda: j in server.JOBS and server.JOBS.remove(j))
        server.nomad_received('nomad-xyz', 'whatever', nomad.read_obj(obj_file()))
        self.assertIn('Nomad sent the sculpt', self.notes(j)[-1])
        self.link.fetch.side_effect = nomad.NomadError('lost')              # Nomad gone: the sent mesh is used
        with mock.patch.object(server, 'schedule', return_value=True) as sch:
            server.nomad_apply(j)
        self.assertEqual(sch.call_args[0][1], 'edit_nomad_keep')

    def run_sculpt(self, j, kind, mesh):
        nomad.write_obj(server.edit_paths(j)['nobj'], mesh, 'obj')
        with mock.patch.object(server, 'run_pipeline') as rp, mock.patch.object(server, 'version_snapshot', create=True), \
                mock.patch.object(server, 'nomad_low', return_value='moved.fbx'):
            server.run_edit(j, kind)
        return rp.call_args

    def test_run_edit_moves_the_low_and_the_hd_follows(self):
        j = self.hd_job(nomad={'mesh_id': 'n', 'geometry_id': 'g'}, edit={'nobj_made': 0, 'paint': {'t': 1}})
        p, low = self.sent(j)
        up = dict(low, positions=low['positions'] + np.array([0, 0.1, 0], 'f4'))
        self.assertEqual(self.run_sculpt(j, 'edit_nomad_keep', up)[1], {'moved_low': 'moved.fbx'})
        self.assertTrue(j['edit']['paint'])                                  # the painted maps stay with the maps
        first = j['edit']['follow']
        self.assertEqual(len(first), 1)                                      # remembered for a later bake
        self.assertEqual(j['edit']['mesh']['tool'], 'nomad')
        self.assertTrue(j['nomad'])                                          # still linked for the next round
        # the next sculpt, baked: one move from the low before the first to the low after the second
        nomad.write_obj(p['nsrc'], up, 'obj')
        up2 = dict(low, positions=low['positions'] + np.array([0, 0.3, 0], 'f4'))
        kw = self.run_sculpt(j, 'edit_nomad', up2)[1]
        self.assertEqual(kw['edit_low'], 'moved.fbx')
        self.assertEqual(len(kw['follow']), 1)
        self.assertEqual(kw['follow'][0][0], first[0][0])
        self.assertNotEqual(kw['follow'][0][1], first[0][1])                 # the first version's file is not written over
        end = nomad.read_obj(os.path.join(p['dir'], kw['follow'][0][1]))
        np.testing.assert_allclose(end['positions'], up2['positions'], atol=1e-5)
        self.assertNotIn('paint', j['edit'])
        # remeshed in Nomad: unwrapped again, the HD goes as far as the last sculpt, and the chat says so
        kw = self.run_sculpt(j, 'edit_nomad', {'positions': low['positions'], 'faces': low['faces'][:2], 'uv': None, 'face_uv': None})[1]
        self.assertEqual((kw['outside_low'], len(kw['follow'])), (p['nobj'], 1))
        self.assertIn('could not follow', j['chat'][-1]['text'])

    def test_a_remesh_is_never_taken_without_a_bake(self):
        j = self.hd_job(nomad={'mesh_id': 'n', 'geometry_id': 'g'}, edit={'nobj_made': 0})
        _, low = self.sent(j)
        self.assertIsNone(self.run_sculpt(j, 'edit_nomad_keep', dict(low, faces=low['faces'][:2], uv=None, face_uv=None)))
        self.assertEqual(j['status'], 'done')
        self.assertNotIn('mesh', j['edit'])

    def test_every_later_edit_bakes_from_the_hd_that_followed(self):
        j = self.hd_job(edit={'follow': [['b.obj', 'a.obj']]})
        p, _ = self.sent(j)
        src = os.path.join(j['out_dir'], 'source')
        os.makedirs(src, exist_ok=True)
        open(os.path.join(src, 'obj_high_src.glb'), 'wb').close()
        with self.assertRaises(server.EditRefused):                          # its files are gone: no bake from the old shape
            server.run_pipeline(j, edit_low='E.fbx')
        for f in ('a.obj', 'b.obj'):
            open(os.path.join(p['dir'], f), 'wb').close()
        with mock.patch.object(server.subprocess, 'Popen', return_value=test_app.PipeProc()) as po:
            server.run_pipeline(j, edit_low='E.fbx')
            cmd = po.call_args[0][0]
            self.assertEqual(cmd[cmd.index('--follow') + 1:][:2], [os.path.join(p['dir'], 'b.obj'), os.path.join(p['dir'], 'a.obj')])
            server.run_pipeline(j, moved_low='M.fbx')
            cmd = po.call_args[0][0]
            self.assertIn('--moved-low', cmd)
            self.assertNotIn('--follow', cmd)
        server.edit_after_run(j, 'pipeline')
        self.assertNotIn('follow', j['edit'])

    def test_an_automatic_run_unlinks_it(self):
        j = self.hd_job(nomad={'mesh_id': 'n', 'geometry_id': 'g'}, edit={'nobj_made': 0})
        server.edit_after_run(j, 'pipeline')
        self.assertFalse(j.get('nomad'))

    def test_address_setting(self):
        with self.assertRaises(ValueError):
            server.nomad_act({'action': 'set', 'host': 'a:b:c'})
        d = server.nomad_act({'action': 'set', 'host': '192.168.1.20'})
        self.assertEqual(d['host'], '192.168.1.20')
        server.nomad_token('tok1')
        self.assertEqual(server.nomad_token(), 'tok1')
        with open(server.SETTINGS, encoding='utf-8') as f:
            self.assertNotIn('tok1', f.read())                               # kept encrypted
        self.assertTrue(server.nomad_act({'action': 'status'})['paired'])
        self.assertFalse(server.nomad_act({'action': 'forget'})['paired'])


if __name__ == '__main__':
    unittest.main()
