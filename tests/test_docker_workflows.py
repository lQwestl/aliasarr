from __future__ import annotations

import re
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


class TestDockerWorkflows(unittest.TestCase):
    def setUp(self):
        self.ci_yml = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.base_yml = (WORKFLOWS / "docker-base.yml").read_text(encoding="utf-8")
        self.publish_yml = (WORKFLOWS / "docker-publish.yml").read_text(encoding="utf-8")
        self.dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.dockerfile_base = (ROOT / "Dockerfile.base").read_text(encoding="utf-8")
        self.dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")

    def test_docker_base_does_not_race_with_publish_on_push(self):
        """Автосборка базового образа не должна запускаться параллельно на push в main."""
        on_section = self.base_yml.split("concurrency:", 1)[0]
        self.assertIn("workflow_dispatch:", on_section)
        self.assertIn("schedule:", on_section)
        self.assertNotRegex(on_section, r"^\s*push\s*:", "docker-base.yml must not auto-run on push alongside docker-publish.yml")

    def test_docker_publish_checks_required_platforms_and_isolates_feature_bootstrap(self):
        """docker-publish проверяет наличие обеих архитектур, хэш зависимостей и не затирает :3.11 или buildcache из feature-веток."""
        self.assertIn('required = {"linux/amd64", "linux/arm64"} if multi_arch else {"linux/amd64"}', self.publish_yml)
        self.assertIn('for path in ("Dockerfile.base", "requirements.txt"):', self.publish_yml)
        self.assertIn('feature_tag = f"{base_repo}:feature-amd64"', self.publish_yml)
        self.assertIn('cache_tag = "buildcache" if multi_arch else "buildcache-feature"', self.publish_yml)
        self.assertIn("BASE_IMAGE=${{ steps.base.outputs.base_tag }}", self.publish_yml)

    def test_docker_publish_orchestration_security_and_smoke(self):
        """CI не дублирует тесты при сборке образа, Trivy прибит по commit SHA, а smoke проверяет PUID/PGID и бинарники."""
        self.assertIn("uses: ./.github/workflows/docker-publish.yml", self.ci_yml)
        self.assertIn("skip_tests: true", self.ci_yml)
        self.assertIn("python scripts/check_docs.py", self.ci_yml)
        self.assertIn("workflow_call:", self.publish_yml)
        self.assertIn("if: ${{ !inputs.skip_tests }}", self.publish_yml)
        self.assertIn("always() && !cancelled() && (needs.test.result == 'success' || needs.test.result == 'skipped')", self.publish_yml)
        self.assertRegex(self.publish_yml, r"uses:\s+aquasecurity/trivy-action@[0-9a-f]{40}")
        self.assertIn("PUID=1000", self.publish_yml)
        self.assertIn("mkvmerge --version", self.publish_yml)
        self.assertIn("ffmpeg -version", self.publish_yml)

    def test_dockerfiles_and_dependabot_hardening(self):
        """Dockerfile содержит HEALTHCHECK, Dockerfile.base требует непустой SQLITE_SHA3_256, Dependabot настроен."""
        self.assertIn("HEALTHCHECK ", self.dockerfile)
        self.assertIn('ARG SQLITE_SHA3_256="', self.dockerfile_base)
        self.assertNotIn('ARG SQLITE_SHA3_256=""', self.dockerfile_base)
        self.assertIn("assert digest == expected", self.dockerfile_base)
        for eco in ('"github-actions"', '"docker"', '"pip"'):
            self.assertIn(eco, self.dependabot)

    def test_embedded_workflow_python_compiles(self):
        """Встроенные Python-скрипты в ci.yml и docker-publish.yml синтаксически корректны."""
        for name, content in (("ci.yml", self.ci_yml), ("docker-publish.yml", self.publish_yml)):
            match = re.search(r"python3 - <<'PY'\n(.*?)\n\s*PY\b", content, re.DOTALL)
            self.assertIsNotNone(match, f"Embedded Python script not found in {name}")
            script = textwrap.dedent(match.group(1))
            compile(script, f"{name}:embedded-python", "exec")


if __name__ == "__main__":
    unittest.main()
