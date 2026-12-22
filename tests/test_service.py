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
            from PIL import Image
            demo = Path(tmp) / 'demo-cbse.png'
            demo.write_bytes(b'version https://git-lfs.github.com/spec/v1\n')
            self.assertEqual(client.get('/samples').json(), [])
            self.assertEqual(client.get('/dataset/demo-cbse.png').status_code, 404)
            Image.new('RGB', (3, 3)).save(demo)
            (Path(tmp) / 'private.png').write_bytes(demo.read_bytes())
            (Path(tmp) / 'demo-state.png').symlink_to('private.png')
            self.assertEqual([s['file'] for s in client.get('/samples').json()], ['demo-cbse.png'])
            self.assertEqual(client.get('/dataset/demo-cbse.png').content, demo.read_bytes())
            for url in ('/dataset/private.png', '/dataset/10_1.jpg', '/dataset/demo-state.png',
                        '/dataset/ground_truth/10_1.json', '/sample/ICSE_10th_sample.jpg'):
                with self.subTest(url=url):
                    self.assertEqual(client.get(url).status_code, 404)


class PrivateResults(unittest.TestCase):
    def test_process_does_not_log_document_or_return_internal_errors(self):
        from PIL import Image
        client = TestClient(service.app)
        with patch.object(service, 'prepare', return_value=Image.new('RGB', (32, 32))), \
                patch.object(service, 'extract', side_effect=RuntimeError('sensitive detail')), \
                patch('builtins.print') as printer:
            response = client.post('/process', files={'file': ('private.png', b'image')})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn('sensitive detail', response.text)
        self.assertNotIn('private.png', response.text)
        printer.assert_not_called()


class BatchSubmission(unittest.TestCase):
    def test_saved_receipt_requires_valid_record_and_successful_storage(self):
        import json
        client = TestClient(service.app)
        record = {'student_info': {'name': 'Example'}, 'subjects': [{'name': 'Math', 'total': 75}]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(service, 'SUBMISSION_DIR', Path(tmp)):
            for invalid in ([], [{}], 'secret', [record, {}]):
                response = client.post('/submit', json={'marksheets': invalid})
                self.assertEqual(response.status_code, 422)
                self.assertNotIn('secret', response.text)
            self.assertFalse(list(Path(tmp).iterdir()))
            with patch.object(service.os, 'replace', side_effect=OSError('failed')):
                response = client.post('/submit', json={'marksheets': [record]})
                self.assertEqual(response.status_code, 503)
            self.assertFalse(list(Path(tmp).iterdir()))
            for _ in range(2):
                response = client.post('/submit', json={'marksheets': [record]})
                self.assertEqual(response.status_code, 200)
                saved = Path(tmp) / (response.json()['run'] + '.json')
                self.assertEqual(json.loads(saved.read_text())['marksheets'], [record])
                self.assertEqual(saved.stat().st_mode & 0o077, 0)
            self.assertEqual(len(list(Path(tmp).iterdir())), 2)


class BackendReadiness(unittest.IsolatedAsyncioTestCase):
    async def test_probe_detects_unavailable_backend(self):
        import httpx
        from unittest.mock import AsyncMock
        with patch.dict(service.os.environ, VLM_BACKEND="http"), \
                patch.object(service.httpx.AsyncClient, 'get', new_callable=AsyncMock) as get:
            get.return_value = httpx.Response(503)
            self.assertEqual((await service.health()).status_code, 503)
            get.side_effect = httpx.ConnectError("unavailable")
            self.assertEqual((await service.health()).status_code, 503)

    async def test_health_stays_available_during_inference(self):
        import asyncio
        import threading
        import httpx
        started, release = threading.Event(), threading.Event()

        def slow(_, page):
            started.set()
            return {"released": release.wait(2)}

        transport = httpx.ASGITransport(app=service.app)
        with patch.object(service, '_process', side_effect=slow), \
                patch.dict(service.os.environ, VLM_BACKEND='transformers'), \
                patch.object(service.app.state, 'model_ready', True, create=True):
            async with httpx.AsyncClient(transport=transport, base_url='http://test') as c:
                task = asyncio.create_task(c.post('/process', files={'file': ('image.png', b'x')}))
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 1))
                    self.assertEqual((await c.get('/health')).status_code, 200)
                finally:
                    release.set()
                self.assertTrue((await task).json()['released'])


