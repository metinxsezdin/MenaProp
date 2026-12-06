"""Credit balances in the top bar (app/credits.py): prices, the estimate, the Tripo sign-in and what is never stored.
No network: Tripo and Higgsfield are replaced."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402,F401  (redirects every app path into a temp folder before the app is imported)
import credits  # noqa: E402
import server  # noqa: E402

COOKIE = 'MTc5NjUzODM5MXxOd3dBTkZSTFRrNVJXa3hJVTFKWVZ6TkVSMHhMVVROSU4wZFJR'


class CreditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_cred_')
        self.patches = [mock.patch.object(credits, 'AUTH_FILE', os.path.join(self.tmp, 'tripo_auth.bin')),
                        mock.patch.object(credits.higgsfield_mcp, '_dpapi', lambda data, protect: data[::-1])]
        for p in self.patches:
            p.start()
        credits.STATE.update(tripo={}, higgsfield={})
        server.TRIPO_BASE.clear()
        if os.path.isfile(server.SETTINGS):
            os.remove(server.SETTINGS)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_prices(self):
        self.assertEqual(credits.price('tripo_candidate', 'p2-b1-c1-1000'), 100)
        self.assertEqual(credits.price('tripo_candidate', 'remesh-b3-c9-1500'), 5)
        self.assertEqual(credits.price('tripo_texture', 'detailed'), 20)
        self.assertEqual(credits.price('tripo_model'), 40)
        self.assertEqual(credits.price('hunyuan_model'), 0)

    def test_estimate_counts_only_tripo_steps_after_the_base(self):
        costs = [{'kind': 'tripo_model', 't': 100, 'credits': 40}, {'kind': 'tripo_texture', 't': 300, 'credits': 10},
                 {'kind': 'tripo_candidate', 't': 400, 'credits': 35}, {'kind': 'hunyuan_model', 't': 500, 'credits': 99},
                 {'kind': 'tripo_views', 't': 600}]
        self.assertEqual(credits.tripo_estimate({'value': 1000, 't': 200}, costs), (955, 45))
        self.assertEqual(credits.tripo_estimate(None, costs), (None, 0))

    def test_a_paid_step_records_its_reference_price(self):
        j = {'id': 'e' * 10, 'name': 'x', 'costs': []}
        with mock.patch.object(server, 'save_jobs', lambda: None), \
                mock.patch.object(server, 'COSTS_FILE', os.path.join(self.tmp, 'costs.json')):
            server.cost_add(j, 'tripo_candidate', key='p1-b1-c1-1500')
            server.cost_add(j, 'tripo_model', price=30)
        self.assertEqual([c['credits'] for c in j['costs']], [35, 30])

    def test_sign_in_accepts_the_value_or_the_cookie_line_and_keeps_it_out_of_settings(self):
        for bad in ('', 'short', 'has space ' * 5, 'x' * 5000):
            with self.assertRaises(ValueError):
                credits.tripo_sign_in(bad)
        self.assertFalse(credits.tripo_connected())
        with mock.patch.object(credits, 'tripo_live', lambda: 1234.0):
            self.assertEqual(server.credits_act({'action': 'tripo_signin', 'value': 'ory_kratos_session=%s; other=1' % COOKIE})['tripo']['connected'], True)
        self.assertEqual(credits._cookie(), COOKIE)
        with open(credits.AUTH_FILE, 'rb') as f:
            self.assertNotIn(COOKIE.encode(), f.read())                    # stored protected, not as plain text
        self.assertEqual(server.settings_get()['tripo_base']['value'], 1234.0)
        self.assertNotIn(COOKIE, json.dumps(server.settings_get()))
        self.assertNotIn(COOKIE, json.dumps(credits.public(server.tripo_base(), [])))

    def test_a_refused_sign_in_is_not_kept(self):
        def refuse():
            raise RuntimeError('Tripo did not accept the sign-in: paste a new one.')
        with mock.patch.object(credits, 'tripo_live', refuse):
            with self.assertRaises(ValueError):
                server.credits_act({'action': 'tripo_signin', 'value': COOKIE})
        self.assertFalse(credits.tripo_connected())

    def test_live_reading_parses_the_wallet(self):
        with open(credits.AUTH_FILE, 'wb') as f:
            f.write(COOKIE.encode()[::-1])
        seen = {}

        class R:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                return json.dumps(self.body).encode()

        def urlopen(req, timeout=None):
            seen['url'], seen['cookie'] = req.full_url, req.get_header('Cookie')
            return R({'code': 0, 'data': {'wallet': {'total_credit': 1520.5, 'expiring_credit': 20}, 'member': {'type': 'max'}}})
        with mock.patch.object(credits.urllib.request, 'urlopen', urlopen):
            self.assertEqual(credits.tripo_live(), 1520.5)
        self.assertEqual(seen['url'], credits.PAYMENT_URL)
        self.assertEqual(seen['cookie'], 'ory_kratos_session=' + COOKIE)
        st = credits.public(None, [])['tripo']
        self.assertEqual((st['live'], st['plan'], st['expiring']), (1520.5, 'max', 20.0))
        with mock.patch.object(credits.urllib.request, 'urlopen', lambda req, timeout=None: R({'code': 0, 'data': {'wallet': {}}})):
            with self.assertRaises(RuntimeError):
                credits.tripo_live()

    def test_typed_balance_and_bad_actions(self):
        r = server.credits_act({'action': 'tripo_set', 'value': '1,240'})
        self.assertEqual(r['tripo']['estimate'], 1240)
        for v in ('abc', '-5'):
            with self.assertRaises(ValueError):
                server.credits_act({'action': 'tripo_set', 'value': v})
        with self.assertRaises(ValueError):
            server.credits_act({'action': 'nope'})

    def test_higgsfield_balance_is_read_through_the_read_only_list(self):
        self.assertIn('balance', credits.higgsfield_mcp.READ)
        with mock.patch.object(credits.higgsfield_mcp, 'connected', lambda: True), \
                mock.patch.object(credits.higgsfield_mcp, 'call', lambda tool, args: {'credits': 525.57, 'subscription_plan_type': 'ultimate'}):
            self.assertEqual(credits.higgsfield_live(), 525.57)
            self.assertEqual(credits.public(None, [])['higgsfield']['plan'], 'ultimate')


if __name__ == '__main__':
    unittest.main()
