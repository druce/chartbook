import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "publish.sh"


@pytest.fixture
def repo(tmp_path):
    """A project with a bare repository standing in for GitHub."""
    root, remote = tmp_path / "project", tmp_path / "remote.git"
    git = lambda *a, cwd=root: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
    (root / "output").mkdir(parents=True)
    git("init", "-q", "--bare", str(remote), cwd=tmp_path)
    git("init", "-q", "-b", "work")
    git("config", "user.email", "owner@example.org"), git("config", "user.name", "Owner"), git("remote", "add", "origin", str(remote))
    shutil.copy(SCRIPT, root)
    (root / ".env").write_text("# keys\nFRED_API_KEY=abc123fredkey\nexport FMP_API_KEY='xyz789fmpkey'\nEMPTY=\n")
    (root / "output" / "chartbook.html").write_text("<html>first</html>")
    git("add", "publish.sh"), git("commit", "-qm", "start")
    run = lambda: subprocess.run(["bash", "publish.sh"], cwd=root, capture_output=True, text=True, env={**os.environ, "HOME": str(tmp_path / "home")})
    return root, remote, git, run


def test_only_the_page_is_published_and_replaces_the_last_one(repo):
    root, remote, git, run = repo
    before = git("status", "--porcelain"), git("rev-parse", "HEAD")
    assert run().returncode == 0
    (root / "output" / "chartbook.html").write_text("<html>second</html>")
    assert run().returncode == 0
    assert git("ls-tree", "-r", "--name-only", "gh-pages", cwd=remote).split() == [".nojekyll", "index.html"]
    assert git("show", "gh-pages:index.html", cwd=remote) == "<html>second</html>" and git("show", "gh-pages:.nojekyll", cwd=remote) == ""
    assert git("rev-list", "--count", "gh-pages", cwd=remote) == "1" and git("branch", "--format=%(refname:short)", cwd=remote) == "gh-pages"
    assert (git("status", "--porcelain"), git("rev-parse", "HEAD")) == before


@pytest.mark.parametrize("found", ["abc123fredkey", "xyz789fmpkey", "OWNER@example.org", "/Users/someone/projects", "file:///tmp/x"])
def test_a_page_with_private_text_is_not_published(repo, found):
    root, remote, git, run = repo
    (root / "output" / "chartbook.html").write_text(f"<html>{found}</html>")
    done = run()
    assert done.returncode != 0 and "Not published" in done.stderr and git("branch", cwd=remote) == ""
    assert "abc123fredkey" not in done.stdout + done.stderr and "xyz789fmpkey" not in done.stdout + done.stderr


def test_nothing_to_publish_is_explained(repo):
    root, _, _, run = repo
    (root / "output" / "chartbook.html").unlink()
    assert "run the notebook first" in run().stderr


def test_text_of_the_chart_library_is_not_private(repo):
    root, _, _, run = repo
    (root / "output" / "chartbook.html").write_text('<script>/* @author Someone <someone@library.org> */ if (origin !== "file://") {}</script>')
    assert run().returncode == 0
