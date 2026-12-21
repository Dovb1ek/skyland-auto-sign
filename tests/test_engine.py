"""阶段 1 核心解耦离线测试：导入无副作用、无交互、无 exit、配置注入、推送兼容。"""

import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import community  # noqa: E402
import engine  # noqa: E402
import http_client  # noqa: E402
import push  # noqa: E402
import skyland  # noqa: E402

SKYLAND_ENV_KEYS = (
    'TOKEN', 'SKYLAND_TYPE', 'SKYLAND_COMMUNITY', 'SKYLAND_COMMENT',
    'SKYLAND_COMMENT_CHECK', 'SKYLAND_COMMENT_COUNT', 'SKYLAND_COMMENT_TEXTS',
    'SKYLAND_VIEW_COUNT', 'SKYLAND_LIKE_COUNT', 'SKYLAND_SHARE_COUNT',
    'EXIT_WHEN_FAIL', 'SC3_SENDKEY', 'SC3_UID', 'PUSHPLUS_TOKEN', 'TOPIC',
    'QMSG_TOKEN', 'QQ', 'BOT',
)


def clean_env():
    for key in SKYLAND_ENV_KEYS:
        os.environ.pop(key, None)


class TestImportAndTokenResolution(unittest.TestCase):
    def setUp(self):
        clean_env()
        self._orig_did = skyland.header_for_sign.get('dId')
        self._orig_login_did = skyland.header_login.get('dId')
        self._cwd = os.getcwd()

    def tearDown(self):
        clean_env()
        skyland.header_for_sign['dId'] = self._orig_did
        if self._orig_login_did is None:
            skyland.header_login.pop('dId', None)
        else:
            skyland.header_login['dId'] = self._orig_login_did
        os.chdir(self._cwd)

    def test_import_has_no_network_or_env_side_effect(self):
        code = (
            'import os, sys, types\n'
            'calls = []\n'
            'fake = types.ModuleType("SecuritySm")\n'
            'def get_d_id():\n'
            '    calls.append(1)\n'
            '    return "B-fake"\n'
            'fake.get_d_id = get_d_id\n'
            'sys.modules["SecuritySm"] = fake\n'
            'os.environ["TOKEN"] = "should-not-be-read-at-import"\n'
            f'sys.path.insert(0, {str(SRC)!r})\n'
            'import skyland\n'
            'assert calls == [], calls\n'
            'assert skyland.header_for_sign["dId"] == ""\n'
            'assert skyland.header_login.get("dId") is None\n'
            'print("IMPORT_OK")\n'
        )
        proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('IMPORT_OK', proc.stdout)

    def test_ensure_device_id_fetched_once(self):
        skyland.header_for_sign['dId'] = ''
        skyland.header_login.pop('dId', None)
        with mock.patch.object(skyland, 'get_d_id', return_value='B-test') as getter:
            self.assertEqual(skyland.ensure_device_id(), 'B-test')
            self.assertEqual(skyland.ensure_device_id(), 'B-test')
        self.assertEqual(getter.call_count, 1)
        self.assertEqual(skyland.header_login['dId'], 'B-test')
        self.assertEqual(skyland.header_for_sign['dId'], 'B-test')

    def test_ensure_device_id_failure_not_cached(self):
        skyland.header_for_sign['dId'] = ''
        skyland.header_login.pop('dId', None)
        with mock.patch.object(skyland, 'get_d_id', side_effect=RuntimeError('offline')):
            with self.assertRaises(RuntimeError):
                skyland.ensure_device_id()
        self.assertEqual(skyland.header_for_sign['dId'], '')
        self.assertNotIn('dId', skyland.header_login)

    def test_resolve_tokens_from_env_comma_without_input(self):
        os.environ['TOKEN'] = 'tok-a, tok-b ,tok-a,'
        with mock.patch('builtins.input', side_effect=AssertionError('must not read input')):
            tokens = skyland.resolve_tokens(allow_interactive=True)
        self.assertEqual(tokens, ['tok-a', 'tok-b'])

    def test_resolve_tokens_empty_without_interactive(self):
        with tempfile.TemporaryDirectory() as tmp:
            token_file = os.path.join(tmp, 'TOKEN.txt')
            with mock.patch.object(skyland, 'token_save_name', token_file):
                with mock.patch('builtins.input', side_effect=AssertionError('must not read input')):
                    self.assertEqual(skyland.resolve_tokens(allow_interactive=False), [])

    def test_login_expired_does_not_delete_token_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            token_file = os.path.join(tmp, 'TOKEN.txt')
            Path(token_file).write_text('tok-a\n', encoding='utf-8')
            skyland.header_for_sign['dId'] = 'B-test'
            skyland.http_local.token = 'sign-token'
            skyland.http_local.header = skyland.header.copy()
            resp = mock.Mock()
            resp.json.return_value = {'code': 1, 'message': '用户未登录'}
            with mock.patch.object(skyland, 'token_save_name', token_file):
                with mock.patch.object(skyland.requests, 'get', return_value=resp):
                    self.assertEqual(skyland.get_binding_list(), [])
            self.assertTrue(Path(token_file).exists())
            self.assertTrue(getattr(skyland.http_local, 'login_expired', False))


