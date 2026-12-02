import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from app.graph import AnalysisOutput, ask


VALID_ANALYSIS = '{"claims":[],"disputed_facts":[],"missing_information":[]}'


class FakeChatOllama:
    def __init__(self, content=None, error=None):
        self.content = content
        self.error = error

    def invoke(self, prompt):
        if self.error:
            raise self.error
        return SimpleNamespace(content=self.content)


class AskTests(unittest.TestCase):
    def test_retries_invalid_json_with_larger_output_limit(self):
        with (
            patch(
                'app.graph.ChatOllama',
                side_effect=[
                    FakeChatOllama('{"claims":'),
                    FakeChatOllama(VALID_ANALYSIS),
                ],
            ) as chat,
            patch('app.graph.time.sleep'),
        ):
            result = ask('Analyze.', {}, AnalysisOutput)

        self.assertEqual(
            result,
            {'claims': [], 'disputed_facts': [], 'missing_information': []},
        )
        self.assertEqual(
            [call.kwargs['num_predict'] for call in chat.call_args_list],
            [768, 1536],
        )
        self.assertEqual(
            [call.kwargs['num_ctx'] for call in chat.call_args_list],
            [8192, 8192],
        )
        self.assertEqual(
            chat.call_args_list[0].kwargs['format']['title'],
            'AnalysisOutput',
        )

    def test_retries_schema_invalid_json(self):
        invalid = '{"claims":"wrong","disputed_facts":[],"missing_information":[]}'
        with patch(
            'app.graph.ChatOllama',
            side_effect=[FakeChatOllama(invalid), FakeChatOllama(VALID_ANALYSIS)],
        ):
            result = ask('Analyze.', {}, AnalysisOutput)

        self.assertEqual(result['claims'], [])

    def test_reports_invalid_schema_after_retry(self):
        with patch(
            'app.graph.ChatOllama',
            side_effect=[
                FakeChatOllama('{"claims":'),
                FakeChatOllama('{"claims":"wrong"}'),
            ],
        ):
            with self.assertRaisesRegex(ValueError, 'invalid AnalysisOutput JSON after retry'):
                ask('Analyze.', {}, AnalysisOutput)

    def test_retries_transient_transport_failure_once(self):
        with (
            patch(
                'app.graph.ChatOllama',
                side_effect=[
                    FakeChatOllama(error=httpx.ConnectError('temporarily unavailable')),
                    FakeChatOllama(VALID_ANALYSIS),
                ],
            ) as chat,
            patch('app.graph.time.sleep') as sleep,
        ):
            result = ask('Analyze.', {}, AnalysisOutput)

        self.assertEqual(result['claims'], [])
        self.assertEqual(chat.call_count, 2)
        sleep.assert_called_once_with(1)

    def test_reports_transient_failure_after_retry(self):
        with (
            patch(
                'app.graph.ChatOllama',
                side_effect=[
                    FakeChatOllama(error=httpx.ConnectError('offline')),
                    FakeChatOllama(error=httpx.ConnectError('offline')),
                ],
            ),
            patch('app.graph.time.sleep'),
        ):
            with self.assertRaisesRegex(RuntimeError, 'Ollama request failed after retry'):
                ask('Analyze.', {}, AnalysisOutput)


if __name__ == '__main__':
    unittest.main()
