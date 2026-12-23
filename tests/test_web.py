import threading
from io import BytesIO

import pytest

from kg_builder import llm, pipeline, web
from kg_builder.llm import FoundRelationship, Reply


def fake_llm(prompt):
    if "Ada founded Acme." not in prompt:
        return Reply(relationships=[])
    return Reply(
        relationships=[
            FoundRelationship(
                start_name="Ada",
                start_type="Person",
                relationship_type="FOUNDED",
                end_name="Acme",
                end_type="Company",
                segment_number=1,
                quote="Ada founded Acme.",
            )
        ]
    )


@pytest.fixture
def app(tmp_path, monkeypatch):
    """The web application in an empty folder, with a fake key and a fake LLM."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.delenv("KG_MODEL", raising=False)
    monkeypatch.setattr(llm, "connect", lambda config, instructions: fake_llm)
    return web.create_app()


@pytest.fixture
def client(app):
    return app.test_client()


def post(client, *files, urls=(), **options):
    data = {"file": [(BytesIO(content), name) for name, content in files], "url": list(urls)}
    return client.post("/build", data=data, **options)


def build(app, client, *files):
    """Start a build, wait for it and return the final status."""
    assert post(client, *files).status_code == 200
    app.extensions["build"].wait()
    return client.get("/status").json


GOOD = ("a.txt", b"Ada founded Acme.")


def test_page_says_who_receives_the_text(client):
    page = client.get("/")

    assert page.status_code == 200
    assert "is sent to Anthropic for analysis" in page.text


def test_page_explains_a_missing_key(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    assert "No API key found" in client.get("/").text
    answer = post(client, GOOD)
    assert answer.status_code == 400
    assert "No API key found" in answer.json["error"]


def test_build_gives_a_summary_and_both_files(app, client):
    status = build(app, client, GOOD)

    assert status["state"] == "finished"
    assert status["sources"] == [{"name": "a.txt", "message": "Done", "state": "done"}]
    assert status["result"]["entities"] == 2
    assert status["result"]["relationships"] == 1
    graph = client.get("/result/graph.html")
    assert "a.txt, chunk 1" in graph.text
    ontology = client.get("/result/ontology.ttl")
    assert b"Ada founded Acme." in ontology.data
    assert "attachment" in ontology.headers["Content-Disposition"]


def test_failed_source_is_explained_without_showing_temporary_folders(app, client):
    status = build(app, client, GOOD, ("empty.txt", b""), ("photo.png", b"x"))

    assert status["result"]["used"] == 1
    assert status["result"]["failed"] == 2
    _, empty, photo = status["sources"]
    assert empty["state"] == "failed"
    assert empty["message"].startswith("contains no text")
    assert photo["message"].startswith("this type is not supported")


def test_no_relationships_means_no_files(app, client):
    status = build(app, client, ("dull.txt", b"Nothing here."))

    assert status["result"]["folder"] is None
    assert client.get("/result/graph.html").status_code == 404


def test_files_with_the_same_name_are_both_used(app, client):
    assert build(app, client, GOOD, GOOD)["result"]["used"] == 2


def test_web_addresses_are_passed_on(app, client, monkeypatch):
    seen = []
    real_run = pipeline.run

    def spy(sources, *args, **kwargs):
        seen.extend(sources)
        return real_run([], *args, **kwargs)

    monkeypatch.setattr(pipeline, "run", spy)
    post(client, urls=["https://example.com/a", " "])
    app.extensions["build"].wait()

    assert seen == ["https://example.com/a"]


def test_nothing_chosen_is_reported(client):
    answer = post(client, urls=["  "])

    assert answer.status_code == 400
    assert "at least one" in answer.json["error"]


def test_only_one_build_runs_at_a_time(app, client, monkeypatch):
    finish = threading.Event()

    def slow_llm(prompt):
        finish.wait(timeout=10)
        return fake_llm(prompt)

    monkeypatch.setattr(llm, "connect", lambda config, instructions: slow_llm)
    try:
        assert post(client, GOOD).json["state"] == "running"
        assert post(client, GOOD).status_code == 409
    finally:
        finish.set()
    app.extensions["build"].wait()

    assert build(app, client, GOOD)["state"] == "finished"


@pytest.mark.parametrize(
    ("error", "message"),
    [(RuntimeError("secret detail"), "Something went wrong"), (OSError(), "could not be saved")],
)
def test_unexpected_failure_ends_the_build(app, client, monkeypatch, error, message):
    def broken_run(*args, **kwargs):
        raise error

    monkeypatch.setattr(pipeline, "run", broken_run)

    status = build(app, client, GOOD)

    assert status["state"] == "finished"
    assert message in status["error"]
    assert "secret detail" not in status["error"]


def test_uploads_are_deleted_after_the_build(app, client, tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(web.tempfile, "tempdir", str(uploads))

    build(app, client, GOOD)

    assert list(uploads.iterdir()) == []


def test_too_large_upload_is_explained(app, client):
    app.config["MAX_CONTENT_LENGTH"] = 100

    answer = post(client, ("big.txt", b"a" * 1000))

    assert answer.status_code == 413
    assert "too large" in answer.json["error"]


def test_other_websites_are_refused(client):
    assert post(client, GOOD, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 403
    assert client.get("/status").json["state"] == "idle"


def test_own_page_is_accepted(app, client):
    answer = post(client, GOOD, headers={"Origin": "http://localhost"})
    app.extensions["build"].wait()

    assert answer.status_code == 200


@pytest.mark.parametrize("name", ["secret.txt", "..%2F..%2F.env", "graph.html"])
def test_only_result_files_can_be_opened(client, name):
    assert client.get(f"/result/{name}").status_code == 404


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("Zoë 東京.pdf", "Zoë 東京.pdf"),
        ("../../.env", "env"),
        (r"C:\temp\a.txt", "a.txt"),
        ('a<b>:"c?.txt', "a_b___c_.txt"),
        ("..", "file"),
    ],
)
def test_file_names_are_made_safe(given, expected):
    assert web._safe_name(given) == expected
