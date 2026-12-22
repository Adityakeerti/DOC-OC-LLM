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

    def run_with_local_backend(self, server, probe, timeout="5"):
        with tempfile.TemporaryDirectory() as temp:
            for filename in ("gemma-4-E2B_q4_0-it.gguf", "gemma-4-E2B-it-mmproj.gguf"):
                (Path(temp) / filename).write_bytes(b"fixture")
            for name, command in (("llama-server", server), ("curl", probe),
                                  ("python", 'echo "started $VLM_API_URL"')):
                script = Path(temp) / name
                script.write_text(f"#!/bin/sh\n{command}\n")
                script.chmod(0o700)
            env = dict(os.environ, PATH=f"{temp}:{os.getenv('PATH')}", VLM_PORT="19624",
                       MODEL_DIR=temp, VLM_START_TIMEOUT=timeout, VLM_API_URL="")
            return subprocess.run(["bash", str(ROOT / "entrypoint.sh")], env=env, cwd=temp,
                                  capture_output=True, text=True, timeout=8)

    def test_loading_response_does_not_start_api(self):
        result = self.run_with_local_backend("exec sleep 10", "echo 503", timeout="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Timed out", result.stderr)
        self.assertNotIn("started", result.stdout)

    def test_dead_model_exits_early(self):
        result = self.run_with_local_backend("exit 1", "echo 000", timeout="60")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exited", result.stderr)
        self.assertNotIn("started", result.stdout)

    def test_api_starts_after_backend_ready(self):
        result = self.run_with_local_backend(
            "exec sleep 10", "if test -f first; then echo 200; else touch first; echo 503; fi")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("started http://127.0.0.1:19624/v1/chat/completions", result.stdout)