class FakeCommunityClient:
    """离线社区接口桩：记录调用并按路径返回固定响应。"""

    state = {}
    instances = []

    def __init__(self, cred_resp):
        self.cred_resp = cred_resp
        self.calls = []
        FakeCommunityClient.instances.append(self)

    def request(self, method, path, *, query=None, body=None, action=''):
        self.calls.append((method, path, query, body))
        st = FakeCommunityClient.state
        if path == '/api/v1/game':
            return {'list': [{'game': {'gameId': 3, 'name': '明日方舟：终末地'}, 'cates': [{'id': 11, 'kind': 20}]}]}
        if path == '/api/v1/score/ischeckin':
            return {'list': [{'gameId': 3, 'checked': True}]}
        if path == '/api/v1/score/tasks':
            return {'list': [{'gameId': 3, 'tasks': [{'id': 31, 'name': '发表评论', 'maxCount': st.get('total', 5)}]}]}
        if path == '/api/v1/score/daily-task':
            return {'list': [{'id': 31, 'gameId': 3, 'count': st.get('done', 0)}]}
        if path == '/api/v1/home/index':
            return {
                'list': [
                    {'item': {'id': str(6500000 + i), 'title': f'测试帖子{i}', 'userId': '9'},
                     'itemRel': {'like': False}}
                    for i in range(st.get('posts', 12))
                ],
                'pageToken': '', 'hasMore': False,
            }
        if path == '/api/v1/user':
            return {'user': {'id': '42'}}
        if path == '/api/v2/comment/list-by-item':
            return {'list': []}
        if path == '/api/v2/comment/submit':
            st.setdefault('submits', []).append(body)
            return {'comment': {'id': '1'}}
        return {}


