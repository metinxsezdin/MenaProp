"""Nomad Sculpt link (2026-12-08): an object's low-poly to Nomad Sculpt (iPad, or Nomad on a desktop) and the sculpted
mesh back, over Nomad Link (github.com/stephomi/nomad-link, PROTOCOL.md, protocol 1).

Nomad is the server (TCP 48312 on the local network) and MenaProp a client: it finds Nomad by UDP broadcast and Bonjour
(the way the MIT examples' transport.py does), or at an address the user typed. The first connection waits for the
user's approval in Nomad; the pairing token Nomad then gives is kept (encrypted by the caller) so later
connections are silent.

What travels: positions, tris/quads and UVs (OBJ files on our side, Y up like Nomad), the base colour texture with the
mesh. Coming back: Nomad's mesh_full of the linked object (asked with request_mesh, or sent by the user with Send in
Nomad's Link tab), written as an OBJ. Live edits (mesh_delta, live_sync) are not followed: the app takes the finished
sculpt. numpy only."""
import hashlib
import json
import os
import queue
import select
import socket
import struct
import threading
import time
import uuid

import numpy as np

PORT = 48312
PROTOCOL = 1
VERSION = '1.0.0'
CLIENT = 'MenaProp'
# Nomad's Link tab shows Send / Get to a peer that answers selection transfers
CAPABILITIES = ['selection_transfer', 'session_config']
DISCOVERY = b'NOMAD_LINK_DISCOVER 1'
MDNS = ('224.0.0.251', 5353)
MDNS_SERVICE = b'_nomadlink._tcp.local'
MAX_JSON = 50 << 20
IDENTITY = [1.0 if i % 5 == 0 else 0.0 for i in range(16)]
RETRY = 4.0                 # seconds between connection attempts
GIVE_UP = 600.0             # stop looking for Nomad after this long without it (the next action starts again)
COLLECT = 0.8               # a selection transfer is one frame per mesh: wait this quiet gap for the rest


class NomadError(Exception):
    """Said to the user as it is."""


# ------------------------------------------------------------------ framing (PROTOCOL.md §1)
def frame(header, binary=b''):
    data = json.dumps(header, separators=(',', ':')).encode('utf-8')
    return struct.pack('!II', len(data), len(binary)) + data + binary


def unframe(buf):
    """Complete frames at the start of buf (a bytearray, consumed) -> [(header, binary)]."""
    out = []
    while len(buf) >= 8:
        jn, bn = struct.unpack_from('!II', buf)
        if jn > MAX_JSON:
            raise ValueError('Nomad sent a frame that is too large')
        end = 8 + jn + bn
        if len(buf) < end:
            break
        out.append((json.loads(bytes(buf[8:8 + jn]).decode('utf-8')), bytes(buf[8 + jn:end])))
        del buf[:end]
    return out


# ------------------------------------------------------------------ discovery (PROTOCOL.md §2)
def _mdns_query():
    name = b''.join(bytes((len(p),)) + p for p in MDNS_SERVICE.split(b'.')) + b'\x00'
    return struct.pack('!6H', 0, 0, 1, 0, 0, 0) + name + struct.pack('!HH', 12, 0x8001)   # PTR, unicast reply


def _skip_name(d, i):
    while i < len(d):
        n = d[i]
        if n == 0:
            return i + 1
        if n & 0xC0:
            return i + 2
        i += 1 + n
    raise ValueError('short name')


def _mdns_port(d):
    """The SRV port in an mDNS reply, or None."""
    try:
        qd, an = struct.unpack('!HH', d[4:8])
        rest = sum(struct.unpack('!HH', d[8:12]))
        i = 12
        for _ in range(qd):
            i = _skip_name(d, i) + 4
        for _ in range(an + rest):
            i = _skip_name(d, i)
            rtype, _c, _t, size = struct.unpack_from('!HHIH', d, i)
            i += 10
            if rtype == 33 and size >= 6:
                return struct.unpack_from('!H', d, i + 4)[0]
            i += size
    except (ValueError, IndexError, struct.error):
        pass
    return None


