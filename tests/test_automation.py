"""Release and contribution contract checks."""

import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
GITHUB = ROOT / ".github"


class AutomationTests(unittest.TestCase):
    def test_console_javascript(self):
        if not shutil.which("node"):
            self.skipTest("Node.js is required in CI")
        subprocess.run(["node", str(ROOT / "tests/console.cjs")], check=True, timeout=20)

    def test_contribution_links_and_versions(self):
        meta = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))
        version = meta["project"]["version"]
        for rel in (
            "CHANGELOG.md",
            "README.md",
            "README.en.md",
            "docs/images/platforms.svg",
            "docs/deployment.md",
            "compose.offline.yaml",
        ):
            self.assertIn(version, (ROOT / rel).read_text("utf8"))
        for p in [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md")]:
            for url in re.findall(r"\]\(([^)]+)\)", p.read_text("utf8")):
                if "://" not in url and not url.startswith("#"):
                    target = (p.parent / unquote(url.split("#")[0])).resolve()
                    self.assertTrue(
                        target.is_relative_to(ROOT) and target.exists(), f"{p.name}: {url}"
                    )

    def test_wslc_image_inventory_formats(self):
        from unittest.mock import patch

        with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
            from package import wslc_tags
        row = b'{"Repository":"birdview","Tag":"v1"}'
        self.assertEqual(wslc_tags(row + b"\n" + row), ["birdview:v1", "birdview:v1"])
        self.assertEqual(wslc_tags(b"[" + row + b"]"), ["birdview:v1"])
        self.assertEqual(wslc_tags(b""), [])

    def test_candidate_output_refuses_existing_or_project_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            for dest in [ROOT / "dist", Path(directory)]:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(ROOT / "scripts/package.py"),
                        "python",
                        "--output",
                        str(dest),
                    ],
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"output", result.stderr.lower())
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_reviewed_inventory_survives_git_ignore(self):
        if not shutil.which("git"):
            self.skipTest("Git required in CI")
        names = (ROOT / "scripts/public-files.txt").read_text("utf8").splitlines()
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run(["git", "init", "-q", directory], check=True)
            shutil.copyfile(ROOT / ".gitignore", Path(directory) / ".gitignore")
            paths = names + [
                "settings/camera.json",
                "recordings/sample.mkv",
                ".env",
                "state/cache/demo.npz",
            ]
            check = subprocess.run(
                ["git", "-c", "core.excludesFile=", "check-ignore", "--no-index", "-z", "--stdin"],
                cwd=directory,
                input=("\0".join(paths) + "\0").encode(),
                capture_output=True,
                check=True,
            )
            self.assertEqual(set(check.stdout.decode().strip("\0").split("\0")), set(paths[-4:]))


@unittest.skipUnless(
    importlib.util.find_spec("yaml"), "Install requirements-dev.txt for workflow tests"
)
class CommunityTests(unittest.TestCase):
    def load(self, path):
        import yaml

        return yaml.safe_load((GITHUB / path).read_text("utf8"))

    def test_issue_forms(self):
        self.assertFalse(self.load("ISSUE_TEMPLATE/config.yml")["blank_issues_enabled"])
        forms = sorted((GITHUB / "ISSUE_TEMPLATE").glob("*.yml"))
        self.assertEqual({p.stem for p in forms}, {"config", "bug", "feature", "camera"})
        for path in forms:
            if path.stem == "config":
                continue
            form = self.load(path.relative_to(GITHUB))
            self.assertTrue(form["name"] and form["description"])
            self.assertLessEqual(len(form["name"]), 64)
            body = form["body"]
            self.assertIn("公开", body[0]["attributes"]["value"])
            ids = set()
            for field in body[1:]:
                self.assertNotIn(field["id"], ids)
                self.assertRegex(field["id"], r"^[a-zA-Z0-9_-]+$")
                ids.add(field["id"])
                self.assertTrue(field["attributes"]["label"])
                if field["type"] == "dropdown":
                    self.assertGreater(len(field["attributes"]["options"]), 1)
            self.assertEqual(body[-1]["id"], "privacy")
            self.assertIs(body[-1]["attributes"]["options"][0]["required"], True)
        self.assertIn("隐私", (GITHUB / "PULL_REQUEST_TEMPLATE.md").read_text("utf8"))

    def test_workflows_are_read_only_and_artifact_retention_is_opt_in(self):
        ci = self.load("workflows/ci.yml")
        package = self.load("workflows/package.yml")
        self.assertEqual(
            set(ci["on"]), {"push", "pull_request", "workflow_dispatch", "workflow_call"}
        )
        self.assertEqual(set(package["on"]), {"workflow_dispatch"})
        self.assertIs(
            package["on"]["workflow_dispatch"]["inputs"]["retain_artifacts"]["default"], False
        )
        self.assertEqual(package["jobs"]["checks"]["uses"], "./.github/workflows/ci.yml")
        self.assertEqual(package["jobs"]["build"]["needs"], "checks")
        matrix = package["jobs"]["build"]["strategy"]["matrix"]["include"]
        self.assertEqual(
            {job["target"] for job in matrix}, {"python", "media", "windows", "docker"}
        )
        for workflow in (ci, package):
            self.assertEqual(workflow["permissions"], {"contents": "read"})
            for job in workflow["jobs"].values():
                for step in job.get("steps", []):
                    action = step.get("uses", "")
                    if action:
                        self.assertRegex(action, r"^actions/[\w-]+@[a-f0-9]{40}$")
                    if action.startswith("actions/checkout@"):
                        self.assertIs(step["with"]["persist-credentials"], False)
                    if action.startswith("actions/upload-artifact@"):
                        self.assertIs(workflow, package)
                        self.assertEqual(step["if"], "inputs.retain_artifacts")
                    self.assertNotRegex(
                        step.get("run", ""), r"\b(?:git push|docker push|gh release|twine upload)\b"
                    )