class TestCommunityConfig(unittest.TestCase):
    def setUp(self):
        clean_env()
        FakeCommunityClient.state = {}
        FakeCommunityClient.instances = []
        patcher = mock.patch.object(community, '_Client', FakeCommunityClient)
        patcher.start()
        self.addCleanup(patcher.stop)
        sleep_patcher = mock.patch.object(community.time, 'sleep', return_value=None)
        sleep_patcher.start()
        self.addCleanup(sleep_patcher.stop)

    def tearDown(self):
        clean_env()

    def _run(self, config=None):
        ok, logs = community.run({'cred': 'c', 'token': 't'}, config=config)
        if not FakeCommunityClient.instances:
            return ok, logs, []
        client = FakeCommunityClient.instances[-1]
        submits = [c for c in client.calls if c[1] == '/api/v2/comment/submit']
        return ok, logs, submits

    def test_explicit_config_ignores_env(self):
        os.environ['SKYLAND_COMMENT_COUNT'] = '0'
        os.environ['SKYLAND_COMMUNITY'] = 'off'
        cfg = community.CommunityConfig(comment_count=5, view_count=1, like_count=1, share_count=1)
        ok, logs, submits = self._run(cfg)
        self.assertTrue(ok)
        self.assertEqual(len(submits), 5)
        self.assertTrue(any('评论 5/5' in line for line in logs))

    def test_done_progress_only_fills_remainder(self):
        FakeCommunityClient.state = {'done': 1}
        cfg = community.CommunityConfig(comment_count=5)
        ok, logs, submits = self._run(cfg)
        self.assertTrue(ok)
        self.assertEqual(len(submits), 4)
        self.assertTrue(any('本次最多再评论 4 条' in line for line in logs))
        self.assertTrue(any('评论 4/4' in line for line in logs))

    def test_done_full_skips_comment(self):
        FakeCommunityClient.state = {'done': 5}
        cfg = community.CommunityConfig(comment_count=5)
        ok, logs, submits = self._run(cfg)
        self.assertTrue(ok)
        self.assertEqual(submits, [])
        self.assertTrue(any('跳过评论' in line for line in logs))

    def test_disabled_config_no_requests(self):
        cfg = community.CommunityConfig(enabled=False)
        ok, logs, _ = self._run(cfg)
        # run 在构造客户端后即返回，不应发任何请求
        self.assertTrue(ok)
        self.assertEqual(logs, [])

    def test_comment_count_capped_at_5(self):
        cfg = community.CommunityConfig(comment_count=99)
        ok, logs, submits = self._run(cfg)
        self.assertTrue(ok)
        self.assertEqual(len(submits), 5)

    def test_env_config_still_works(self):
        os.environ['SKYLAND_COMMENT_COUNT'] = '2'
        os.environ['SKYLAND_COMMENT_TEXTS'] = '自定义文案一|自定义文案二'
        ok, logs, submits = self._run(None)
        self.assertTrue(ok)
        self.assertEqual(len(submits), 2)
        bodies = [c[3] for c in submits]
        texts = [b['document']['blockMap'][b['document']['blockIds'][0]]['text']['inlineElements'][0]['text']['text']
                 for b in bodies]
        self.assertEqual(set(texts), {'自定义文案一', '自定义文案二'})


class TestWorkflowCommunityConfig(unittest.TestCase):
    """工作流要把社区任务可选配置从同名 Secret / Variable 透传到运行环境。"""

    def test_workflow_forwards_community_switches(self):
        text = (ROOT / '.github' / 'workflows' / 'auto_sign.yaml').read_text(encoding='utf-8')
        names = (
            'SKYLAND_COMMUNITY', 'SKYLAND_COMMENT', 'SKYLAND_COMMENT_CHECK',
            'SKYLAND_VIEW_COUNT', 'SKYLAND_LIKE_COUNT', 'SKYLAND_SHARE_COUNT',
            'SKYLAND_COMMENT_COUNT', 'SKYLAND_COMMENT_TEXTS',
        )
        for name in names:
            expected = '{0}: ${{{{ secrets.{0} || vars.{0} }}}}'.format(name)
            self.assertIn(expected, text)


class TestKeepaliveWorkflow(unittest.TestCase):
    """保活工作流按月触发，并且只在保活任务上申请写权限。"""

    def test_keepalive_workflow(self):
        text = (ROOT / '.github' / 'workflows' / 'keepalive.yml').read_text(encoding='utf-8')
        self.assertIn("cron: '17 3 1 * *'", text)
        self.assertIn('workflow_dispatch:', text)
        self.assertIn('permissions:\n      contents: write', text)
        self.assertIn('git commit --allow-empty', text)
        self.assertIn('git push origin', text)
        main_text = (ROOT / '.github' / 'workflows' / 'auto_sign.yaml').read_text(encoding='utf-8')
        self.assertIn('permissions:\n  contents: read', main_text)
        self.assertNotIn('contents: write', main_text)


