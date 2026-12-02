import json
import unittest
from unittest.mock import patch

from celery.exceptions import SoftTimeLimitExceeded

from app import tasks


class FakeGraph:
    def __init__(self):
        self.stream_mode = None

    def stream(self, state, stream_mode):
        self.stream_mode = stream_mode
        current = dict(state)
        for update in (
            {'analysis': {'summary': 'Summary'}},
            {'opinions': [{'juror': 'Facts', 'opinion': {'position': 'Neutral'}}]},
            {'deliberation': {'summary': {'disagreement': 'Evidence'}}},
            {'verdict': {'conclusion': 'Conclusion'}},
            {'errors': []},
        ):
            current.update(update)
            yield dict(current)


class EvaluationProgressTests(unittest.TestCase):
    def test_evaluate_persists_each_completed_phase(self):
        graph = FakeGraph()

        def execute_query(sql, **kwargs):
            if 'SELECT * FROM jurors' in sql:
                return [
                    {'id': juror_id, 'name': juror_id, 'instructions': 'Assess the case'}
                    for juror_id in ('facts', 'a', 'b', 'evidence', 'challenge')
                ]
            return []

        with (
            patch.object(tasks, 'one', side_effect=[
                {'case_id': 'case-id', 'status': 'PENDING', 'mode': 'STANDARD'},
                {
                    'id': 'case-id',
                    'owner': 'local',
                    'description': 'Case details',
                    'jurisdiction': 'Test',
                    'incident_date': '2026-01-01',
                },
            ]),
            patch.object(tasks, 'query', side_effect=execute_query) as execute_query,
            patch.object(tasks, 'retrieve', return_value=[]),
            patch.object(tasks, 'build', return_value=graph),
        ):
            tasks.evaluate.run('job-id')

        self.assertEqual(graph.stream_mode, 'values')
        phase_updates = [
            json.loads(call.kwargs['progress'])
            for call in execute_query.call_args_list
            if 'SET progress=CAST(:progress AS jsonb)' in call.args[0]
        ]
        self.assertEqual(len(phase_updates), 5)
        self.assertEqual(phase_updates[0]['completed_phases'], ['Analysis'])
        self.assertEqual(phase_updates[1]['completed_phases'], ['Analysis', 'Opinions'])
        self.assertIn('opinions', phase_updates[1]['result'])
        self.assertEqual(phase_updates[-1]['phase'], 'Complete')

    def test_soft_timeout_marks_job_failed_without_clearing_progress(self):
        query_calls = []

        def execute_query(sql, **kwargs):
            query_calls.append((sql, kwargs))
            if 'SELECT * FROM jurors' in sql:
                return [
                    {'id': juror_id, 'name': juror_id, 'instructions': 'Assess the case'}
                    for juror_id in ('facts', 'a', 'b', 'evidence', 'challenge')
                ]
            return []

        with (
            patch.object(tasks, 'one', side_effect=[
                {'case_id': 'case-id', 'status': 'PENDING', 'mode': 'STANDARD'},
                {
                    'id': 'case-id',
                    'owner': 'local',
                    'description': 'Case details',
                    'jurisdiction': 'Test',
                    'incident_date': '2026-01-01',
                },
            ]),
            patch.object(tasks, 'query', side_effect=execute_query),
            patch.object(tasks, 'retrieve', return_value=[]),
            patch.object(tasks, 'build', side_effect=SoftTimeLimitExceeded()),
        ):
            with self.assertRaises(SoftTimeLimitExceeded):
                tasks.evaluate.run('job-id')

        failed_update = next(
            (sql, params)
            for sql, params in query_calls
            if "SET status='FAILED'" in sql
        )
        self.assertIn('55-minute time limit', failed_update[0])
        self.assertNotIn('progress', failed_update[1])


if __name__ == '__main__':
    unittest.main()
