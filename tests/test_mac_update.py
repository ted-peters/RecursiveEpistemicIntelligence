"""Exercise the Mac launchers on disposable clones without network or package installs."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
LEGACY = "challenge8-structured-output"
OFFICIAL = "https://github.com/ted-peters/RecursiveEpistemicIntelligence.git"


@unittest.skipUnless(shutil.which("git") and Path("/bin/bash").exists(), "Git and Bash required")
class MacUpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = dict(os.environ, HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file")
        self.env.pop("REI_INSTALL_DIR", None)
        self.remote = self.root / "upstream"
        self.clone = self.root / "RecursiveEpistemicIntelligence"
        self.scripts = self.root / "downloaded release" / "scripts"
        self.scripts.mkdir(parents=True)
        for name in ("Start-REI.command", "Start-REI-with-Updates.command", "Update-REI.command"):
            source = (SCRIPTS / name).read_text()
            # Allow the fixture as a trusted origin in the disposable script only.
            (self.scripts / name).write_text(source.replace(OFFICIAL, str(self.remote)))
        self.git(self.root, "init", "-b", "main", str(self.remote))
        (self.remote / "scripts").mkdir()
        (self.remote / "scripts/start_rei_mac.sh").write_text('echo "Started in $PWD"\n')
        (self.remote / "rei0").mkdir()
        (self.remote / "rei0/__init__.py").touch()
        (self.remote / "pyproject.toml").touch()
        (self.remote / ".gitignore").write_text(".venv/\n.env\n")
        self.initial = self.commit(self.remote)
        self.git(self.remote, "branch", LEGACY)
        self.git(self.root, "clone", "-b", LEGACY, str(self.remote), str(self.clone))
        python = self.clone / ".venv/bin/python"
        python.parent.mkdir(parents=True)
        python.write_text('#!/bin/bash\necho "$*"\n')
        python.chmod(0o755)

    def git(self, folder, *args):
        result = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                                 *args], cwd=folder, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit(self, folder):
        self.git(folder, "add", ".")
        self.git(folder, "commit", "-m", "Fixture update")
        return self.git(folder, "rev-parse", "HEAD")

    def release(self, content="first"):
        (self.remote / "rei0/activity_subgroups.py").write_text(content)
        return self.commit(self.remote)

    def launch(self, name="Update-REI.command", *, success=True, folder=None):
        result = subprocess.run(["/bin/bash", str((folder or self.scripts) / name)], cwd=self.root,
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr + result.stdout)
        return result.stdout + result.stderr

    def test_migration_and_future_fast_forward(self):
        first = self.release()
        self.assertIn("pip install --disable-pip-version-check -e .", self.launch())
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD"), first)
        self.assertEqual(self.git(self.clone, "rev-parse", LEGACY), self.initial)
        self.assertEqual(self.git(self.clone, "rev-parse", "--abbrev-ref", "@{u}"), "origin/main")
        second = self.release("second")
        self.assertIn(f"Started in {self.clone}", self.launch("Start-REI-with-Updates.command"))
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD"), second)
        self.launch()
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD"), second)

    def test_refuse_untrusted_origin_and_old_release(self):
        self.assertIn("official REI origin", self.launch(success=False, folder=SCRIPTS))
        self.assertIn("does not yet contain", self.launch(success=False))
        self.assertEqual(self.git(self.clone, "branch", "--show-current"), LEGACY)

    def test_decline_local_edits_and_unrelated_work(self):
        self.release()
        private = self.clone / "draft.txt"
        private.write_text("unfinished")
        self.assertIn("local changes", self.launch(success=False))
        self.assertEqual(private.read_text(), "unfinished")
        head = self.commit(self.clone)
        self.assertIn("fast-forward", self.launch(success=False))
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD"), head)
        self.git(self.clone, "switch", "-c", "my-work")
        self.assertIn("my-work", self.launch(success=False))
        self.assertEqual(self.git(self.clone, "branch", "--show-current"), "my-work")

    def test_never_overwrite_ignored_files(self):
        self.release()
        self.launch()
        (self.clone / ".env").write_text("my settings")
        (self.remote / ".env").write_text("different")
        self.git(self.remote, "add", "--force", ".env")
        self.commit(self.remote)
        self.launch(success=False)
        self.assertEqual((self.clone / ".env").read_text(), "my settings")

    def test_unpacked_launcher_uses_sibling_only(self):
        (self.scripts / "start_rei_mac.sh").write_text('echo "$0"\n')
        self.assertIn(str(self.scripts / "start_rei_mac.sh"), self.launch("Start-REI.command"))
        self.assertEqual(self.git(self.clone, "branch", "--show-current"), LEGACY)
