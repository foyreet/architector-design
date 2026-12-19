import base64
import json
import os
from pathlib import Path
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import uuid
import wave

import interview_sessions
from design_server import DesignServer
from interview_store import InterviewStore
from interview_voice import SAMPLE_RATE
from mock_interview import STAGES


class GuidedInterviewTest(unittest.TestCase):
    def setUp(self):
        self.server = self.enterContext(DesignServer())
        self.materials = self.server.root / 'my materials'
        self.enterContext(patch.dict(os.environ, {'ARCHITECT_INTERVIEW_MATERIALS_DIR': str(self.materials)}))
        folder = self.materials / 'extracted/ML'
        folder.mkdir(parents=True)
        photos = self.materials / 'raw files'
        photos.mkdir()
        self.photo = photos / 'first photo.jpg'
        self.photo.write_bytes(b'local interview photo fixture')
        (photos / 'standalone.png').write_bytes(b'question photo fixture')
        (folder / 'README.md').write_text('## Feed ranking\n[A](a.md)\n[B](b.md)\n')
        (folder / 'a.md').write_text('# Feed ranking prompt\n\nSource: [Photo](../../raw%20files/first%20photo.jpg)\n'
                                    '\n## Question\nDesign a feed.\n\n## Answers\nPrivate reference label.\n')
        (folder / 'b.md').write_text('# Follow-up material\n\n## Transcription\nRetention.\n'
                                    '\n## Peripheral interface text\nUnrelated sidebar.\n')
        (folder.parent / 'one.md').write_text('# Individual prompt\n\n## Question\nDesign a queue.\n')

    def post(self, action, body=None):
        path = f'{self.server.origin}/api/interview-sessions/{action}'
        headers = {'Content-Type': 'application/json', 'X-Architect-Request': '1', 'X-Architect-Language': 'en'}
        with urlopen(Request(path, json.dumps(body or {}).encode(), headers), timeout=5) as response:
            return json.load(response)

    @staticmethod
    def model_reply(_root, prompt, _instructions, *, images):
        payload = json.loads(prompt)
        task = payload['task']
        if task == 'prepare':
            assert images
            return json.dumps({'title': 'Feed ranking', 'brief': 'Design a feed.',
                               'case_requirements': 'Assume 1,000 requests per second at peak.',
                               'interviewer_notes': 'Private interviewer facts.'})
        if task == 'clarify':
            replies = {'What is the peak request rate?': 'Assume 1,000 requests per second at peak.',
                       'Who is the feed for?': 'Readers of local news in the launch cities.',
                       'How fresh must the feed be?': 'Assume new articles should appear within five minutes.'}
            return json.dumps({'message': replies[payload['question']]})
        if task == 'answer':
            return json.dumps({'message': 'What trade-off would you make?'})
        stages = {key: {'criteria': {criterion: {'score': 1, 'feedback': 'Explain the decision.'}
                                    for criterion in stage['criteria']},
                        'summary': 'Some coverage.', 'next_step': 'Quantify the assumption.'}
                  for key, stage in STAGES.items()}
        return json.dumps({'summary': 'The design can be made more concrete.',
                           'priorities': ['Define the baseline.', 'Set a launch threshold.'], 'stages': stages})

    def test_start_with_compatible_api_and_photo(self):
        import ai_connection
        from test_ai_connection import ModelService

        service = self.enterContext(ModelService())
        ai_connection.save(self.server.root, {'provider': 'compatible', 'base_url': service.url, 'model': 'vision'})
        prepared = {'title': 'Feed', 'brief': 'Rank articles', 'case_requirements': 'Local news',
                    'interviewer_notes': 'Private'}
        service.chat = (200, {'choices': [{'message': {'content': json.dumps(prepared)}}]})
        q = next(item for item in self.post('bank')['questions'] if item['kind'] == 'ml')
        session = self.post('start', {'id': str(uuid.uuid4()), 'question': q['id'], 'followups': 2})['session']
        self.assertEqual(session['question']['brief'], 'Rank articles')
        text, image = service.requests[-1][2]['messages'][1]['content']
        self.assertEqual(json.loads(text['text'])['task'], 'prepare')
        self.assertEqual(image['image_url']['url'], 'data:image/jpeg;base64,' +
                         base64.b64encode(self.photo.read_bytes()).decode())
        service.chat = (200, {'choices': [{'message': {'content': '{"message":"Which metric?"}'}}]})
        updated = self.post('answer', {'id': session['id'], 'revision': 1, 'text': 'Rank by relevance.'})
        self.assertEqual(updated['session']['rounds'][0][-1]['text'], 'Which metric?')
        self.assertIsInstance(service.requests[-1][2]['messages'][1]['content'], str)

    def test_bank_groups_notes_and_indexes_photos_without_returning_solutions(self):
        questions = self.post('bank')['questions']
        local = [item for item in questions if item['kind'] != 'built-in']
        self.assertEqual([(item['kind'], item['notes'], item['photos']) for item in local],
                         [('ml', 2, 1), ('note', 1, 0), ('photo', 0, 1)])
        self.assertEqual(local[0]['prompt'], 'Design a feed.')
        self.assertNotIn('Private reference label', json.dumps(local))

    @patch('interview_sessions.standalone_answer')
    def test_folder_picker_persists_and_uses_the_selected_bank(self, model):
        alternate = self.server.root / 'alternate materials'
        (alternate / 'extracted').mkdir(parents=True)
        (alternate / 'Zoo').mkdir()
        (alternate / '.hidden').mkdir()
        (alternate / 'extracted/one.md').write_text('# Alternate prompt\n\n## Question\nDesign a search index.\n')
        (alternate / 'ignore.txt').write_text('File names are not listed by the picker.')
        default = self.post('bank')
        self.assertFalse(default['custom_folder'])
        self.assertEqual(self.post('browse-folders')['path'], str(self.materials.resolve()))
        folders = self.post('browse-folders', {'path': str(alternate)})
        self.assertEqual(folders['parent'], str(alternate.parent.resolve()))
        self.assertEqual([folder['name'] for folder in folders['folders']], ['extracted', 'Zoo'])

        chosen = self.post('set-folder', {'path': folders['path']})
        self.assertTrue(chosen['custom_folder'])
        self.assertTrue(chosen['folder_available'])
        self.assertEqual(chosen, self.post('bank'))
        questions = [item for item in chosen['questions'] if item['kind'] != 'built-in']
        self.assertEqual([item['title'] for item in questions], ['Alternate prompt'])
        previous = next(item for item in default['questions'] if item['kind'] == 'note')
        self.assertEqual(previous['id'], questions[0]['id'])

        start = {'id': str(uuid.uuid4()), 'question': previous['id'], 'followups': 2}
        with self.assertRaises(HTTPError) as stale:
            self.post('start', {**start, 'materials_path': default['path']})
        self.assertEqual(stale.exception.code, 409)
        model.assert_not_called()
        model.return_value = json.dumps({'title': 'Alternate prompt', 'brief': 'Design a search index.',
                                         'case_requirements': 'Assume an internal tool.',
                                         'interviewer_notes': 'Discuss indexing and querying.'})
        session = self.post('start', {**start, 'materials_path': chosen['path']})['session']
        self.assertEqual(session['question']['title'], 'Alternate prompt')
        self.assertIn('Design a search index.', json.loads(model.call_args.args[1])['reference_material'])

        for action in ('browse-folders', 'set-folder'):
            with self.subTest(action=action), self.assertRaises(HTTPError) as invalid:
                self.post(action, {'path': str(alternate / 'ignore.txt')})
            self.assertEqual(invalid.exception.code, 400)
        self.assertEqual(chosen, self.post('bank'))
        moved = alternate.rename(alternate.with_name('moved materials'))
        missing = self.post('bank')
        self.assertFalse(missing['folder_available'])
        self.assertTrue(missing['custom_folder'])
        self.assertTrue(all(item['kind'] == 'built-in' for item in missing['questions']))
        self.assertEqual(self.post('browse-folders')['path'], str(alternate.parent.resolve()))
        alternate.symlink_to(moved, target_is_directory=True)
        self.assertEqual(self.post('bank'), missing)
        self.assertEqual(self.post('set-folder', {'path': None}), default)
        self.assertEqual(self.post('bank'), default)

    @patch('interview_sessions.standalone_answer', side_effect=model_reply)
    def test_interview_uses_private_materials_and_evaluates_all_followup_answers(self, model):
        question = self.post('bank')['questions'][0]['id']
        for count in (2, 3):
            with self.subTest(followups=count):
                session_id = str(uuid.uuid4())
                start_data = {'id': session_id, 'question': question, 'followups': count}
                session = self.post('start', start_data)['session']
                source = json.loads(model.call_args.args[1])['reference_material']
                self.assertIn('Private reference label', source)
                self.assertNotIn('Unrelated sidebar', source)
                self.assertEqual(model.call_args.kwargs['images'], (self.photo.resolve(),))
                self.assertNotIn('reference', session)
                self.assertNotIn('case_requirements', session)
                self.assertEqual(self.post('start', start_data)['session'], session)

                def turn(action, **body):
                    return self.post(action, {'id': session_id, 'revision': session['revision'], **body})['session']

                with self.assertRaises(HTTPError) as early:
                    turn('review')
                self.assertEqual(early.exception.code, 409)
                calls = model.call_count
                with self.assertRaises(HTTPError) as no_report:
                    turn('discuss', text='Why did I lose points?')
                self.assertEqual(no_report.exception.code, 409)
                self.assertEqual(model.call_count, calls)
                session = turn('clarify', text='What is the peak request rate?')
                self.assertEqual([turn['kind'] for turn in session['rounds'][0]], ['clarification', 'requirement'])
                first_exchange = session['rounds'][0]
                payload = json.loads(model.call_args.args[1])
                self.assertEqual(payload['case_requirements'], first_exchange[1]['text'])
                self.assertEqual(payload['previous_clarifications'], [])
                self.assertNotIn('Private interviewer facts.', json.dumps(payload))
                self.assertNotIn('private_reference', payload)

                for index in range(len(STAGES)):
                    for number in range(count + 1):
                        previous = session['revision']
                        session = turn('answer', text=f'Candidate answer {index}, turn {number}.')
                        if number == 0:
                            with self.assertRaises(HTTPError) as stale:
                                self.post('answer', {'id': session_id, 'revision': previous, 'text': 'Stale duplicate'})
                            self.assertEqual(stale.exception.code, 409)
                            if index == 0:
                                self.assertEqual(json.loads(model.call_args.args[1])['private_reference'],
                                                 'Private interviewer facts.')
                                session = turn('clarify', text='Who is the feed for?')
                                payload = json.loads(model.call_args.args[1])
                                self.assertEqual(payload['question'], 'Who is the feed for?')
                                self.assertEqual(payload['previous_clarifications'], first_exchange)
                                with self.assertRaises(HTTPError) as pending:
                                    turn('next')
                                self.assertEqual(pending.exception.code, 409)
                    if index == 0:
                        session = turn('clarify', text='How fresh must the feed be?')
                        self.assertEqual(session['rounds'][0][-1]['text'],
                                         'Assume new articles should appear within five minutes.')
                        self.assertEqual(self.post('get', {'id': session_id})['session'], session)
                    round_ = session['rounds'][index]
                    self.assertEqual(sum(item['kind'] == 'follow_up' for item in round_), count)
                    self.assertEqual(sum(item['kind'] == 'answer' for item in round_), count + 1)
                    if index < len(STAGES) - 1:
                        session = turn('next')
                    if index == 0:
                        calls = model.call_count
                        with self.assertRaises(HTTPError) as later:
                            turn('clarify', text='Can I ask about requirements here?')
                        self.assertEqual(later.exception.code, 409)
                        self.assertEqual(model.call_count, calls)

                session = turn('review')
                transcript = json.loads(model.call_args.args[1])['transcript']
                self.assertEqual(list(transcript), list(STAGES))
                self.assertIn('Candidate answer 4, turn ' + str(count), json.dumps(transcript))
                self.assertEqual(session['report']['score'], 16)
                self.assertEqual(session['report']['max_score'], 32)
                self.assertEqual(list(session['report']['stages']), list(STAGES))
                self.assertEqual(self.post('get', {'id': session_id})['session'], session)
                history = self.post('history')['sessions']
                self.assertEqual(history[0]['id'], session_id)
                self.assertEqual((history[0]['score'], history[0]['max_score']), (16, 32))
                self.assertNotIn('reference', history[0])

    @patch('interview_sessions.standalone_answer', side_effect=model_reply)
    def test_failed_followup_keeps_the_round_retriable(self, model):
        question = self.post('bank')['questions'][0]['id']
        session_id = str(uuid.uuid4())
        self.post('start', {'id': session_id, 'question': question, 'followups': 2})
        candidate = {'id': session_id, 'revision': 1, 'text': 'Explain the feed constraints.'}
        with patch.object(interview_sessions, 'standalone_answer', return_value='{}'):
            with self.assertRaises(HTTPError) as bad_reply:
                self.post('answer', candidate)
        self.assertEqual(bad_reply.exception.code, 502)
        self.assertEqual(self.post('get', {'id': session_id})['session']['rounds'][0], [])
        session = self.post('answer', candidate)['session']
        self.assertEqual(len(session['rounds'][0]), 2)

    @patch('interview_sessions.standalone_answer', side_effect=model_reply)
    def test_diagram_uses_candidate_context_without_advancing_the_interview(self, model):
        session_id = str(uuid.uuid4())
        question = self.post('bank')['questions'][0]['id']
        self.post('start', {'id': session_id, 'question': question, 'followups': 2})
        session = self.post('answer', {'id': session_id, 'revision': 1, 'text': 'The request goes to the ranker.'})['session']
        history = self.post('history')

        draft = 'Log ranked impressions.'
        initial = 'flowchart LR\n    Feed --> Ranker'
        model.side_effect = None
        model.return_value = json.dumps({'mermaid': f'```mermaid\n{initial}\n```'})
        self.assertEqual(self.post('diagram', {'id': session_id, 'draft': draft}), {'mermaid': initial})
        payload = json.loads(model.call_args.args[1])
        self.assertEqual((payload['task'], payload['case'], payload['current_stage']), ('diagram', 'Design a feed.', 'problem'))
        self.assertEqual(payload['transcript']['problem'], session['rounds'][0])
        self.assertEqual(payload['draft'], draft)
        self.assertEqual(payload['prompt'], '')
        self.assertNotIn('Private interviewer facts.', json.dumps(payload))
        self.assertNotIn('private_reference', payload)
        self.assertEqual(model.call_args.kwargs, {'images': ()})

        revised = initial + '\n    Ranker --> Logs'
        model.return_value = json.dumps({'mermaid': revised})
        self.assertEqual(self.post('diagram', {'id': session_id, 'prompt': 'Add an impression log.', 'mermaid': initial}),
                         {'mermaid': revised})
        payload = json.loads(model.call_args.args[1])
        self.assertEqual((payload['prompt'], payload['mermaid']), ('Add an impression log.', initial))
        self.assertEqual(self.post('get', {'id': session_id})['session'], session)
        self.assertEqual(self.post('history'), history)

    def test_flowchart_labels_with_parentheses_are_quoted(self):
        for source, expected in (
            ('flowchart TD\n A[Метки (30 с)] --> B[Модель]', 'flowchart TD\n A["Метки (30 с)"] --> B[Модель]'),
            ('graph LR\n A{Готово (p95)?} -->|да (5 %)| B', 'graph LR\n A{"Готово (p95)?"} -->|"да (5 %)"| B'),
            ('flowchart TD\n subgraph S[Обучение (офлайн)]\n A --> B\n end', 'flowchart TD\n subgraph S["Обучение (офлайн)"]\n A --> B\n end'),
        ):
            with self.subTest(source=source):
                self.assertEqual(interview_sessions.quote_labels(source), expected)
        for source in ('flowchart TD\n A["Метки (30 с)"] --> B[(База)] --> C([Старт]) --> D[[Блок]] --> E{{Шаг}}',
                       'sequenceDiagram\n A->>B: запрос [id (1)]'):
            with self.subTest(source=source):
                self.assertEqual(interview_sessions.quote_labels(source), source)

    @patch('interview_sessions.standalone_answer', side_effect=model_reply)
    def test_diagram_rejects_invalid_inputs_and_embedded_content(self, model):
        session_id = str(uuid.uuid4())
        question = self.post('bank')['questions'][0]['id']
        self.post('start', {'id': session_id, 'question': question, 'followups': 2})
        calls = model.call_count
        for invalid in ({'id': str(uuid.uuid4())}, {'prompt': []}, {'mermaid': 'x' * 12_001}):
            with self.subTest(fields=tuple(invalid)), self.assertRaises(HTTPError) as error:
                self.post('diagram', {'id': session_id, **invalid})
            self.assertEqual(error.exception.code, 404 if 'id' in invalid else 400)
        self.assertEqual(model.call_count, calls)

        model.side_effect = None
        for reply in ('', 'This is not Mermaid.', 'flowchart LR\n    A --> B\n   ```\nOther Markdown',
                      'flowchart LR\n    A --> B; click A call callback()',
                      'flowchart LR\n    A["<img src=x>"] --> B',
                      'flowchart LR\n    A --> B\n%%{init: {securityLevel: "loose"}}%%'):
            with self.subTest(reply=reply), self.assertRaises(HTTPError) as error:
                model.return_value = json.dumps({'mermaid': reply})
                self.post('diagram', {'id': session_id})
            self.assertEqual(error.exception.code, 502)

    def test_legacy_interview_is_migrated_to_sqlite_and_stays_editable(self):
        session_id = str(uuid.uuid4())
        folder = self.server.root / 'workspace/interviews'
        folder.mkdir(parents=True)
        legacy = folder / (session_id + '.json')
        session = {'id': session_id, 'revision': 2, 'language': 'en', 'followups': 2, 'stage': 0,
                   'question': {'id': 'news', 'title': 'Prior interview'}, 'reference': 'Private model notes.',
                   'rounds': [[{'kind': 'answer', 'text': f'Response {index}'} for index in range(3)]] + [[] for _ in range(4)],
                   'report': None}
        legacy.write_text(json.dumps(session), encoding='utf-8')

        history = self.post('history')['sessions']
        self.assertEqual([(item['id'], item['title'], item['score']) for item in history],
                         [(session_id, 'Prior interview', None)])
        self.assertTrue((folder / 'sessions.sqlite3').is_file())
        with patch('interview_sessions.standalone_answer') as model:
            advanced = self.post('next', {'id': session_id, 'revision': 2})['session']
        model.assert_not_called()
        self.assertEqual((advanced['stage'], advanced['revision']), (1, 3))
        self.assertEqual(self.post('get', {'id': session_id})['session'], advanced)
        self.assertEqual(json.loads(legacy.read_text(encoding='utf-8')), session)

    @patch('interview_sessions.standalone_answer')
    def test_report_highlights_save_edit_and_reopen_on_an_existing_interview(self, model):
        session_id = str(uuid.uuid4())
        stage_id, criterion_id = 'training-data', 'labels'
        report = {'stages': {stage_id: {'criteria': {criterion_id: {'score': 1, 'feedback': 'Explain your labels.'}}}}}
        original = {'id': session_id, 'revision': 8, 'language': 'en', 'followups': 2, 'stage': len(STAGES) - 1,
                    'question': {'id': 'news', 'title': 'Prior interview'}, 'reference': 'Private model notes.',
                    'rounds': [[] for _ in STAGES], 'report': report}
        store = InterviewStore(self.server.root)
        self.assertTrue(store.insert(original))
        self.assertEqual(self.post('get', {'id': session_id})['session']['highlights'], {})

        payload = {'id': session_id, 'revision': 8, 'stage': stage_id, 'criterion': criterion_id, 'highlighted': True}
        with self.assertRaises(HTTPError) as invalid:
            self.post('highlight', {**payload, 'criterion': 'missing'})
        self.assertEqual(invalid.exception.code, 400)

        saved = self.post('highlight', payload)['session']
        self.assertEqual(saved['highlights'], {stage_id: {criterion_id: {'note': ''}}})
        with self.assertRaises(HTTPError) as stale:
            self.post('discuss', {'id': session_id, 'revision': 8, 'text': 'Why did I lose points?'})
        self.assertEqual(stale.exception.code, 409)

        note = 'Keep nonresponses unknown.\nCompare response rates by cohort.'
        edited = self.post('highlight', {**payload, 'revision': saved['revision'], 'note': note})['session']
        self.assertEqual(edited['highlights'], {stage_id: {criterion_id: {'note': note}}})
        self.assertEqual(self.post('get', {'id': session_id})['session'], edited)

        removed = self.post('highlight', {**payload, 'revision': edited['revision'], 'highlighted': False})['session']
        self.assertEqual(removed['highlights'], {})
        self.assertEqual(self.post('get', {'id': session_id})['session'], removed)
        self.assertEqual(removed['report'], report)
        model.assert_not_called()

    @patch('interview_sessions.standalone_answer')
    def test_saved_opening_recovers_shareable_requirements_once(self, model):
        session_id = str(uuid.uuid4())
        store = InterviewStore(self.server.root)
        session = {'id': session_id, 'revision': 2, 'language': 'en', 'followups': 2, 'stage': 0,
                   'question': {'id': 'news', 'title': 'Prior interview', 'brief': 'Design a local news feed.'},
                   'reference': 'Target 100 ms. Private model notes.',
                   'rounds': [[{'kind': 'clarification', 'text': 'Who is this for?'},
                               {'kind': 'requirement', 'text': 'Readers in the launch cities.'}]] + [[] for _ in range(4)],
                   'report': None}
        self.assertTrue(store.insert(session))
        question = {'id': session_id, 'revision': 2, 'text': 'What is the latency target?'}
        notes = {'case_requirements': 'Target 100 ms for readers in the launch cities.'}
        reply = {'message': 'Target 100 ms.'}
        model.side_effect = [json.dumps(notes), '{}']
        with self.assertRaises(HTTPError) as failed:
            self.post('clarify', question)
        self.assertEqual(failed.exception.code, 502)
        self.assertEqual(store.get(session_id), session)

        model.reset_mock()
        model.side_effect = [json.dumps(notes), json.dumps(reply), json.dumps({'message': 'The service is in scope.'})]
        first = self.post('clarify', question)['session']
        extract, clarify = [json.loads(item.args[1]) for item in model.call_args_list]
        self.assertEqual(extract['task'], 'extract_requirements')
        self.assertEqual(extract['prior_requirements'], ['Readers in the launch cities.'])
        self.assertNotIn(question['text'], json.dumps(extract))
        self.assertEqual(clarify['case_requirements'], notes['case_requirements'])
        self.assertNotIn('Private model notes.', json.dumps(clarify))
        self.assertNotIn('case_requirements', first)
        second = self.post('clarify', {'id': session_id, 'revision': first['revision'],
                                      'text': 'Is the service in scope?'})['session']
        self.assertEqual([json.loads(item.args[1])['task'] for item in model.call_args_list],
                         ['extract_requirements', 'clarify', 'clarify'])
        self.assertEqual(second['rounds'][0][-1], {'kind': 'requirement', 'text': 'The service is in scope.'})

    @patch('interview_sessions.standalone_answer')
    def test_discussion_reopens_with_the_saved_result_and_earlier_exchanges(self, model):
        session_id = str(uuid.uuid4())
        store = InterviewStore(self.server.root)
        original = {'id': session_id, 'revision': 8, 'language': 'en', 'followups': 2, 'stage': 4,
                    'question': {'id': 'news', 'title': 'News ranking', 'brief': 'Rank articles for a feed.'},
                    'reference': 'Private ranking notes.',
                    'rounds': [[{'kind': 'answer', 'text': 'Use click-through rate.'}]] + [[] for _ in range(4)],
                    'report': {'score': 14, 'max_score': 32, 'summary': 'Explain the engagement guardrails.'}}
        self.assertTrue(store.insert(original))
        self.assertEqual(self.post('get', {'id': session_id})['session']['discussion'], [])

        question = {'id': session_id, 'revision': 8, 'text': 'Why did my metrics lose points?'}
        model.return_value = '{}'
        with self.assertRaises(HTTPError) as failure:
            self.post('discuss', question)
        self.assertEqual(failure.exception.code, 502)
        self.assertEqual(store.get(session_id), original)

        reply = 'Problem Navigation named click-through rate. A retention guardrail would address the trade-off.'
        model.return_value = json.dumps({'message': reply})
        first = self.post('discuss', question)['session']
        payload = json.loads(model.call_args.args[1])
        self.assertEqual(payload['task'], 'discuss')
        self.assertEqual(payload['transcript']['problem'], original['rounds'][0])
        self.assertEqual(payload['evaluation'], original['report'])
        self.assertEqual(first['discussion'], [{'question': question['text'], 'reply': reply}])
        self.assertNotIn('reference', first)

        model.reset_mock()
        with self.assertRaises(HTTPError) as stale:
            self.post('discuss', question)
        self.assertEqual(stale.exception.code, 409)
        model.assert_not_called()

        second = self.post('discuss', {'id': session_id, 'revision': first['revision'],
                                       'text': 'Can you show an example retention guardrail?'})['session']
        self.assertEqual(json.loads(model.call_args.args[1])['discussion'], first['discussion'])
        self.assertEqual(second['report'], original['report'])
        self.assertEqual(second['rounds'], original['rounds'])
        self.assertEqual(len(second['discussion']), 2)
        self.assertEqual(self.post('get', {'id': session_id})['session'], second)

    @patch('interview_voice.subprocess.run')
    @patch('interview_voice.equipment')
    def test_microphone_audio_becomes_a_local_wav_without_saving_an_interview(self, equipment, run):
        model = self.server.root / 'voice-model.bin'
        model.touch()
        equipment.return_value = ('whisper-cli', model)
        audio = b'\x02\x01' * SAMPLE_RATE

        def transcribe(arguments, **options):
            file = arguments[arguments.index('-f') + 1]
            with wave.open(file, 'rb') as recording:
                self.assertEqual((recording.getnchannels(), recording.getsampwidth(), recording.getframerate()),
                                 (1, 2, SAMPLE_RATE))
                self.assertEqual(recording.readframes(SAMPLE_RATE), audio)
            Path(arguments[arguments.index('-of') + 1] + '.txt').write_text('A local transcript.\n', encoding='utf-8')
            return CompletedProcess(arguments, 0)

        run.side_effect = transcribe
        with self.assertRaises(HTTPError) as invalid:
            self.post('transcribe', {'audio': '^invalid'})
        self.assertEqual(invalid.exception.code, 400)
        run.assert_not_called()
        self.assertEqual(self.post('transcribe', {'audio': base64.b64encode(audio).decode()}),
                         {'text': 'A local transcript.'})
        self.assertEqual(self.post('history')['sessions'], [])

    @patch('setup_voice.install')
    def test_install_voice_requires_confirmation_and_accepts_no_paths(self, install):
        for body in ({}, {'confirm': False}, {'confirm': True, 'path': '/tmp'}):
            with self.assertRaises(HTTPError):
                self.post('install-voice', body)
        install.assert_not_called()
        install.return_value = {'available': True}
        self.assertTrue(self.post('install-voice', {'confirm': True})['available'])
        install.assert_called_once_with(self.server.root)