def discover(port=PORT, timeout=1.5):
    """(host, port) of a Nomad on the local network, or None (first reply wins)."""
    socks = []
    try:
        b = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        b.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        m = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        socks = [b, m]
        for s, payload, target in ((b, DISCOVERY, ('255.255.255.255', port)), (m, _mdns_query(), MDNS)):
            try:
                s.bind(('', 0))
                s.sendto(payload, target)
            except OSError:
                pass
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return None
            ready, _, _ = select.select(socks, [], [], left)
            for s in ready:
                try:
                    data, addr = s.recvfrom(4096)
                except OSError:
                    continue
                if s is m:
                    p = _mdns_port(data)
                    if p:
                        return addr[0], p
                    continue
                try:
                    r = json.loads(data.decode('utf-8'))
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get('type') == 'nomad_link':
                    return addr[0], int(r.get('port') or port)
    except OSError:
        return None
    finally:
        for s in socks:
            s.close()


def parse_host(text):
    """'192.168.1.20' / '192.168.1.20:48312' -> (host, port); '' -> None."""
    text = (text or '').strip()
    if not text:
        return None
    host, _, port = text.rpartition(':') if text.count(':') == 1 else (text, '', '')
    if not port.isdigit():
        host, port = text, ''
    return host, int(port) if port else PORT


# ------------------------------------------------------------------ meshes (OBJ <-> mesh_full, PROTOCOL.md §7.1)
def read_obj(path):
    """An OBJ -> {'positions' (n,3) f4, 'faces' (f,4) i4 (a triangle's 4th index -1, bigger faces fanned),
    'uv' (t,2) f4 or None (OBJ's v, origin at the bottom), 'face_uv' (f,4) i4 or None}."""
    pos, uvs, faces, fuv = [], [], [], []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            if line.startswith('v '):
                pos.append([float(x) for x in line.split()[1:4]])
            elif line.startswith('vt '):
                uvs.append([float(x) for x in line.split()[1:3]])
            elif line.startswith('f '):
                vi, ti = [], []
                for c in line.split()[1:]:
                    k = c.split('/')
                    v = int(k[0])
                    vi.append(v - 1 if v > 0 else len(pos) + v)
                    t = int(k[1]) if len(k) > 1 and k[1] else 0
                    ti.append(t - 1 if t > 0 else (len(uvs) + t if t < 0 else -1))
                if len(vi) < 3:
                    continue
                pieces = [list(range(len(vi)))] if len(vi) <= 4 else [[0, i, i + 1] for i in range(1, len(vi) - 1)]
                for p in pieces:
                    faces.append([vi[i] for i in p] + [-1] * (4 - len(p)))
                    fuv.append([ti[i] for i in p] + [-1] * (4 - len(p)))
    if not pos or not faces:
        raise NomadError('the mesh file has no faces')
    faces = np.array(faces, '<i4')
    fuv = np.array(fuv, '<i4')
    has_uv = bool(uvs) and bool((fuv[faces >= 0] >= 0).all())
    return {'positions': np.array(pos, '<f4'), 'faces': faces,
            'uv': np.array(uvs, '<f4') if has_uv else None, 'face_uv': fuv if has_uv else None}


def write_obj(path, mesh, name='mesh'):
    """The mesh dict (read_obj's shape) -> an OBJ, written next to its final name and then moved over it."""
    tmp = path + '.part'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# MenaProp: from Nomad Sculpt\no %s\n' % (''.join(c if c.isalnum() or c in '_-' else '_' for c in name) or 'mesh'))
        f.write(''.join('v %.6f %.6f %.6f\n' % tuple(p) for p in mesh['positions'].tolist()))
        f.write('s 1\n')                              # smooth: without it Blender reads every face as flat
        uv, fuv = mesh.get('uv'), mesh.get('face_uv')
        if uv is not None:
            f.write(''.join('vt %.6f %.6f\n' % tuple(t) for t in uv.tolist()))
        for i, face in enumerate(mesh['faces'].tolist()):
            n = 3 if face[3] < 0 else 4
            if uv is not None:
                f.write('f %s\n' % ' '.join('%d/%d' % (face[k] + 1, fuv[i][k] + 1) for k in range(n)))
            else:
                f.write('f %s\n' % ' '.join(str(face[k] + 1) for k in range(n)))
    os.replace(tmp, path)