class InvalidUploads(unittest.TestCase):
    def test_invalid_input_is_rejected_before_inference(self):
        client = TestClient(service.app)
        with patch.object(service, 'extract') as extract:
            for name, blob, status in [('bad.jpg', b'broken', 422), ('bad.pdf', b'bad', 422),
                                       ('bad.png', b'', 422), ('text.txt', b'text', 415)]:
                self.assertEqual(client.post('/process', files={'file': (name, blob)}).status_code, status)
            with patch.object(service, 'MAX_FILE_BYTES', 5):
                self.assertEqual(client.post('/process', files={'file': ('x.png', b'123456')}).status_code, 413)
                self.assertEqual(client.post('/process', content=b'x' * 70000).status_code, 413)
            extract.assert_not_called()

    def test_invalid_backend_data_is_not_a_server_error(self):
        from PIL import Image
        client = TestClient(service.app)
        with patch.object(service, 'prepare', return_value=Image.new('RGB', (32, 32))):
            for data in ({'subjects': [{'total': float('nan')}]}, {'result': None}):
                with patch.object(service, 'extract', return_value=data):
                    response = client.post('/process', files={'file': ('x.png', b'x')})
                    self.assertEqual(response.status_code, 502)


class InputLayout(unittest.TestCase):
    def test_pdf_detection_selection_and_disclosure(self):
        import pymupdf
        with pymupdf.open() as doc:
            doc.new_page()
            doc.new_page().insert_text((50, 50), 'Example score 75')
            doc.new_page().insert_text((50, 50), 'Another score 82')
            data = doc.tobytes()
        client = TestClient(service.app)
        record = {'board': 'CBSE', 'result': {'status': 'PASS'}, 'student_info': {'name': 'Sample'},
                  'subjects': [{'name': 'Math', 'total': 75, 'max_marks': 100}]}
        with patch.object(service, 'extract', return_value=record) as extract:
            for query, expected in [('', 2), ('?page=3', 3)]:
                response = client.post('/process' + query, files={'file': ('sample.bin', data)})
                self.assertEqual(response.status_code, 200)
                self.assertIn(f"page {expected} of 3", response.json()['warnings'][0])
                self.assertEqual(extract.call_args.args[0].info['pdf_page'], expected)
            for page in (0, 1, 4):
                r = client.post(f'/process?page={page}', files={'file': ('sample.pdf', data)})
                self.assertEqual(r.status_code, 422)
            self.assertEqual(extract.call_count, 2)

    def test_transparent_black_composites_on_white(self):
        from PIL import Image
        image = Image.new('RGBA', (10, 10), (0, 0, 0, 0))
        image.putpixel((0, 0), (0, 0, 0, 255))
        result = service.prepare(image)
        self.assertEqual(result.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(result.getpixel((1, 1)), (255, 255, 255))


class TextEvidence(unittest.TestCase):
    def test_pdf_disagreements_warn_without_mutating_or_forwarding_embedded_text(self):
        import pymupdf
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((40, 40), 'Example Student   00123456')
            page.insert_text((40, 70), '129 PHYSICS 40 30 70 SEVENTY')
            data = doc.tobytes()
        record = {'student_info': {'name': 'Example Studnt', 'roll_no': '00123456'},
                  'board': 'CBSE', 'result': {'status': 'PASS'},
                  'subjects': [{'name': 'Physics', 'theory': 30, 'practical': 30, 'total': 60}]}
        client = TestClient(service.app)
        with patch.object(service, 'extract', return_value=record) as extract:
            response = client.post('/process', files={'file': ('sample.pdf', data)})
            self.assertNotIn('_pdf_lines', extract.call_args.args[0].info)
            output = response.json()
            self.assertIn('Candidate name not confirmed', str(output['warnings']))
            self.assertIn('Subject row 1 conflicts', str(output['warnings']))
            self.assertEqual(output['data']['subjects'][0]['total'], 60)
            self.assertNotIn('Example Student', response.text)

    def test_ambiguous_text_is_not_used(self):
        from pipeline.preprocess import evidence_warnings
        sheet = service.Marksheet.model_validate({'subjects': [{'name': 'Physics', 'total': 60}]})
        lines = ('PHYSICS 40 30 70', 'PHYSICS 60 20 80')
        self.assertEqual(evidence_warnings(lines, sheet), [])