class TestEngine(unittest.TestCase):
    def setUp(self):
        clean_env()
        self._orig_did = skyland.header_for_sign.get('dId')

    def tearDown(self):
        clean_env()
        skyland.header_for_sign['dId'] = self._orig_did

    def test_options_from_env_defaults(self):
        opts = engine.options_from_env()
        self.assertTrue(opts.community_enabled)
        self.assertTrue(opts.comment_enabled)
        self.assertTrue(opts.comment_check_enabled)
        self.assertEqual(opts.comment_count, 5)
        self.assertEqual(opts.comment_texts, ())
        self.assertEqual((opts.view_count, opts.like_count, opts.share_count), (5, 10, 1))
        self.assertIsNone(opts.push)
        self.assertTrue(opts.exit_when_fail)

    def test_options_from_env_parse(self):
        os.environ.update({
            'SKYLAND_COMMUNITY': 'off',
            'SKYLAND_COMMENT': 'off',
            'SKYLAND_COMMENT_CHECK': 'off',
            'SKYLAND_COMMENT_COUNT': '3',
            'SKYLAND_COMMENT_TEXTS': 'a|b\nc|a',
            'SKYLAND_VIEW_COUNT': '2',
            'SKYLAND_LIKE_COUNT': '4',
            'SKYLAND_SHARE_COUNT': '0',
            'EXIT_WHEN_FAIL': 'off',
        })
        opts = engine.options_from_env()
        self.assertFalse(opts.community_enabled)
        self.assertFalse(opts.comment_enabled)
        self.assertFalse(opts.comment_check_enabled)
        self.assertEqual(opts.comment_count, 3)
        self.assertEqual(opts.comment_texts, ('a', 'b', 'c'))
        self.assertEqual((opts.view_count, opts.like_count, opts.share_count), (2, 4, 0))
        self.assertFalse(opts.exit_when_fail)

    def test_run_once_forwards_community_config_and_result(self):
        captured = {}

        def fake_run_tokens(tokens, community_config=None):
            captured['tokens'] = tokens
            captured['config'] = community_config
            return True, ['[明日方舟]签到成功']

        opts = engine.RunOptions(comment_count=99, comment_enabled=True, view_count=2,
                                 like_count=3, share_count=1, comment_texts=('x', 'y'),
                                 comment_check_enabled=False)
        with mock.patch.object(skyland, 'run_tokens', side_effect=fake_run_tokens):
            result = engine.run_once(['tok'], opts)

        self.assertTrue(result.success)
        self.assertEqual(result.all_logs, ['[明日方舟]签到成功'])
        self.assertTrue(result.started_at)
        self.assertGreaterEqual(result.duration_ms, 0)
        self.assertEqual(captured['tokens'], ['tok'])
        cfg = captured['config']
        self.assertEqual(cfg.comment_count, 5)  # 上限 5
        self.assertEqual((cfg.view_count, cfg.like_count, cfg.share_count), (2, 3, 1))
        self.assertFalse(cfg.comment_check)
        self.assertEqual(cfg.comment_texts, ('x', 'y'))

    def test_run_once_comment_disabled_sets_zero(self):
        captured = {}

        def fake_run_tokens(tokens, community_config=None):
            captured['config'] = community_config
            return True, []

        opts = engine.RunOptions(comment_enabled=False, comment_count=5)
        with mock.patch.object(skyland, 'run_tokens', side_effect=fake_run_tokens):
            engine.run_once(['tok'], opts)
        self.assertEqual(captured['config'].comment_count, 0)

    def test_run_once_push_only_when_explicit_config(self):
        with mock.patch.object(skyland, 'run_tokens', return_value=(True, ['x'])):
            with mock.patch.object(push, 'push') as push_mock:
                engine.run_once(['tok'], engine.RunOptions(push=None))
                push_mock.assert_not_called()

                engine.run_once(['tok'], engine.RunOptions(push={'SC3_SENDKEY': 'k'}))
                push_mock.assert_called_once_with(['x'], config={'SC3_SENDKEY': 'k'})

    def test_run_once_failure_and_exception(self):
        with mock.patch.object(skyland, 'run_tokens', return_value=(False, ['失败'])):
            result = engine.run_once(['tok'], engine.RunOptions())
        self.assertFalse(result.success)
        self.assertEqual(result.all_logs, ['失败'])

        with mock.patch.object(skyland, 'run_tokens', side_effect=RuntimeError('boom')):
            result = engine.run_once(['tok'], engine.RunOptions())
        self.assertFalse(result.success)
        self.assertIn('运行异常：boom', result.all_logs[0])

    def test_run_tokens_orchestration_and_dedupe(self):
        do_sign_logs = ['[明日方舟]角色A 签到成功']
        community_logs = ['[社区任务]检票：完成']
        seen_configs = []

        def fake_community_run(cred_resp, config=None):
            seen_configs.append(config)
            return True, community_logs

        cfg = community.CommunityConfig(comment_count=1)
        with mock.patch.object(skyland, 'get_cred_by_token', return_value={'cred': 'c', 'token': 't'}) as cred:
            with mock.patch.object(skyland, 'do_sign', return_value=(True, do_sign_logs)) as sign:
                with mock.patch.object(community, 'run', side_effect=fake_community_run):
                    success, logs = skyland.run_tokens(['tok1', 'tok1', 'tok2'], community_config=cfg)

        self.assertTrue(success)
        self.assertEqual(cred.call_count, 2)
        self.assertEqual(sign.call_count, 2)
        self.assertEqual(seen_configs, [cfg, cfg])
        self.assertEqual(logs, do_sign_logs + community_logs + do_sign_logs + community_logs)

    def test_run_tokens_empty_tokens_fails_without_network(self):
        with mock.patch.object(skyland, 'get_cred_by_token', side_effect=AssertionError('no request')):
            success, logs = skyland.run_tokens([], community_config=community.CommunityConfig())
        self.assertFalse(success)
        self.assertIn('未找到可用的账号 Token', logs[0])

    def test_main_exit_codes(self):
        import main as cli_main

        fake_result = engine.RunResult(success=False, all_logs=['x'])
        with mock.patch.object(cli_main.push, 'load_config_to_env'):
            with mock.patch.object(cli_main.skyland, 'resolve_tokens', return_value=['tok']):
                with mock.patch.object(cli_main.engine, 'run_once', return_value=fake_result):
                    with mock.patch.object(cli_main.push, 'push'):
                        with mock.patch.object(sys.stdin, 'isatty', return_value=False):
                            os.environ.pop('EXIT_WHEN_FAIL', None)
                            self.assertEqual(cli_main.main(), 1)
                            os.environ['EXIT_WHEN_FAIL'] = 'off'
                            self.assertEqual(cli_main.main(), 0)


