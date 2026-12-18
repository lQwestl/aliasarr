from __future__ import annotations

import re
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


class TestDockerWorkflows(unittest.TestCase):
    def setUp(self):
        self.base_yml = (WORKFLOWS / "docker-base.yml").read_text(encoding="utf-8")
        self.publish_yml = (WORKFLOWS / "docker-publish.yml").read_text(encoding="utf-8")

    def test_docker_base_does_not_race_with_publish_on_push(self):
        """Автосборка базового образа не должна запускаться параллельно на push в main."""
        on_section = self.base_yml.split("concurrency:", 1)[0]
        self.assertIn("workflow_dispatch:", on_section)
        self.assertNotRegex(on_section, r"^\s*push\s*:", "docker-base.yml must not auto-run on push alongside docker-publish.yml")

    def test_docker_publish_checks_required_platforms_and_isolates_feature_bootstrap(self):
        """docker-publish проверяет наличие обеих архитектур, хэш зависимостей и не затирает :3.11 из feature-веток."""
        self.assertIn('required = {"linux/amd64", "linux/arm64"} if multi_arch else {"linux/amd64"}', self.publish_yml)
        self.assertIn('for path in ("Dockerfile.base", "requirements.txt"):', self.publish_yml)
        self.assertIn('feature_tag = f"{base_repo}:feature-amd64"', self.publish_yml)
        self.assertIn("BASE_IMAGE=${{ steps.base.outputs.base_tag }}", self.publish_yml)

    def test_embedded_base_check_python_compiles(self):
        """Встроенный Python-скрипт проверки манифестов в docker-publish.yml синтаксически корректен."""
        match = re.search(r"python3 - <<'PY'\n(.*?)\n\s*PY\b", self.publish_yml, re.DOTALL)
        self.assertIsNotNone(match, "Embedded Python script not found in docker-publish.yml")
        script = textwrap.dedent(match.group(1))
        compile(script, "docker-publish.yml:base-check", "exec")


if __name__ == "__main__":
    unittest.main()
