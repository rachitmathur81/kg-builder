"""The local web page: choose sources, start a build, open the results."""

import logging
import re
import secrets
import tempfile
import threading
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory
from werkzeug.datastructures import FileStorage
from werkzeug.serving import make_server

from kg_builder.config import Config, ConfigError, load_config

ADDRESS = "127.0.0.1"  # reachable from this computer only
ASSETS = Path(__file__).parent / "assets"
MAX_UPLOAD_BYTES = 100_000_000
RESULT_FILES = ("graph.html", "ontology.ttl")

logger = logging.getLogger(__name__)


def serve() -> None:
    """Open the page in the browser and answer it until the user presses Ctrl+C."""
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server(ADDRESS, 0, create_app(), threaded=True)  # 0 means any free port
    url = f"http://{ADDRESS}:{server.server_port}/"
    print(f"KG Builder is running at {url}\nPress Ctrl+C to stop it.", flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


def create_app() -> Flask:
    """Build the web application. Each one keeps track of its own build."""
    app = Flask(__name__, template_folder=ASSETS, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
    build = Build()
    app.extensions["build"] = build

    @app.before_request
    def refuse_other_websites():
        """Stop a website open in the same browser from using this page."""
        own_address = request.host_url.rstrip("/")
        if request.host.split(":")[0] not in (ADDRESS, "localhost"):
            abort(403)
        if request.method == "POST" and request.headers.get("Origin", own_address) != own_address:
            abort(403)

    @app.get("/")
    def page():
        try:
            provider, problem = load_config().provider.name, None
        except ConfigError as error:
            provider, problem = None, str(error)
        nonce = secrets.token_urlsafe(16)
        html = render_template("index.html", provider=provider, problem=problem, nonce=nonce)
        policy = (
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; "
            "connect-src 'self'"
        )
        return html, {"Content-Security-Policy": policy}

    @app.post("/build")
    def start_build():
        files = [file for file in request.files.getlist("file") if file.filename]
        urls = [url.strip() for url in request.form.getlist("url") if url.strip()]
        if not files and not urls:
            return jsonify(error="Add at least one file or web page."), 400
        try:
            config = load_config()
        except ConfigError as error:
            return jsonify(error=str(error)), 400
        if not build.start(files, urls, config):
            return jsonify(error="A build is already running. Wait for it to finish."), 409
        return jsonify(build.status())

    @app.errorhandler(413)
    def too_large(error):
        return jsonify(error="These files are too large. Add fewer or smaller files."), 413

    @app.get("/status")
    def status():
        return jsonify(build.status())

    @app.get("/result/<name>")
    def result(name: str):
        if name not in RESULT_FILES or build.output_folder is None:
            abort(404)
        return send_from_directory(
            build.output_folder, name, as_attachment=name.endswith(".ttl"), max_age=0
        )

    return app


class Build:
    """Runs one build at a time in the background, and remembers how it is going.

    The background thread writes the status while web requests read it, so both
    take the lock first.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._status: dict = {"state": "idle"}
        self._thread: threading.Thread | None = None
        self.output_folder: Path | None = None

    def status(self) -> dict:
        with self._lock:
            sources = [dict(source) for source in self._status.get("sources", [])]
            return {**self._status, "sources": sources}

    def wait(self) -> None:
        """Wait until the current build has finished."""
        if self._thread:
            self._thread.join()

    def start(self, files: Sequence[FileStorage], urls: Sequence[str], config: Config) -> bool:
        """Start a build, or return False if one is already running."""
        with self._lock:
            if self._status["state"] == "running":
                return False
            self._status = {"state": "running", "fraction": 0, "sources": []}
            self.output_folder = None
        # Uploads must be saved now: they are gone once this request is answered.
        uploads = tempfile.TemporaryDirectory(prefix="kg-builder-", ignore_cleanup_errors=True)
        try:
            names = _save_uploads(files, Path(uploads.name))
        except OSError:
            uploads.cleanup()
            self._finish(error="The files could not be saved. Check your free disk space.")
            return True
        names.update({url: url for url in urls})
        with self._lock:
            self._status["sources"] = [
                {"name": name, "message": "Waiting", "state": "waiting"} for name in names.values()
            ]
        self._thread = threading.Thread(
            target=self._run, args=(names, config, uploads), daemon=True
        )
        self._thread.start()
        return True

    def _run(
        self, names: dict[str, str], config: Config, uploads: tempfile.TemporaryDirectory
    ) -> None:
        """Do the build. names maps each source to the name shown to the user."""
        position = {source: index for index, source in enumerate(names)}

        def report(progress) -> None:
            state = {"Done": "done", "Failed": "failed"}.get(progress.message, "running")
            with self._lock:
                self._status["fraction"] = progress.fraction
                self._status["sources"][position[progress.source]].update(
                    message=progress.message, state=state
                )

        try:
            # Imported here because these take seconds to load, and the page should open at once.
            from kg_builder.extractor import INSTRUCTIONS
            from kg_builder.llm import connect
            from kg_builder.pipeline import run

            result = run(list(names), connect(config, INSTRUCTIONS), report=report)
        except OSError:
            logger.exception("Could not save the results")
            self._finish(error="The results could not be saved. Check your free disk space.")
            return
        except Exception:
            # Without this the page would wait for ever. The details go to the terminal.
            logger.exception("The build failed")
            self._finish(error="Something went wrong. The details are in the terminal window.")
            return
        finally:
            uploads.cleanup()

        with self._lock:
            for failure in result.failed_sources:
                name = names[failure.source]
                reason = failure.reason.replace(failure.source, name).removeprefix(f"{name}: ")
                self._status["sources"][position[failure.source]]["message"] = reason
        if result.output_folder:
            self.output_folder = result.output_folder.resolve()
        self._finish(
            result={
                "used": len(result.sources_used),
                "failed": len(result.failed_sources),
                "entities": result.entity_count,
                "relationships": result.relationship_count,
                "dropped": result.dropped_count,
                "folder": str(self.output_folder) if self.output_folder else None,
            }
        )

    def _finish(self, **outcome) -> None:
        with self._lock:
            self._status.update(state="finished", fraction=1, **outcome)


def _save_uploads(files: Sequence[FileStorage], folder: Path) -> dict[str, str]:
    """Save each file in its own folder, so two may share a name. Return path -> name."""
    names = {}
    for number, file in enumerate(files):
        name = _safe_name(file.filename or "")
        path = folder / str(number) / name
        path.parent.mkdir()
        file.save(path)
        names[str(path)] = name
    return names


def _safe_name(name: str) -> str:
    """Keep only the file name, without any folders or characters Windows forbids."""
    name = re.split(r"[/\\]", name)[-1]
    return re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(". ") or "file"