class TestPushConfig(unittest.TestCase):
    def setUp(self):
        clean_env()

    def tearDown(self):
        clean_env()

    def test_get_value_explicit_config_does_not_fallback_to_env(self):
        from push._config import get_value

        os.environ['SC3_SENDKEY'] = 'env-key'
        self.assertEqual(get_value({'SC3_SENDKEY': 'dict-key'}, 'SC3_SENDKEY'), 'dict-key')
        self.assertEqual(get_value({}, 'SC3_SENDKEY'), '')
        self.assertEqual(get_value(None, 'SC3_SENDKEY'), 'env-key')

    def test_serverchan_explicit_config_only(self):
        from push import serverchan3

        os.environ['SC3_SENDKEY'] = 'env-key'
        with mock.patch.object(serverchan3.requests, 'post') as post:
            serverchan3.push_serverchan3(['line'], config={})
            post.assert_not_called()
            serverchan3.push_serverchan3(['line'], config={'SC3_SENDKEY': 'explicit-key'})
            post.assert_called_once()
            url = post.call_args[0][0]
            self.assertIn('explicit-key', url)
            self.assertNotIn('env-key', url)

    def test_serverchan_env_mode_still_works(self):
        from push import serverchan3

        os.environ['SC3_SENDKEY'] = 'env-key'
        resp = mock.Mock(status_code=200, text='ok')
        with mock.patch.object(serverchan3.requests, 'post', return_value=resp) as post:
            serverchan3.push_serverchan3(['line'])
        post.assert_called_once()
        self.assertIn('env-key', post.call_args[0][0])

    def test_serverchan_legacy_key_keeps_old_endpoint(self):
        from push import serverchan3

        resp = mock.Mock(status_code=200, text='ok')
        with mock.patch.object(serverchan3.requests, 'post', return_value=resp) as post:
            serverchan3.push_serverchan3(['line'], config={'SC3_SENDKEY': 'sctp12345tFAKEKEY'})
        post.assert_called_once()
        self.assertEqual(post.call_args[0][0], 'https://sctapi.ftqq.com/sctp12345tFAKEKEY.send')
        self.assertEqual(post.call_args.kwargs['json']['desp'], 'line')

    def test_serverchan_max_key_uses_uid_domain(self):
        from push import serverchan3

        key = 'scx-123456-FAKEKEY'
        resp = mock.Mock(status_code=200, text='{"code":0}')
        resp.json.return_value = {'code': 0}
        with mock.patch.object(serverchan3.requests, 'post', return_value=resp) as post:
            serverchan3.push_serverchan3(['line'], config={'SC3_SENDKEY': key})
        post.assert_called_once()
        self.assertEqual(post.call_args[0][0], f'https://123456.max.ft07.com/{key}.send')
        self.assertEqual(post.call_args.kwargs['json']['desp'], 'line')

    def test_serverchan_malformed_max_key_is_rejected_without_request(self):
        from push import serverchan3

        with mock.patch.object(serverchan3.requests, 'post') as post:
            with self.assertLogs(level='ERROR') as logs:
                serverchan3.push_serverchan3(['line'], config={'SC3_SENDKEY': 'scx-bad-key'})
        post.assert_not_called()
        self.assertTrue(any('格式无法识别' in msg for msg in logs.output))

    def test_serverchan_business_error_in_http_200_is_logged(self):
        from push import serverchan3

        resp = mock.Mock(status_code=200, text='{"code":10003,"error":"sendkey not found"}')
        resp.json.return_value = {'code': 10003, 'error': 'sendkey not found'}
        with mock.patch.object(serverchan3.requests, 'post', return_value=resp):
            with self.assertLogs(level='ERROR') as logs:
                serverchan3.push_serverchan3(['line'], config={'SC3_SENDKEY': 'scx-123456-FAKEKEY'})
        self.assertTrue(any('serverchan推送失败' in msg for msg in logs.output))

    def test_push_dispatches_with_config(self):
        pushers = getattr(push, '__available_pusher')
        with mock.patch.dict(pushers, {'serverchan3': mock.Mock(), 'pushplus': mock.Mock(), 'QMSG': mock.Mock()}):
            srv = pushers['serverchan3']
            plus = pushers['pushplus']
            qmsg = pushers['QMSG']
            push.push(['log'], config={'SC3_SENDKEY': 'k'})
        srv.assert_called_once_with(['log'], {'SC3_SENDKEY': 'k'})
        plus.assert_called_once_with(['log'], {'SC3_SENDKEY': 'k'})
        qmsg.assert_called_once_with(['log'], {'SC3_SENDKEY': 'k'})