def to_full(mesh, name, mesh_id, geometry_id, request_id, material=None):
    """read_obj's mesh -> (mesh_full header, binary): node-local = world (identity matrix), v flipped to Nomad's
    top-left origin and UVs welded (equal values share one index)."""
    positions, faces = mesh['positions'].astype('<f4'), mesh['faces'].astype('<i4')
    binary = bytearray(positions.tobytes())
    h = {'type': 'mesh_full', 'mesh_id': mesh_id, 'geometry_id': geometry_id, 'name': name,
         'vertex_count': len(positions), 'face_count': len(faces), 'coordinate_system': 'nomad_y_up',
         'world_matrix': list(IDENTITY), 'smooth_shading': True, 'live_sync': False, 'replace_topology': True,
         'request_id': request_id, 'position_offset': 0, 'position_format': 'float32x3',
         'face_offset': len(binary), 'face_format': 'int32x4'}
    binary += faces.tobytes()
    if mesh.get('uv') is not None:
        valid = faces >= 0
        corners = mesh['uv'][mesh['face_uv'][valid]].astype('<f4')
        corners[:, 1] = 1.0 - corners[:, 1]
        corners = np.ascontiguousarray(corners)
        keys, first, inv = np.unique(corners.view('<u8').reshape(-1), return_index=True, return_inverse=True)
        fuv = np.full(faces.shape, -1, '<i4')
        fuv[valid] = inv.reshape(-1)
        h.update(texcoord_count=len(keys), texcoord_offset=len(binary), texcoord_format='float32x2')
        binary += corners[first].astype('<f4').tobytes()
        h['face_uv_offset'] = len(binary)
        binary += fuv.tobytes()
    if material:
        h['material'] = material
    h['binary_size'] = len(binary)
    return h, bytes(binary)


def from_full(h, binary):
    """A mesh_full from Nomad -> read_obj's mesh, in world space (its world_matrix applied), v back to the bottom.
    Corner-format faces (n-gons) are fanned like read_obj does."""
    vn, fn = int(h['vertex_count']), int(h['face_count'])
    pos = np.frombuffer(binary, '<f4', vn * 3, int(h['position_offset'])).reshape(-1, 3).astype('f8')
    m = np.array(h.get('world_matrix') or IDENTITY, 'f8').reshape(4, 4, order='F')
    pos = (pos @ m[:3, :3].T + m[:3, 3]).astype('<f4')
    tc = int(h.get('texcoord_count') or 0)
    uv = np.frombuffer(binary, '<f4', tc * 2, int(h['texcoord_offset'])).reshape(-1, 2).copy() if tc else None
    if uv is not None:
        uv[:, 1] = 1.0 - uv[:, 1]
    if h.get('face_format', 'int32x4') == 'corners':
        sizes = np.frombuffer(binary, '<i4', fn, int(h['face_size_offset']))
        cn = int(h['corner_count'])
        cv = np.frombuffer(binary, '<i4', cn, int(h['corner_vertex_offset']))
        ct = np.frombuffer(binary, '<i4', cn, int(h['corner_texcoord_offset'])) if uv is not None else None
        faces, fuv, at = [], [], 0
        for s in sizes.tolist():
            idx = list(range(at, at + s))
            pieces = [idx] if s <= 4 else [[idx[0], idx[i], idx[i + 1]] for i in range(1, s - 1)]
            for p in pieces:
                faces.append([int(cv[i]) for i in p] + [-1] * (4 - len(p)))
                fuv.append(([int(ct[i]) for i in p] if ct is not None else [-1] * len(p)) + [-1] * (4 - len(p)))
            at += s
        faces, fuv = np.array(faces, '<i4').reshape(-1, 4), np.array(fuv, '<i4').reshape(-1, 4)
    else:
        faces = np.frombuffer(binary, '<i4', fn * 4, int(h['face_offset'])).reshape(-1, 4).copy()
        fuv = np.frombuffer(binary, '<i4', fn * 4, int(h['face_uv_offset'])).reshape(-1, 4).copy() if uv is not None else None
    if uv is not None and not (fuv[faces >= 0] >= 0).all():
        uv = fuv = None
    return {'positions': pos, 'faces': faces, 'uv': uv, 'face_uv': fuv if uv is not None else None}


