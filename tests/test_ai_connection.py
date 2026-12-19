import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ai_connection
import codex_chat
from block_contracts import ContractError
from local_workspace import LOCAL_USER
from localization import language

KEY = 'sk-test-secret-key'


class ModelService:
    """Local stand-in for an OpenAI-compatible service."""
    def __init__(self):
        self.chat = (200, {'choices': [{'message': {'content': 'Готово.'}}]})
        self.models = (200, {'data': [{'id': 'model-a'}, {'id': 'models/model-b'}]})
        self.headers = {}
        self.requests = []

    def __enter__(self):
        service = self

        class Handler(BaseHTTPRequestHandler):
            def reply(self, status, value):
                raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header('Content-Length', str(len(raw)))
                for name, value in service.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                service.requests.append((self.path, dict(self.headers), None))
                self.reply(*service.models)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                service.requests.append((self.path, dict(self.headers), body))
                self.reply(*service.chat)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_port}/v1'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        service = ModelService()
        self.service = service.__enter__()
        self.addCleanup(service.__exit__)

    def connect(self, model='model-a', url=None):
        return ai_connection.save(self.root, {'provider': 'compatible', 'model': model,
                                              'base_url': url or self.service.url, 'api_key': KEY})

    def test_codex_switch_preserves_key_only_for_same_endpoint(self):
        self.connect()
        saved = ai_connection.save(self.root, {'provider': 'codex'})
        self.assertNotIn('api_key', saved)
        self.assertTrue(saved['has_key'])
        self.assertEqual(saved['provider'], 'codex')
        api = dict(provider='compatible', model='model-a', base_url=self.service.url, keep_key=True)
        ai_connection.save(self.root, api)
        self.assertEqual(ai_connection.config(self.root)['api_key'], KEY)
        ai_connection.save(self.root, {'provider': 'codex'})
        result = ai_connection.save(self.root, dict(api, base_url='https://example.org/v1'))
        self.assertFalse(result['has_key'])

    def check(self):
        return codex_chat.request(self.root, LOCAL_USER, {}, 'test')

    def failure(self):
        with self.assertRaises(ContractError) as error:
            self.check()
        self.assertEqual(error.exception.status, 502)
        return str(error.exception)

    def test_check_sends_a_real_request_to_the_model(self):
        self.connect()
        self.assertEqual(self.check(), {'ok': True, 'reply': 'Готово.'})
        path, headers, body = self.service.requests[0]
        self.assertEqual(path, '/v1/chat/completions')
        self.assertEqual(body['model'], 'model-a')
        self.assertEqual(headers['Authorization'], 'Bearer ' + KEY)
        # Some services block the default Python user agent before they look at the key.
        self.assertNotIn('python', headers['User-Agent'].lower())

    def test_check_passes_when_the_service_has_no_model_list(self):
        self.service.models = (404, {})
        self.connect()
        self.assertTrue(self.check()['ok'])

    def test_error_text_of_the_service_is_shown_without_the_key(self):
        self.connect()
        for reply in ({'error': {'message': f'Bad key {KEY}'}}, [{'error': {'message': f'Bad key {KEY}'}}],
                      {'error': f'Bad key {KEY}'}, {'detail': f'Bad key {KEY}'}):
            with self.subTest(reply=reply):
                self.service.chat = (401, reply)
                message = self.failure()
                self.assertIn('401', message)
                self.assertIn('Bad key ***. ', message)
                self.assertNotIn(KEY, message)

    def test_rate_limit_says_when_to_retry(self):
        self.connect()
        limit = 'Rate limit reached in organization `org_private`: Limit 8000, Used 3941. Please try again in {}.'
        for delay, header, expected in (('13.6425s', None, '14 с'), ('322.499999ms', None, '1 с'), ('7m12.5s', None, '8 мин'),
                                        ('1h2m', None, '62 мин'), ('5s', '30', '30 с')):
            with self.subTest(delay=delay, header=header):
                self.service.chat = (429, {'error': {'message': limit.format(delay)}})
                self.service.headers = {'Retry-After': header} if header else {}
                self.assertEqual(self.failure(), f'Сервис модели ограничивает частоту запросов. Повторите через {expected}.')

    def test_limit_messages_follow_the_interface_language(self):
        self.connect()
        token = language.set('en')
        self.addCleanup(language.reset, token)
        self.service.chat = (429, {'error': {'message': 'Please try again in 7m12.5s.'}})
        self.assertEqual(self.failure(), 'The model service limits request frequency. Try again in 8 min.')
        self.service.chat = (413, {'error': {'message': 'Requested 8752.'}})
        self.assertEqual(self.failure(), 'The request exceeds the model service limit. Choose a model or plan with a higher limit. Requested 8752.')

    def test_quota_error_without_a_delay_keeps_the_service_text(self):
        self.connect()
        self.service.chat = (429, {'error': {'message': 'You exceeded your current quota.'}})
        self.assertIn('HTTP 429: You exceeded your current quota.', self.failure())

    def test_oversized_request_explains_what_to_change(self):
        self.connect()
        self.service.chat = (413, {'error': {'message': 'Request too large: Limit 8000, Requested 8752.'}})
        message = self.failure()
        self.assertIn('Выберите модель или тариф с большим лимитом', message)
        self.assertIn('Requested 8752', message)

    def test_unreadable_error_body_still_reports_the_status(self):
        self.connect()
        for raw in (b'<html>blocked</html>', b'', b'\xff\xfe', b'[]', b'{"error":null}'):
            with self.subTest(raw=raw):
                self.service.chat = (403, raw)
                message = self.failure()
                self.assertIn('403', message)
                self.assertNotIn('<html>', message)

    def test_unknown_model_error_lists_available_models(self):
        self.service.chat = (404, {'error': {'message': 'No such model'}})
        self.connect('model-x')
        message = self.failure()
        self.assertIn('No such model', message)
        self.assertIn('model-a', message)
        self.connect('model-b')  # Listed with a «models/» prefix.
        self.assertNotIn('model-a', self.failure())

    def test_connection_errors_are_translated(self):
        self.service.chat = (404, {'error': {'message': 'No such model'}})
        self.connect('model-x')
        token = language.set('en')
        try:
            self.assertNotRegex(self.failure(), '[А-я]')
        finally:
            language.reset(token)

    def test_full_chat_address_is_reduced_to_the_base(self):
        for suffix in ('/chat/completions', '/chat/completions/', '/'):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.connect(url=self.service.url + suffix)['base_url'], self.service.url)


