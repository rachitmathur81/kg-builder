import pytest

from kg_builder import llm, pipeline, web
from kg_builder.cli import main
from kg_builder.llm import FoundRelationship, Reply


@pytest.fixture(autouse=True)
def workplace(tmp_path, monkeypatch):
    """Run each test in an empty folder, with a fake key and a fake LLM."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.delenv("KG_MODEL", raising=False)
    monkeypatch.setattr(llm, "connect", lambda config, instructions: fake_llm)
    (tmp_path / "a.txt").write_text("Ada founded Acme.", encoding="utf-8")
    (tmp_path / "dull.txt").write_text("Nothing here.", encoding="utf-8")
    return tmp_path


def fake_llm(prompt):
    if "Ada founded Acme." not in prompt:
        return Reply(relationships=[])
    fact = {
        "start_name": "Ada",
        "start_type": "Person",
        "relationship_type": "FOUNDED",
        "end_name": "Acme",
        "end_type": "Company",
        "segment_number": 1,
    }
    quotes = ["Ada founded Acme.", "This quote is invented."]
    return Reply(relationships=[FoundRelationship(**fact, quote=quote) for quote in quotes])


def test_good_run_writes_files_and_exits_with_zero(workplace, capsys):
    assert main(["a.txt"]) == 0

    [folder] = (workplace / "output").iterdir()
    assert {file.name for file in folder.iterdir()} == {"graph.html", "ontology.ttl"}
    shown = capsys.readouterr().out
    assert "[  0%] a.txt: Reading" in shown
    assert "[100%] a.txt: Done" in shown
    assert "Entities:       2" in shown
    assert "Relationships:  1" in shown
    assert "Dropped:        1" in shown
    assert str(folder) in shown


def test_one_bad_source_still_writes_files_but_exits_with_an_error(workplace, capsys):
    assert main(["a.txt", "missing.pdf"]) == 1

    assert (workplace / "output").exists()
    assert "missing.pdf: file not found" in capsys.readouterr().out


def test_no_relationships_is_explained(workplace, capsys):
    assert main(["dull.txt"]) == 1

    assert not (workplace / "output").exists()
    assert "No relationships were found" in capsys.readouterr().out


def test_missing_key_stops_before_any_source_is_read(monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    assert main(["a.txt"]) == 1

    shown = capsys.readouterr()
    assert "No API key found" in shown.err
    assert "Reading" not in shown.out


def test_no_source_opens_the_web_page(monkeypatch):
    opened = []
    monkeypatch.setattr(web, "serve", lambda: opened.append(True))

    assert main([]) == 0
    assert opened == [True]


def test_help_explains_the_command(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["--help"])

    assert stopped.value.code == 0

    shown = capsys.readouterr().out
    assert "usage: kg-builder" in shown
    assert "Anthropic or OpenAI" in " ".join(shown.split())  # the text may wrap


@pytest.mark.parametrize(
    ("error", "code", "message"),
    [
        (PermissionError("access denied"), 1, "could not be saved: access denied"),
        (KeyboardInterrupt(), 130, "Stopped"),
    ],
)
def test_interruptions_are_explained(monkeypatch, capsys, error, code, message):
    def broken_run(*args, **kwargs):
        raise error

    monkeypatch.setattr(pipeline, "run", broken_run)

    assert main(["a.txt"]) == code
    assert message in capsys.readouterr().err


def test_user_is_told_which_company_receives_the_text(monkeypatch, capsys):
    monkeypatch.setenv("KG_MODEL", "gpt-test")
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")

    main(["a.txt"])

    assert "sent to OpenAI" in capsys.readouterr().out
