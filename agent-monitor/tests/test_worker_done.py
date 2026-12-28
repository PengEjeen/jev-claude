import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_session_work as base  # noqa: E402
import server  # noqa: E402

CHILD = 's1/subagents/workflows/wf_1/agent-x.jsonl'


class WorkerDone(unittest.TestCase):
    setUp, rec, tool, write = base.WorkCase.setUp, base.WorkCase.rec, base.WorkCase.tool, base.WorkCase.write

    def status(self, records, name=CHILD, ago=0):
        path = self.write(records, name=name)
        return server.claude_session(path, self.now - ago, self.now)['status']

    def final(self):
        return [self.rec('user', 'plan', 30), self.tool('Read', 20, file_path='/x/a.py'), self.tool('StructuredOutput', 5, ok=1)]

    def test_complete_when_fresh(self):
        self.assertEqual(self.status(self.final(), ago=3), 'complete')

    def test_complete_when_hours_old(self):
        self.assertEqual(self.status(self.final(), ago=4 * 3600), 'complete')

    def test_ordinary_tool_call_stays_running(self):
        self.assertEqual(self.status([self.rec('user', 'plan', 30), self.tool('Read', 5, file_path='/x/a.py')], ago=3), 'running')

    def test_api_error_stays_failed(self):
        error = self.rec('assistant', [{'type': 'text', 'text': 'boom'}], 2, isApiErrorMessage=True)
        self.assertEqual(self.status(self.final() + [error], ago=3), 'failed')

    def test_lead_session_unaffected(self):
        self.assertEqual(self.status(self.final(), name='s1.jsonl', ago=3), 'running')


if __name__ == '__main__':
    unittest.main()