class ReplyTests(unittest.TestCase):
    def test_json_is_found_inside_a_model_reply(self):
        value = [{'question': 'Что в [1] и ```json```?', 'children': []}]
        text = json.dumps(value, ensure_ascii=False)
        for reply in (text, f'  {text}\n', f'```json\n{text}\n```', f'```\n{text}\n```', f'```JSON\n{text}\n```',
                      f'Вот вопросы [1]:\n```json\n{text}\n```\nУточнить?', f'Вопросы: {text} Готово.',
                      f'<think>Может, [] или {{"a": 1}}?</think>\n{text}', f'Думаю [].</think>{text}'):
            with self.subTest(reply=reply):
                self.assertEqual(ai_connection.decode(reply), value)
        self.assertEqual(ai_connection.decode('Черновик: {"target": {"text": "Цель"}}'), {'target': {'text': 'Цель'}})
        self.assertEqual(ai_connection.decode('Замечаний нет: []'), [])

    def test_missing_or_cut_json_is_rejected(self):
        for reply in ('', 'Не могу помочь.', 'Смотрите [1] и {пример}.',
                      '[{"question": "Кто?", "children": [{"question": "Где?", "children": []}]}, {"quest',
                      '{"target": {"text": "Цель", "answers": [], "cases": []}, "met'):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                ai_connection.decode(reply)

    def test_every_suggestion_accepts_text_around_json(self):
        from unittest.mock import patch
        import design_documents
        import metric_trees
        import problem_spaces
        import solution_spaces
        from local_workspace import Community

        metric = {**dict.fromkeys(metric_trees.FIELDS, ''), 'name': 'Выручка', 'children': []}
        # The model sees «answer» in the current tree and may repeat the field.
        question = {'question': 'Кто?', 'answer': 'Выдумка', 'children': []}
        sections = {**dict.fromkeys(design_documents.SECTIONS, ''), 'target': 'Цель'}
        with tempfile.TemporaryDirectory() as root:
            hub = Community(root)
            for module, target, action, body, reply, key in (
                (problem_spaces, 'codex_chat', 'suggest-questions',
                 {'title': 'Тема', 'request': 'Уточни', 'problem_tree': []}, [question], 'questions'),
                (metric_trees, 'metric_trees', 'suggest',
                 {'title': 'Тема', 'goal': 'Рост', 'request': 'Уточни', 'metrics': [], 'path': []}, [metric], 'metrics'),
                (design_documents, 'design_assistant', 'compose', {'title': 'Тема', 'sections': sections},
                 {'target': {'text': 'Цель', 'answers': [], 'cases': []}}, 'proposals'),
            ):
                text = 'Вот предложение:\n' + json.dumps(reply, ensure_ascii=False)
                with self.subTest(action=action), patch(target + '.standalone_answer', return_value=text):
                    result = module.request(hub, LOCAL_USER, body, action)
                    self.assertTrue(result[key])
                    if key == 'questions':
                        self.assertEqual(result[key], [{'question': 'Кто?', 'answer': '', 'children': []}])
            tree = '11111111-1111-4111-8111-111111111111'
            problem_spaces.request(hub, LOCAL_USER, {'id': tree, 'title': 'Тема', 'problem': 'Задача',
                                                     'problem_tree': [], 'revision': 0}, 'save')
            case = {**dict.fromkeys(solution_spaces.FIELDS, 'Текст'), 'evidence': []}
            with patch('solution_spaces.standalone_answer', return_value='Кейсы: ' + json.dumps([case])):
                self.assertTrue(solution_spaces.request(hub, LOCAL_USER, {'id': tree, 'request': 'Разбей'}, 'generate')['options'])


if __name__ == '__main__':
    unittest.main()
