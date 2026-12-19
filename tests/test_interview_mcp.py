import base64
from contextlib import asynccontextmanager
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.shared.memory import create_connected_server_and_client_session
    from interview_mcp import build_server
except ModuleNotFoundError as exc:
    if exc.name != 'mcp':
        raise
    ClientSession = None

CASE = dict(title='News', brief='Rank local news.', case_requirements='Peak load is 1,000 requests per second.',
            interviewer_notes='Expect a chronological baseline.')


@unittest.skipUnless(ClientSession, 'Install requirements-mcp.txt to test the optional server')
class InterviewMCPTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('project_store.ROOT', self.root))

    async def test_standalone_stdio(self):
        script = Path(__file__).resolve().parents[1] / 'interview_mcp.py'
        params = StdioServerParameters(command=sys.executable, args=[str(script)],
                                       env={'ARCHITECT_DESIGN_DATA_DIR': str(self.root)})
        async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            self.assertEqual(names, {'list_interview_questions', 'get_interview_guide', 'list_interviews',
                                     'get_interview_case', 'get_interviewer_notes', 'get_interview', 'start_interview',
                                     'interview_turn', 'next_interview_stage', 'finish_interview',
                                     'generate_interview_diagram', 'highlight_interview_criterion'})
            result = await client.call_tool('list_interviews', {})
            self.assertEqual(result.structuredContent, {'sessions': []})
            self.assertTrue((self.root / 'workspace/interviews/sessions.sqlite3').exists())

    async def tool(self, name, **arguments):
        result = await self.client.call_tool(name, arguments)
        self.assertFalse(result.isError, result.content)
        return result.structuredContent

    async def error(self, name, **arguments):
        result = await self.client.call_tool(name, arguments)
        self.assertTrue(result.isError, result.content)
        return result.content[0].text

    @asynccontextmanager
    async def connect(self, materials):
        with patch.dict('os.environ', {'ARCHITECT_INTERVIEW_MATERIALS_DIR': str(materials)}):
            async with create_connected_server_and_client_session(build_server()) as self.client:
                yield

    async def change(self, tool, **arguments):
        result = await self.tool(tool, session_id=self.session['id'], revision=self.session['revision'], **arguments)
        self.session = result['session']
        return result['progress']

    @staticmethod
    def report():
        from mock_interview import STAGES
        return dict(summary='Review', priorities=['Scale', 'Latency'], stages={
            key: dict(summary='OK', next_step='Measure', criteria={
                name: dict(score=1, feedback='Good') for name in stage['criteria']
            }) for key, stage in STAGES.items()
        })

    async def test_agent_leads_the_whole_interview_without_a_configured_model(self):
        async with self.connect(self.root / 'no materials'):
            guide = await self.tool('get_interview_guide', language='ru')
            self.assertEqual(guide['stages'][0]['title'], 'Постановка задачи')
            bank = await self.tool('list_interview_questions')
            self.assertIn('built-in-news', [q['id'] for q in bank['questions']])
            started = await self.tool('start_interview', question='built-in-news', **CASE)
            self.session = session = started['session']
            sid = session['id']
            self.assertEqual(session['question']['brief'], CASE['brief'])
            self.assertEqual(started['progress']['question'], guide['stages'][0]['question'])
            self.assertTrue(started['progress']['reply_needed'])

            await self.change('interview_turn', action='clarify', text='Scale?', reply='1,000 requests per second.')
            self.assertEqual(self.session['rounds'][0][-1], {'kind': 'requirement', 'text': '1,000 requests per second.'})
            resumed = await self.tool('get_interview', session_id=sid)
            self.assertEqual(resumed['progress'], started['progress'])
            stale = await self.error('interview_turn', session_id=sid, revision=1, action='answer', text='Old', reply='Why?')
            self.assertIn('409', stale)
            for index in range(len(guide['stages'])):
                if index:
                    await self.change('next_interview_stage')
                self.assertEqual(self.session['stage'], index)
                for turn in range(session['followups']):
                    progress = await self.change('interview_turn', action='answer', text='Rank by relevance.',
                                                 reply=f'Why {index}.{turn}?')
                    self.assertEqual(progress['question'], f'Why {index}.{turn}?')
                self.assertFalse(progress['reply_needed'])
                progress = await self.change('interview_turn', action='answer', text='Compare with a baseline.')
                self.assertIsNone(progress['question'])
                self.assertEqual(progress['next'], 'finish_interview' if index == 4 else 'next_interview_stage')
            await self.change('finish_interview', **self.report())
            self.assertEqual((self.session['report']['score'], self.session['report']['max_score']), (16, 32))
            progress = await self.change('interview_turn', action='discuss', text='How can I improve?', reply='Quantify it.')
            self.assertEqual(progress['next'], 'discuss')
            self.assertEqual(self.session['discussion'], [{'question': 'How can I improve?', 'reply': 'Quantify it.'}])
            self.assertEqual((await self.tool('list_interviews'))['sessions'][0]['id'], sid)
            self.assertEqual((await self.tool('get_interview', session_id=sid))['session'], self.session)
            stage = guide['stages'][0]
            marked = await self.tool('highlight_interview_criterion', session_id=sid, revision=self.session['revision'],
                                     stage=stage['id'], criterion=next(iter(stage['criteria'])),
                                     highlighted=True, note='Practice')
            self.assertIn(stage['id'], marked['session']['highlights'])

    async def test_private_notes_are_returned_only_by_the_interviewer_tool(self):
        async with self.connect(self.root / 'no materials'):
            started = await self.tool('start_interview', question='built-in-news', **CASE)
            sid = started['session']['id']
            for result in (started, await self.tool('get_interview', session_id=sid)):
                self.assertNotIn(CASE['interviewer_notes'], str(result))
                self.assertNotIn(CASE['case_requirements'], str(result))
            notes = await self.tool('get_interviewer_notes', session_id=sid)
            self.assertEqual(notes['interviewer_notes'], CASE['interviewer_notes'])
            self.assertEqual(notes['case_requirements'], CASE['case_requirements'])
            self.assertEqual(set(notes['rules']), {'clarify', 'answer', 'review', 'discuss'})
            self.assertIn('scope', notes['rubrics']['problem']['criteria'])

    async def test_local_case_gives_the_agent_notes_and_photos(self):
        materials = (self.root / 'materials').resolve()
        materials.mkdir()
        (materials / 'board.png').write_bytes(b'photo fixture')
        (materials / 'queue.md').write_text('# Queue\n\n## Question\nDesign a queue.\n\n'
                                            '## Answers\nReference answer. [Photo](board.png)\n')
        async with self.connect(materials):
            self.assertIn('list_interview_questions', await self.error('get_interview_case', question='note-unknown'))
            bank = await self.tool('list_interview_questions')
            question = next(q['id'] for q in bank['questions'] if q['kind'] == 'note')
            self.assertNotIn('Reference answer', str(bank))
            result = await self.client.call_tool('get_interview_case', {'question': question})
            self.assertFalse(result.isError, result.content)
            self.assertEqual(result.structuredContent['public_prompt'], 'Design a queue.')
            self.assertIn('Reference answer', result.structuredContent['reference_material'])
            self.assertIn('case_requirements', result.structuredContent['rules'])
            photo = result.content[-1]
            self.assertEqual((photo.type, photo.mimeType), ('image', 'image/png'))
            self.assertEqual(base64.b64decode(photo.data), b'photo fixture')
            started = await self.tool('start_interview', question=question, **CASE)
            self.assertEqual(started['session']['question']['attached_photos'], 1)

    async def test_missing_interviewer_reply_keeps_the_answer_unsaved(self):
        async with self.connect(self.root / 'no materials'):
            started = await self.tool('start_interview', question='built-in-news', **CASE)
            sid = started['session']['id']
            for action in ('answer', 'clarify'):
                message = await self.error('interview_turn', session_id=sid, revision=1, action=action, text='Rank.')
                self.assertIn('422', message)
                self.assertIn('reply', message)
            self.assertEqual(await self.tool('get_interview', session_id=sid), started)

    async def test_incomplete_report_can_be_corrected(self):
        async with self.connect(self.root / 'no materials'):
            self.session = (await self.tool('start_interview', question='built-in-news', **CASE))['session']
            for index in range(5):
                if index:
                    await self.change('next_interview_stage')
                for _ in range(3):
                    await self.change('interview_turn', action='answer', text='Rank.', reply='Why?')
            report = self.report()
            del report['stages']['modeling']['criteria']['risks']
            message = await self.error('finish_interview', session_id=self.session['id'],
                                       revision=self.session['revision'], **report)
            self.assertIn('422', message)
            self.assertIn('rubrics', message)
            await self.change('finish_interview', **self.report())
            self.assertEqual(self.session['report']['summary'], 'Review')

    async def test_diagram_still_uses_the_configured_model(self):
        async with self.connect(self.root / 'no materials'):
            sid = (await self.tool('start_interview', question='built-in-news', **CASE))['session']['id']
            self.assertIn('409', await self.error('generate_interview_diagram', session_id=sid))
            with patch('interview_sessions.call', return_value={'mermaid': 'flowchart LR\n A --> B'}):
                diagram = await self.tool('generate_interview_diagram', session_id=sid)
            self.assertIn('flowchart', diagram['mermaid'])
