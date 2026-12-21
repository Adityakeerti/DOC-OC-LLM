import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import api.app as service


class PublicSamples(unittest.TestCase):
    def test_only_installed_synthetic_files_are_public(self):
        client = TestClient(service.app)
        with tempfile.TemporaryDirectory() as tmp, patch.object(service, 'SAMPLE_DIR', Path(tmp)):
            (Path(tmp) / 'demo-cbse.png').write_bytes(b'demo')
            (Path(tmp) / 'private.png').write_bytes(b'private')
            (Path(tmp) / 'demo-state.png').symlink_to('private.png')
            self.assertEqual([s['file'] for s in client.get('/samples').json()], ['demo-cbse.png'])
            self.assertEqual(client.get('/dataset/demo-cbse.png').content, b'demo')
            for url in ('/dataset/private.png', '/dataset/10_1.jpg', '/dataset/demo-state.png',
                        '/dataset/ground_truth/10_1.json', '/sample/ICSE_10th_sample.jpg'):
                with self.subTest(url=url):
                    self.assertEqual(client.get(url).status_code, 404)
