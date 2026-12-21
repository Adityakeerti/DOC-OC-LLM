import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ContainerStart(unittest.TestCase):
    def test_external_backend_starts_fastapi_on_configured_port(self):
        with tempfile.TemporaryDirectory() as temp:
            python = Path(temp) / "python"
            python.write_text('#!/bin/sh\necho "$* $VLM_BACKEND"\n')
            python.chmod(0o700)
            env = dict(os.environ, PATH=f"{temp}:{os.getenv('PATH')}", PORT="19623",
                       VLM_API_URL="http://localhost:30000/v1/chat/completions")
            result = subprocess.run(["bash", str(ROOT / "entrypoint.sh")], env=env,
                                    capture_output=True, text=True, timeout=5, check=True)
            self.assertEqual(result.stdout.strip(), '-m uvicorn api.app:app --host 0.0.0.0 --port 19623 http')
