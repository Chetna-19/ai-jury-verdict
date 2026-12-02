import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app import main, tasks
from app.graph import EVALUATION_MODES, analyze, build, deliberate, judge, jury


class EvaluationModeTests(unittest.TestCase):
    def test_graph_call_counts_by_mode(self):
        state = {
            'case': {},
            'evidence': [{'ref': 'evidence:0'}],
            'laws': [{'ref': 'law:0'}],
            'jurors': [
                {'id': juror_id, 'name': juror_id, 'instructions': 'Assess the case'}
                for juror_id in ('facts', 'a', 'b', 'evidence', 'challenge')
            ],
        }

        def fake_ask(role, data, *args, **kwargs):
            if role.startswith('Synthesize'):
                return {
                    'findings': [{'statement': 'Finding', 'refs': ['law:0']}],
                    'conclusion': 'Conclusion',
                    'limitations': [],
                }
            if role.startswith('Compare'):
                return {'agreements': [], 'disagreements': [], 'unresolved_questions': []}
            if 'Identify claims' in role:
                return {'claims': [], 'disputed_facts': [], 'missing_information': []}
            return {
                'position': 'Neutral',
                'arguments': [],
                'evidence_refs': [],
                'legal_refs': [],
                'uncertainties': [],
                'changes_from_initial': 'No change',
            }

        for mode, expected_calls in (('FAST', 6), ('STANDARD', 8), ('DETAILED', 13)):
            mode_state = {
                **state,
                'jurors': tasks.select_jurors(state['jurors'], mode),
            }
            with self.subTest(mode=mode), patch('app.graph.ask', side_effect=fake_ask) as ask:
                result = build(mode).invoke(mode_state)

            self.assertEqual(ask.call_count, expected_calls)
            self.assertEqual(result['errors'], [])
            self.assertEqual(
                len(result['deliberation']['revised_opinions']),
                5 if mode == 'DETAILED' else 0,
            )

    def test_fast_mode_uses_balanced_default_jurors(self):
        jurors = [
            {'id': juror_id}
            for juror_id in ('facts', 'a', 'b', 'evidence', 'challenge')
        ]
        self.assertEqual(
            [juror['id'] for juror in tasks.select_jurors(jurors, 'FAST')],
            ['facts', 'a', 'b'],
        )

    def test_modes_have_expected_juror_and_reconsideration_settings(self):
        self.assertEqual(EVALUATION_MODES['FAST']['jurors'], 3)
        self.assertEqual(EVALUATION_MODES['STANDARD']['jurors'], 5)
        self.assertFalse(EVALUATION_MODES['STANDARD']['reconsider'])
        self.assertTrue(EVALUATION_MODES['DETAILED']['reconsider'])

    def test_agent_output_and_context_budgets(self):
        state = {
            'case': {},
            'evidence': [],
            'laws': [],
            'analysis': {},
            'opinions': [{'opinion': {}}, {'opinion': {}}],
            'jurors': [
                {'id': 'facts', 'name': 'Facts', 'instructions': 'Assess facts'},
                {'id': 'evidence', 'name': 'Evidence', 'instructions': 'Assess evidence'},
            ],
        }
        with patch('app.graph.ask', return_value={}) as ask:
            analyze(state)
            jury(state)
            deliberate(state, reconsider=True)
            judge(state)

        self.assertEqual(
            [call.kwargs['num_predict'] for call in ask.call_args_list],
            [768, 768, 1024, 1024, 512, 512, 2048],
        )
        self.assertEqual(
            [call.kwargs['num_ctx'] for call in ask.call_args_list],
            [8192, 8192, 8192, 16384, 16384, 16384, 16384],
        )

    def test_start_stores_requested_mode(self):
        with (
            patch.object(main, 'owned'),
            patch.object(main, 'one', side_effect=[None, {'total': 5}]),
            patch.object(main, 'query') as query,
            patch.object(main.evaluate, 'delay'),
        ):
            result = main.start('case-id', main.EvaluationRequest(mode='FAST'))

        self.assertEqual(result['id'], query.call_args.kwargs['id'])
        self.assertEqual(query.call_args.kwargs['mode'], 'FAST')
        self.assertIn('mode', query.call_args.args[0])

    def test_start_rejects_mode_when_too_few_jurors_are_enabled(self):
        with (
            patch.object(main, 'owned'),
            patch.object(main, 'one', side_effect=[None, {'total': 2}]),
            patch.object(main, 'query') as query,
        ):
            with self.assertRaises(HTTPException) as error:
                main.start('case-id', main.EvaluationRequest(mode='STANDARD'))

        self.assertEqual(error.exception.status_code, 409)
        self.assertIn('requires 5 enabled jurors', error.exception.detail)
        query.assert_not_called()


if __name__ == '__main__':
    unittest.main()
