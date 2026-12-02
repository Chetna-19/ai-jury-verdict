import os
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import HTTPException

from app import main


class CaseCloneTests(unittest.TestCase):
    def test_save_updates_case_in_place_without_evaluation_history(self):
        case = main.CaseClone(
            title='Updated case',
            description='Updated details',
            jurisdiction='Test',
            incident_date='2026-01-01',
            excluded_document_ids=[],
        )
        with (
            patch.object(main, 'owned', return_value={'id': 'case-id'}),
            patch.object(main, 'query', return_value=[]) as execute_query,
            patch.object(main, 'one', return_value=None),
        ):
            result = main.save_case('case-id', case)

        self.assertEqual(result, {'id': 'case-id', 'created_new_case': False})
        self.assertEqual(execute_query.call_count, 2)
        self.assertIn('UPDATE cases SET', execute_query.call_args.args[0])

    def test_save_clones_case_with_evaluation_history(self):
        case = main.CaseClone(
            title='Updated case',
            description='Updated details',
            jurisdiction='Test',
            incident_date='2026-01-01',
            excluded_document_ids=[],
        )
        with (
            patch.object(main, 'owned', return_value={'id': 'case-id'}),
            patch.object(main, 'query', return_value=[]),
            patch.object(main, 'one', return_value={'id': 'job-id'}),
            patch.object(main, 'clone_case', return_value={'id': 'new-case-id'}) as clone,
        ):
            result = main.save_case('case-id', case)

        self.assertEqual(result, {'id': 'new-case-id', 'created_new_case': True})
        clone.assert_called_once_with('case-id', case)

    def test_clone_copies_only_selected_evidence_and_queues_reindexing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            included_path = data_dir / 'included.txt'
            excluded_path = data_dir / 'excluded.txt'
            included_path.write_text('copied content')
            excluded_path.write_text('original only')
            documents = [
                {'id': 'included-id', 'name': 'included.txt', 'path': str(included_path)},
                {'id': 'excluded-id', 'name': 'excluded.txt', 'path': str(excluded_path)},
            ]
            connection = Mock()
            case = main.CaseClone(
                title='Cloned case',
                description='Updated details',
                jurisdiction='Test',
                incident_date='2026-01-01',
                excluded_document_ids=['excluded-id'],
            )

            with (
                patch.dict(os.environ, {'DATA_DIR': temp_dir}),
                patch.object(main, 'owned', return_value={'id': 'original-id'}),
                patch.object(main, 'query', return_value=documents),
                patch.object(main, 'uid', side_effect=['new-case-id', 'new-document-id']),
                patch.object(main.engine, 'begin', return_value=nullcontext(connection)),
                patch.object(main.process_document, 'delay') as enqueue,
            ):
                result = main.clone_case('original-id', case)

            self.assertEqual(result, {'id': 'new-case-id'})
            self.assertEqual(len(connection.execute.call_args_list), 2)
            inserted_rows = [call.args[1] for call in connection.execute.call_args_list]
            self.assertEqual(inserted_rows[0]['id'], 'new-case-id')
            self.assertEqual(inserted_rows[1]['id'], 'new-document-id')
            self.assertEqual(inserted_rows[1]['case_id'], 'new-case-id')
            copied_path = data_dir / 'new-document-id.txt'
            self.assertEqual(copied_path.read_text(), 'copied content')
            self.assertTrue(excluded_path.exists())
            enqueue.assert_called_once_with('new-document-id')

    def test_clone_rejects_unknown_excluded_evidence(self):
        case = main.CaseClone(
            title='Cloned case',
            description='Updated details',
            jurisdiction='Test',
            incident_date='2026-01-01',
            excluded_document_ids=['unknown-id'],
        )
        with (
            patch.object(main, 'owned', return_value={'id': 'original-id'}),
            patch.object(main, 'query', return_value=[]),
            patch.object(main, 'uid') as create_id,
        ):
            with self.assertRaises(HTTPException) as error:
                main.clone_case('original-id', case)

        self.assertEqual(error.exception.status_code, 400)
        create_id.assert_not_called()

    def test_retry_rejects_evidence_with_evaluation_history(self):
        with (
            patch.object(main, 'one', side_effect=[
                {'id': 'document-id', 'case_id': 'case-id'},
                {'id': 'job-id'},
            ]),
            patch.object(main, 'query') as execute_query,
        ):
            with self.assertRaises(HTTPException) as error:
                main.retry_document('document-id')

        self.assertEqual(error.exception.status_code, 409)
        execute_query.assert_not_called()


if __name__ == '__main__':
    unittest.main()