class TestHttpClient(unittest.TestCase):
    def setUp(self):
        http_client.reset()

    def tearDown(self):
        http_client.reset()

    def test_default_timeout_preserved_for_unconfigured_requests(self):
        resp = mock.Mock()
        with mock.patch.object(http_client.requests, 'post', return_value=resp) as post:
            self.assertIs(http_client.post('https://example.test/x', json={'a': 1}), resp)
        self.assertEqual(post.call_args.kwargs['timeout'], http_client.DEFAULT_TIMEOUT)

    def test_blank_proxy_port_uses_direct_session_without_env_proxy(self):
        http_client.configure('')
        info = http_client.proxy_info()
        self.assertEqual(info['mode'], 'direct')
        self.assertTrue(info['direct'])
        self.assertFalse(info['proxyEnabled'])
        self.assertEqual(info['proxyPort'], '')
        session = http_client.new_session()
        self.assertFalse(session.trust_env)
        self.assertEqual(session.proxies, {})
        session.close()

        fake_response = mock.Mock()
        with mock.patch.object(http_client, '_session_for') as factory:
            factory.return_value.request.return_value = fake_response
            out = http_client.get('https://example.test/x')
        self.assertIs(out, fake_response)
        factory.assert_called_once_with('direct', '')
        args, kwargs = factory.return_value.request.call_args
        self.assertEqual(args[0], 'GET')
        self.assertEqual(args[1], 'https://example.test/x')
        self.assertEqual(kwargs['timeout'], http_client.DEFAULT_TIMEOUT)

    def test_proxy_port_uses_localhost_proxy_and_ignores_env_proxy(self):
        http_client.configure(' 7890 ')
        info = http_client.proxy_info()
        self.assertEqual(info['mode'], 'proxy')
        self.assertTrue(info['proxyEnabled'])
        self.assertTrue(info['proxyActive'])
        self.assertFalse(info['direct'])
        self.assertEqual(info['proxyPort'], '7890')

        session = http_client.new_session()
        self.assertFalse(session.trust_env)
        self.assertEqual(session.proxies, {
            'http': 'http://127.0.0.1:7890',
            'https': 'http://127.0.0.1:7890',
        })
        session.close()

        fake_response = mock.Mock()
        with mock.patch.object(http_client, '_session_for') as factory:
            factory.return_value.request.return_value = fake_response
            out = http_client.post('https://example.test/x', json={'a': 1})
        self.assertIs(out, fake_response)
        factory.assert_called_once_with('proxy', '7890')
        args, kwargs = factory.return_value.request.call_args
        self.assertEqual(args[0], 'POST')
        self.assertEqual(kwargs['timeout'], http_client.DEFAULT_TIMEOUT)

    def test_proxy_port_validation(self):
        self.assertEqual(http_client.normalize_proxy_port(None), '')
        self.assertEqual(http_client.normalize_proxy_port('   '), '')
        self.assertEqual(http_client.normalize_proxy_port(7890), '7890')
        self.assertEqual(http_client.normalize_proxy_port(' 7890 '), '7890')
        for bad in (0, 65536, -1, 'abc', '7890x', '١٢٣', True, [], 80000, '1.5'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError) as ctx:
                    http_client.normalize_proxy_port(bad)
                self.assertIn('代理端口', str(ctx.exception))
        http_client.configure('')
        original = http_client.proxy_info()
        with self.assertRaises(ValueError):
            http_client.configure('not-a-port')
        self.assertEqual(http_client.proxy_info(), original)

    def test_proxy_detection_does_not_expose_system_proxy_address(self):
        http_client.reset()
        with mock.patch.object(http_client.urllib_request, 'getproxies', return_value={
            'http': 'http://127.0.0.1:7897',
            'https': 'http://127.0.0.1:7897',
            'ftp': 'ftp://example.test',
        }):
            info = http_client.proxy_info()
            self.assertEqual(info['mode'], 'default')
            self.assertTrue(info['proxyDetected'])
            self.assertFalse(info['proxyActive'])
            self.assertEqual(info['proxies'], ['http', 'https'])
            self.assertNotIn('7897', str(info))

            http_client.configure('')
            direct = http_client.proxy_info()
            self.assertTrue(direct['direct'])
            self.assertTrue(direct['proxyDetected'])
            self.assertFalse(direct['proxyActive'])
            self.assertIn('已忽略系统/环境代理', http_client.network_summary())

            http_client.configure('7890')
            proxied = http_client.proxy_info()
            self.assertTrue(proxied['proxyEnabled'])
            self.assertEqual(proxied['proxyPort'], '7890')
            self.assertIn('127.0.0.1:7890', http_client.network_summary())

    def test_community_client_uses_configured_network_mode(self):
        http_client.configure('')
        client = community._Client({'cred': 'c', 'token': 't'})
        self.assertFalse(client.session.trust_env)
        self.assertEqual(client.session.proxies, {})
        client.session.close()

        http_client.configure('7890')
        proxied = community._Client({'cred': 'c', 'token': 't'})
        self.assertFalse(proxied.session.trust_env)
        self.assertEqual(proxied.session.proxies['https'], 'http://127.0.0.1:7890')
        proxied.session.close()


if __name__ == '__main__':
    unittest.main()