def match(before, after):
    """Where the sculpt moved each vertex of the mesh that was sent: (positions in before's order, same) or None when
    they cannot be told apart from a new mesh (a remesh). same = after has just these vertices (no subdivision).
    The same faces in the same order are the same mesh; otherwise a vertex is found again by its UV, so a Nomad that
    orders vertices its own way, triangulates or subdivides still matches."""
    n = len(before['positions'])
    if len(after['positions']) == n and before['faces'].shape == after['faces'].shape and (before['faces'] == after['faces']).all():
        return after['positions'], True
    if before.get('uv') is None or after.get('uv') is None:
        return None
    at = {}                                             # uv on a fine grid -> the vertex there (-1: more than one)
    ok = after['faces'] >= 0
    grid = np.rint(after['uv'] * 1e5).astype('i8')
    for (u, v), i in zip(grid[after['face_uv'][ok]].tolist(), after['faces'][ok].tolist()):
        if at.setdefault((u, v), i) != i:
            at[(u, v)] = -1
    ok = before['faces'] >= 0
    grid = np.rint(before['uv'] * 1e5).astype('i8')
    to = [-1] * n
    for (u, v), i in zip(grid[before['face_uv'][ok]].tolist(), before['faces'][ok].tolist()):
        if to[i] < 0:
            near = {at[k] for k in ((u + a, v + b) for a in (0, -1, 1) for b in (0, -1, 1)) if k in at}
            if len(near) == 1:
                to[i] = near.pop()
    used = np.unique(before['faces'][before['faces'] >= 0])
    to = np.array(to)
    if (to[used] < 0).any() or len(np.unique(to[used])) != len(used):
        return None
    pos = before['positions'].copy()
    pos[used] = after['positions'][to[used]]
    return pos, len(after['positions']) == n


def color_material(texture_id, name):
    """The base colour texture on the object in Nomad (no transparency from its alpha, a matte look to sculpt on)."""
    return {'roughness': 0.6, 'metalness': 0.0, 'use_color_opacity_auto': False, 'use_color_opacity_value': False,
            'textures': {'color': {'texture_id': texture_id, 'name': name, 'projection': 'uv'}}}


