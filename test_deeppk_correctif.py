"""Tests hors réseau du correctif Deep-PK MetaSafe.
Lancer: python -m unittest -v test_deeppk_correctif.py
"""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import extra_models as m
import fusion_api


class Response:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status_code = status
    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            err = requests.HTTPError(f'HTTP {self.status_code}')
            err.response = self
            raise err
    def json(self):
        return self.payload


class Session:
    def __init__(self, posts=None, gets=None):
        self.posts = list(posts or [])
        self.gets = list(gets or [])
        self.post_calls = []
        self.get_calls = []
    def post(self, url, **kwargs):
        self.post_calls.append((url, kwargs))
        return self.posts.pop(0)
    def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        return self.gets.pop(0)


class DeepPkCorrectifTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        temp = Path(self.directory.name)
        self.env = patch.dict(os.environ, {
            'USE_DEEP_PK': '1',
            'DEEP_PK_JOB_FILE': str(temp/'jobs.json'),
            'DEEP_PK_RESULTS_FILE': str(temp/'results.json'),
            'DEEP_PK_WAIT_SECONDS': '0',
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        fusion_api._DEEP_PK_RESULT_CACHE.clear()

    def test_pending_job_kept_and_reused_without_second_submission(self):
        sm = 'CCO'
        client = Session(posts=[Response({'job_id':'admet_123'})], gets=[Response({'status':'running'})])
        with self.assertRaises(m.DeepPKPending) as x:
            m.deep_pk(sm, session=client, wait_seconds=0)
        self.assertEqual(x.exception.job_id, 'admet_123')
        self.assertEqual(m._deep_pk_saved_job(sm), 'admet_123')
        self.assertEqual(len(client.post_calls), 1)
        other = Session(gets=[Response({'status':'queued'})])
        with self.assertRaises(m.DeepPKPending):
            m.deep_pk(sm, session=other, wait_seconds=0)
        self.assertEqual(len(other.post_calls), 0)
        self.assertEqual(other.get_calls[0][1]['files']['job_id'][1], 'admet_123')

    def test_job_finishes_then_is_cached_between_calls(self):
        sm = 'CCO'
        sample = json.dumps({'0': {
            'SMILES':sm,
            'Predictions_absorption_hia':'Absorbed',
            'Probability_absorption_hia':0.86,
            'Interpretation_absorption_hia':'High Absorption'
        }})
        first = Session(posts=[Response({'job_id':'admet_456'})], gets=[Response({'status':'running'})])
        with self.assertRaises(m.DeepPKPending):
            m.deep_pk(sm, session=first, wait_seconds=0)
        next_client = Session(gets=[Response(sample)])
        outcome = m.deep_pk(sm, session=next_client, wait_seconds=0)
        self.assertEqual(outcome['0.Predictions_absorption_hia'], 'Absorbed')
        self.assertEqual(outcome['0.Probability_absorption_hia'], 0.86)
        self.assertNotIn('0.SMILES', outcome)
        self.assertIsNone(m._deep_pk_saved_job(sm))
        self.assertTrue(Path(os.environ['DEEP_PK_RESULTS_FILE']).exists())
        no_calls = Session()
        self.assertEqual(m.deep_pk(sm, session=no_calls), outcome)
        self.assertFalse(no_calls.post_calls)
        self.assertFalse(no_calls.get_calls)

    def test_fail_status_clear_job_not_cache(self):
        sm = 'CCO'
        m._deep_pk_save_job(sm, 'admet_456')
        client = Session(gets=[Response({'status':'failed'})])
        with self.assertRaises(m.ExternalModelError):
            m.deep_pk(sm, session=client, wait_seconds=0)
        self.assertIsNone(m._deep_pk_saved_job(sm))
        self.assertIsNone(m._deep_pk_cached_result(sm))

    def test_transient_http_error_preserves_existing_job(self):
        sm = 'CCO'
        m._deep_pk_save_job(sm, 'admet_abc')
        client = Session(gets=[Response({'detail':'busy'}, status=503)])
        with self.assertRaises(m.ExternalModelError):
            m.deep_pk(sm, session=client, wait_seconds=0)
        self.assertEqual(m._deep_pk_saved_job(sm), 'admet_abc')

    def test_undocumented_format_is_not_invented_as_prediction(self):
        sm = 'CCO'
        m._deep_pk_save_job(sm, 'admet_abc')
        client = Session(gets=[Response({'status':'completed', 'message':'done'})])
        with self.assertRaisesRegex(m.ExternalModelError, 'aucun endpoint'):
            m.deep_pk(sm, session=client, wait_seconds=0)
        self.assertEqual(m._deep_pk_saved_job(sm), 'admet_abc')

    def test_fusion_api_reports_pending_not_error(self):
        from extra_models import DeepPKPending
        with patch.object(m, 'deep_pk', side_effect=DeepPKPending('admet_777')):
            outcome = fusion_api.deeppk('CCO')
        self.assertEqual(outcome['status'], 'pending')
        self.assertEqual(outcome['job_id'], 'admet_777')
        self.assertFalse(outcome['predictions'])
        self.assertTrue(outcome['retryable'])

    def test_fusion_api_shows_success_when_predictions_returned(self):
        with patch.object(m, 'deep_pk', return_value={'0.Predictions_absorption_hia': 'Absorbed'}):
            outcome = fusion_api.deeppk('CCO')
        self.assertEqual(outcome['status'], 'ok')
        self.assertEqual(outcome['predictions']['0.Predictions_absorption_hia'], 'Absorbed')
        self.assertNotIn('job_id', outcome)

    def test_unchanged_legacy_format_accepted(self):
        payload = {'0': {'[Absorption/Human Intestinal Absorption] Predictions': 'Absorbed'}}
        result = m._deep_pk_extract(payload)
        self.assertEqual(result['0.[Absorption/Human Intestinal Absorption] Predictions'], 'Absorbed')


if __name__ == '__main__':
    unittest.main()
