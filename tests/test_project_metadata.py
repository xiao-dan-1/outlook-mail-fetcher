from __future__ import annotations

from pathlib import Path
import re
import unittest

import mail_receiver


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_VERSION = "0.3.0"


class ProjectMetadataTests(unittest.TestCase):
    def read_root_file(self, name: str) -> str:
        return (ROOT / name).read_text(encoding="utf-8")

    def test_repository_declares_mit_license_file(self) -> None:
        license_text = self.read_root_file("LICENSE")

        self.assertTrue(license_text.startswith("MIT License"))
        self.assertIn("Copyright (c) 2026 xiao-dan-1", license_text)
        self.assertIn("Permission is hereby granted, free of charge", license_text)
        self.assertIn("THE SOFTWARE IS PROVIDED \"AS IS\"", license_text)

    def test_readme_links_license_section(self) -> None:
        readme = self.read_root_file("README.md")

        self.assertIn("许可为 [MIT](LICENSE)", readme)
        self.assertIn("[MIT License](LICENSE)", readme)

    def test_package_declares_semantic_version(self) -> None:
        version = getattr(mail_receiver, "__version__", None)

        self.assertIsNotNone(version)
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertEqual(version, EXPECTED_VERSION)

        init_file = self.read_root_file("mail_receiver/__init__.py")
        self.assertIn("__version__", init_file)

    def test_readme_documents_project_versioning(self) -> None:
        readme = self.read_root_file("README.md")

        self.assertRegex(readme, re.compile(r"当前版本：`\d+\.\d+\.\d+`"))
        self.assertIn("[CHANGELOG.md](CHANGELOG.md)", readme)

    def test_changelog_documents_current_version(self) -> None:
        changelog = self.read_root_file("CHANGELOG.md")
        version = getattr(mail_receiver, "__version__", "")

        self.assertIn("# Changelog", changelog)
        self.assertIn("## [Unreleased]", changelog)
        self.assertIn("验证码", changelog)

    def test_api_documentation_covers_web_endpoints(self) -> None:
        api_doc = self.read_root_file("docs/api.md")

        self.assertIn("# API Reference", api_doc)
        for endpoint in [
            "POST /api/accounts",
            "POST /api/fetch",
            "POST /api/otp",
            "GET /healthz",
        ]:
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, api_doc)
        self.assertIn("account_text", api_doc)
        self.assertIn("max_workers", api_doc)
        self.assertIn("1..16", api_doc)
        self.assertIn("错误阶段", api_doc)
        self.assertIn("WebSocket /ws/fetch", api_doc)

    def test_readme_has_concise_public_project_structure(self) -> None:
        readme = self.read_root_file("README.md")

        expected_sections = ["# Outlook Mail Fetcher", "## 功能与安全边界", "## 快速开始", "## Docker"]
        last_index = -1
        for section in expected_sections:
            with self.subTest(section=section):
                index = readme.find(section)
                self.assertGreater(index, last_index)
                last_index = index

        self.assertNotIn("本次界面变更摘要", readme)
        self.assertNotIn("Outlook 邮件调试台", readme.splitlines()[0])
        self.assertLessEqual(len(readme.splitlines()), 180)
        self.assertIn("mail_receiver.fastapi_server", readme)
        self.assertIn("npm run build", readme)


if __name__ == "__main__":
    unittest.main()
