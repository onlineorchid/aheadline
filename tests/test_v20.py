"""Version 2.0: the new name, the documentation, and what belongs in the repository."""
import re
import sys
from pathlib import Path

import pytest

from aheadline import VERSION, door, health, licences

from test_web import signed_in, site  # noqa: F401

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
DOCS = [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")]
SOURCE = [f for f in ROOT.rglob("*") if f.is_file() and not {".git", ".venv", "data", "dist", "__pycache__", ".pytest_cache"} & set(f.relative_to(ROOT).parts[:1]) and "__pycache__" not in f.parts and not f.name.startswith("config.yaml") and f.name != "files.sha256"]


def test_the_old_name_is_only_where_it_belongs():
    """The installer has to find an earlier installation, and the documentation explains the move."""
    may = {"setup.sh", "README.md", "CHANGELOG.md", "installation.md", "architecture.md", "database.md", "door.py", "config.v2.yaml"}
    found = [str(f.relative_to(ROOT)) for f in SOURCE if f.suffix not in (".woff2", ".png", ".b64") and f.name not in may and not f.name.startswith("test_") and "newsradar" in f.read_text(encoding="utf-8", errors="ignore").lower()]
    assert not found


def test_reference_documentation_is_current():
    import diagrams
    import docs
    old = [f.name for made in (docs.files(), diagrams.files()) for f, text in made.items() if not f.exists() or f.read_text(encoding="utf-8") != text]
    assert not old, "run scripts/docs.py and scripts/diagrams.py"
    assert set(docs.tables()) == set(docs.TABLES)
    assert all(about for *_, about in docs.handlers()), "every address needs a sentence in web.py"


def _anchor(heading):
    return re.sub(r"[^\w\- ]", "", re.sub(r"[`*]|\[([^]]*)\]\([^)]*\)", r"\1", heading).strip().lower()).replace(" ", "-")


@pytest.mark.parametrize("path", DOCS, ids=lambda f: f.name if f.parent == ROOT else f"docs/{f.name}")
def test_links_in_the_documentation_lead_somewhere(path):
    text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
    for target in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|srcset)="([^"]+)"', text):
        if re.match(r"https?://|mailto:", target):
            continue
        name, _, part = target.partition("#")
        f = (path.parent / name).resolve() if name else path
        assert f.exists(), target
        if part and f.suffix == ".md":
            body = re.sub(r"```.*?```", "", f.read_text(encoding="utf-8"), flags=re.S)
            assert part in {_anchor(h) for h in re.findall(r"^#+ (.+)$", body, re.M)}, target


def test_owner_and_licence():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith(f"Required Notice: Copyright {licences.OWNER['since']} {licences.OWNER['name']} ") and "# PolyForm Noncommercial License 1.0.0" in text and licences.OWNER["url"] in text
    for name in ("README.md", "AUTHORS.md", "NOTICE", "SECURITY.md", "CONTRIBUTING.md"):
        assert licences.OWNER["mail"] in (ROOT / name).read_text(encoding="utf-8"), name
    for name in ("README.md", "AUTHORS.md", "NOTICE"):
        t = (ROOT / name).read_text(encoding="utf-8")
        assert licences.OWNER["name"] in t and licences.OWNER["profile"] in t, name


def test_the_author_is_no_contact_of_yours(signed_in):  # noqa: F811
    """Whoever runs a copy must not send the address of the author to the sites that are read."""
    assert licences.OWNER["mail"] not in signed_in.service.cfg["user_agent"] and signed_in("GET", "/api/about")[1]["owner"] == licences.OWNER
    for f in (ROOT / "aheadline").rglob("*.py"):
        assert f.name == "licences.py" or licences.OWNER["mail"] not in f.read_text(encoding="utf-8"), f.name
    assert licences.OWNER["mail"] not in (ROOT / "config.default.yaml").read_text(encoding="utf-8")


def test_changelog_knows_this_version():
    assert health.VERSION == VERSION and re.search(rf"^## {re.escape(VERSION)}(, |$)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)


def test_git_ignores_what_is_yours():
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert {"/config.yaml", "/data/", ".env", "*.pem", "*.db", "/files.sha256", "/.venv/"} <= set(rules)


def test_invitations_of_before_still_work(tmp_path):
    guests = door.Guests(str(tmp_path / "x.db"))
    code = guests.invite("Ann", 7)
    assert code.startswith("ah-") and door.CODE.fullmatch(code) and door.CODE.fullmatch("nr-" + "a" * 26) and guests.check(code)


def test_data_of_before_is_found(tmp_path, monkeypatch):
    """Settings from which the line with the database was removed still find it under its first name."""
    from aheadline import config
    monkeypatch.chdir(tmp_path)
    assert config.parse("sources: {}")["database"] == "data/aheadline.db"
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "radar.db").touch()
    assert config.parse("sources: {}")["database"] == "data/radar.db"


def test_the_documentation_is_written_for_strangers():
    """The repository is public: nobody needs a key to read it, and every part of others comes with its licence."""
    for f in DOCS:
        text = f.read_text(encoding="utf-8")
        assert "git@github.com" not in text and "epository is private" not in text and "or a sale" not in text, f.name
    texts = (ROOT / "THIRD_PARTY_LICENCES.txt").read_text(encoding="utf-8")
    assert all(name in texts for name in ("python-holidays", "pytickersymbols", "world-atlas")) and texts.count("Permission ") >= 3