# ------------------------------------------------------------------ the connection
class Link:
    """One connection to Nomad, in a thread that finds Nomad, connects and reconnects. token_get / token_set keep the
    pairing token; on_mesh(mesh_id, name, mesh) gets a mesh the user sent from Nomad (its Send button); on_request
    (mesh_id or '') is Nomad's Get. host() gives a typed address ('' = look for Nomad on the network)."""

    def __init__(self, token_get, token_set, host=lambda: '', on_mesh=None, on_request=None, log=None):
        self.token_get, self.token_set, self.host = token_get, token_set, host
        self.on_mesh, self.on_request, self.log = on_mesh, on_request, log or (lambda s: None)
        self.cv = threading.Condition()
        self.state, self.error, self.addr, self.peer = 'off', '', '', {}
        self.out = queue.Queue()
        self.thread, self.stop = None, threading.Event()
        self.replies = {}          # request_id -> header (mesh_ack / error)
        self.fulls = {}            # mesh_id or request_id -> (header, binary), asked for
        self.waiting = set()       # mesh_ids / request_ids a fetch waits for
        self.selection = None      # [(header, binary)] while a selection is being collected
        self.textures = set()      # texture ids Nomad has (this connection)
        self.until = 0.0

    # --- for the app
    def status(self):
        return {'state': self.state, 'error': self.error, 'address': self.addr, 'nomad': self.peer.get('nomad_version') or ''}

    def start(self):
        """Begin (or keep) looking for Nomad."""
        with self.cv:
            self.until = time.monotonic() + GIVE_UP
            if self.thread and self.thread.is_alive():
                return
            self.stop.clear()
            self.state, self.error = 'searching', ''
            self.thread = threading.Thread(target=self._run, name='Nomad link', daemon=True)
            self.thread.start()

    def close(self):
        self.stop.set()
        with self.cv:
            self.cv.notify_all()

    def ready(self, timeout, note=None):
        """Wait for a working connection; NomadError saying why not. note() is called once when Nomad asks the
        user to approve this PC (the wait then gets longer)."""
        self.start()
        end, told = time.monotonic() + timeout, False
        with self.cv:
            while self.state != 'on':
                if self.state == 'pairing' and not told:
                    told = True
                    end = max(end, time.monotonic() + 120)
                    if note:
                        self.cv.release()
                        try:
                            note()
                        finally:
                            self.cv.acquire()
                left = end - time.monotonic()
                if left <= 0:
                    break
                self.cv.wait(min(left, 0.5))
            if self.state == 'on':
                return
            if self.state == 'pairing':
                raise NomadError('Nomad is waiting for your approval: accept MenaProp in Nomad on the iPad, then try again.')
            raise NomadError('Nomad was not found on the network%s. In Nomad on the iPad open Files, the Link tab, and set Mode to Host; keep the iPad on the same Wi-Fi as this PC. '
                             'Still not found: type the iPad\'s address (iPad Settings, Wi-Fi, (i), IP Address) with the small button next to Open in Nomad.' % (
                ' (%s)' % self.error if self.error else ''))

    def send(self, header, binary=b''):
        self.out.put(frame(header, binary))

    def push(self, mesh, name, mesh_id, geometry_id, texture=None, timeout=180, note=None):
        """The mesh (read_obj's) to Nomad as one object; texture = a PNG path for its colour. Returns the id Nomad
        acknowledged the object under (its link id from then on)."""
        self.ready(30, note)
        material = None
        if texture and os.path.isfile(texture) and 'texture' in (self.peer.get('capabilities') or []):
            with open(texture, 'rb') as f:
                data = f.read()
            tid = hashlib.sha1(data).hexdigest()
            if tid not in self.textures:
                self.send({'type': 'texture', 'texture_id': tid, 'name': os.path.basename(texture), 'binary_size': len(data)}, data)
                self.textures.add(tid)
            material = color_material(tid, os.path.basename(texture))
        rid = uuid.uuid4().hex
        h, b = to_full(mesh, name, mesh_id, geometry_id, rid, material)
        self.send(h, b)
        r = self._reply(rid, timeout)
        if r.get('type') == 'error':
            raise NomadError('Nomad refused the mesh: %s' % (r.get('message') or 'no reason given'))
        return r.get('mesh_id') or mesh_id

    def fetch(self, mesh_id, name, timeout=90, note=None):
        """The linked object's current mesh from Nomad (read_obj's shape). When Nomad no longer knows the id (it was
        restarted), its selection is taken instead: the one object selected, or the one named like ours."""
        self.ready(20, note)
        rid = uuid.uuid4().hex
        with self.cv:
            self.waiting |= {mesh_id, rid}
        self.send({'type': 'request_mesh', 'request_id': rid, 'link_id': mesh_id})
        end = time.monotonic() + timeout
        with self.cv:
            while True:
                got = self.fulls.pop(mesh_id, None) or self.fulls.pop(rid, None)
                if got:
                    self.waiting -= {mesh_id, rid}
                    return from_full(*got)
                err = self.replies.pop(rid, None)
                if err and err.get('type') == 'error':
                    self.waiting -= {mesh_id, rid}
                    break
                if self.state != 'on':
                    self.waiting -= {mesh_id, rid}
                    raise NomadError('The connection to Nomad was lost; try again.')
                left = end - time.monotonic()
                if left <= 0:
                    self.waiting -= {mesh_id, rid}
                    raise NomadError('Nomad did not send the mesh back in time; try again.')
                self.cv.wait(min(left, 0.5))
        return self._from_selection(name, timeout)

    def _from_selection(self, name, timeout):
        with self.cv:
            self.selection = []
        self.send({'type': 'request_selection', 'request_id': uuid.uuid4().hex})
        end, quiet = time.monotonic() + timeout, None
        with self.cv:
            while True:
                if self.selection and quiet is None:
                    quiet = time.monotonic() + COLLECT
                now = time.monotonic()
                if (quiet and now >= quiet) or now >= end or self.state != 'on':
                    break
                self.cv.wait(0.2)
            got, self.selection = self.selection or [], None
        named = [g for g in got if (g[0].get('name') or '') == name]
        pick = named[0] if len(named) == 1 else got[0] if len(got) == 1 else None
        if not pick:
            raise NomadError('Nomad no longer knows this object (was it restarted?). Select it in Nomad (only it) and press Use edit again.'
                             if not got else 'Several objects are selected in Nomad: select only the one to bring back and press Use edit again.')
        return from_full(*pick)

    def _reply(self, rid, timeout):
        end = time.monotonic() + timeout
        with self.cv:
            while rid not in self.replies:
                if self.state != 'on':
                    raise NomadError('The connection to Nomad was lost; try again.')
                left = end - time.monotonic()
                if left <= 0:
                    raise NomadError('Nomad did not answer in time; try again.')
                self.cv.wait(min(left, 0.5))
            return self.replies.pop(rid)

    # --- the thread
    def _set(self, state, error=None):
        with self.cv:
            self.state = state
            if error is not None:
                self.error = error
            self.cv.notify_all()

    def _run(self):
        while not self.stop.is_set():
            if time.monotonic() > self.until:
                self._set('off')
                return
            target = parse_host(self.host())
            if not target:
                self._set('searching')
                target = discover()
            if not target:
                self._set('searching', 'no answer on the network')
                self.stop.wait(RETRY)
                continue
            self.addr = '%s:%d' % target
            try:
                self._session(target)
            except Exception as e:  # noqa: BLE001  every failure is shown and the thread tries again
                if not self.stop.is_set():
                    self.log('Nomad link: %s' % e)
                    self._set('lost', str(e)[:200])
            self.textures.clear()
            self.stop.wait(RETRY)
        self._set('off')

    def _session(self, target):
        self._set('connecting', '')
        s = socket.create_connection(target, timeout=5)
        try:
            s.setblocking(False)
            while not self.out.empty():            # nothing from an earlier connection is sent on a new one
                self.out.get_nowait()
            pending = bytearray(frame({'type': 'hello', 'protocol': PROTOCOL, 'pair_token': self.token_get() or '',
                                       'bridge_version': VERSION, 'client_name': CLIENT,
                                       'device_name': socket.gethostname().split('.')[0], 'capabilities': CAPABILITIES}))
            buf, ping = bytearray(), time.monotonic() + 15
            while not self.stop.is_set():
                if not pending and not self.out.empty():
                    pending += self.out.get_nowait()
                r, w, _ = select.select([s], [s] if pending else [], [], 0.2)
                if r:
                    data = s.recv(1 << 20)
                    if not data:
                        raise ConnectionError('Nomad closed the connection')
                    buf += data
                    for h, b in unframe(buf):
                        self._handle(h, b)
                if w and pending:
                    del pending[:s.send(pending)]
                if time.monotonic() > ping and self.state == 'on':
                    self.send({'type': 'ping'})
                    ping = time.monotonic() + 15
                if self.state == 'on':
                    self.until = max(self.until, time.monotonic() + GIVE_UP)
        finally:
            s.close()

    def _handle(self, h, b):
        t = h.get('type')
        if t == 'hello':
            if h.get('pair_token'):
                self.token_set(h['pair_token'])
            with self.cv:
                self.peer = h
            self._set('on', '')
        elif t == 'pairing_pending':
            self._set('pairing', '')
        elif t == 'ping':
            self.send({'type': 'pong'})
        elif t in ('mesh_ack', 'error'):
            if t == 'error':
                self.log('Nomad: %s' % (h.get('message') or 'error'))
            with self.cv:
                if h.get('request_id'):
                    self.replies[h['request_id']] = h
                self.cv.notify_all()
            if t == 'error' and not h.get('request_id') and self.state == 'pairing':
                self._set('lost', 'Nomad refused the connection: %s' % (h.get('message') or ''))
        elif t == 'mesh_full' and not h.get('live_sync'):
            mid, rid = h.get('mesh_id') or '', h.get('request_id') or ''
            with self.cv:
                if self.selection is not None:
                    self.selection.append((h, b))
                    self.cv.notify_all()
                    return
                key = mid if mid in self.waiting else rid if rid in self.waiting else None
                if key:
                    self.fulls[key] = (h, b)
                    self.cv.notify_all()
                    return
            if self.on_mesh:                           # the user pressed Send in Nomad
                try:
                    self.on_mesh(mid, h.get('name') or '', from_full(h, b))
                except Exception as e:  # noqa: BLE001
                    self.log('Nomad link: a mesh from Nomad was not used: %s' % e)
        elif t in ('request_mesh', 'request_selection') and self.on_request:
            threading.Thread(target=self.on_request, args=(h.get('link_id') or '',), daemon=True).start()
