# Architecture (v1)

Status: agreed 2026-12-23. The modules below are built in the order given in section 8.

`INTENT.md` says why, `SPEC.md` says what the application must do, and this file says how it is built. Codes such as (E3) refer to `SPEC.md`.

## 1. Overview
The application is a pipeline: each step takes data in, returns data, and knows nothing about the steps around it. The UI and the command line are two thin front doors to the same pipeline (S3).

```
 cli.py ──┐
          ├─> pipeline.py
 web.py ──┘       │
                  ├─ 1. loaders.py      source      -> segments
                  ├─ 2. batching.py     segments    -> batches
                  ├─ 3. extractor.py    batch + LLM -> checked relationships
                  ├─ 4. graph.py        all sources -> one merged graph
                  └─ 5. export_html.py  graph       -> graph.html
                        export_ttl.py   graph       -> ontology.ttl
```

## 2. Data passed between steps
Plain dataclasses in `models.py`:

| Name | Holds |
|---|---|
| `Segment` | A piece of source text and its location: one PDF page, one CSV row, or one chunk of a text file or web page |
| `Evidence` | A quote and its location |
| `Relationship` | Start entity, type, end entity, evidence list |
| `Entity` | Name and type |
| `Graph` | Merged entities and relationships |
| `RunResult` | Output folder, failed sources with reasons, and counts for the summary (O6) |

The location is attached when text is loaded and never separated from it. That is what makes every edge traceable.

## 3. Modules
All in `src/kg_builder/`. Each has a matching test file.

| Module | Responsibility |
|---|---|
| `models.py` | The dataclasses above, and `SourceError` for problems the user can act on |
| `config.py` | Reads the model name and the matching API key from the environment or `.env` (S5, S6) |
| `loaders.py` | One loader per input type; checks type, size and empty content (I1 to I5) |
| `batching.py` | Groups small segments so that one LLM call covers several |
| `llm.py` | Connects to Anthropic or OpenAI, and turns their failures into clear messages |
| `extractor.py` | Builds the prompt, asks the LLM, checks each quote (E1 to E3) |
| `graph.py` | Merges entities and relationships (M1 to M4) |
| `export_html.py` | Writes `graph.html` (O2, O3, O5) |
| `export_ttl.py` | Writes `ontology.ttl` (O4) |
| `pipeline.py` | Runs the steps, reports progress, carries on when a source fails (X1) |
| `cli.py` | Command line, exit codes (S2, X2); starts the UI when no source is given |
| `web.py` | Local web UI (S1, S4) |

Only `loaders.py` fetches web pages, and only `llm.py` talks to an LLM. Everything else is tested without either.

## 4. How the main steps work

### Loading
- PDF: `pypdf`, one segment per page.
- URL: `trafilatura`, which keeps the main content and drops menus.
- Text and URL content: split into chunks of about 2,000 characters, at paragraph or sentence breaks where possible.
- CSV: Python's `csv` module, one segment per row.

### Extraction
1. A batch holds up to about 6,000 characters. Each segment in it carries a number.
2. The LLM returns relationships in a fixed structure: start entity, type, end entity, segment number, exact quote.
3. The code looks for the quote in that segment, ignoring spacing. If it is in another segment of the batch, the location is corrected. If it is in none, the relationship is dropped and counted.
4. Batches run one after another. Each prompt lists the types used so far, so the LLM reuses `WORKS_FOR` instead of inventing `EMPLOYED_BY`.

Source text is marked in the prompt as data, not instructions. A misleading document could still produce wrong relationships, but the LLM has no tools, so it cannot act on the user's computer.

### Merging
Entities are matched on a key: the name in lower case with extra spaces removed. The first spelling seen is displayed.

### HTML output
A small Jinja template of our own, with the vis-network drawing library embedded in the file, so it works offline. Clicking an edge opens a side panel listing its quotes and locations. All source text is inserted as text, never as HTML (O5).

### Turtle output
Each entity type becomes a class and each relationship type a property. Each relationship is written as a direct link, plus an `rdf:Statement` that holds its quotes and locations.

### Web UI
- One page, served by Flask on `127.0.0.1` only. Requests that come from other websites are refused.
- A build runs in a background thread, one at a time, and the page asks for progress every second.
- Uploads go to a temporary folder that is deleted after the build.

## 5. Decisions

| # | Decision | Why | Alternative not chosen |
|---|---|---|---|
| D1 | Local web page using Flask | Small, easy to test, and teaches how the web works | Streamlit: less code, but hides how it works. Desktop window: harder to test |
| D2 | Own HTML template with vis-network, not `pyvis` | The `pyvis` 0.3.2 template loads Bootstrap from the internet and can insert popup text as HTML, which conflicts with O2 and O5 | `pyvis`: less code to write |
| D3 | LLM access through `langchain-anthropic` and `langchain-openai`, both inside `llm.py` | One way to ask for structured replies from two providers, so models can be compared on the same source | Each provider's own SDK: fewer layers, but two sets of code |
| D4 | Structured replies use `method="json_schema"` | Claude Opus 5.6 rejects forced tool calls, which are the basis of LangChain's default method | Parsing free text: fragile |
| D5 | Default model `claude-opus-5-6`, changeable with `KG_MODEL` | Best starting quality; a cheaper model can be compared later | A cheaper default |
| D6 | The LLM is passed in to the extractor | Tests pass in a fake, so no real LLM is called (Q1) | Patching the library in tests |
| D7 | Batches run one at a time | Consistent types and simple progress | Parallel calls: faster, less consistent |

## 6. Dependency changes
- Add: `flask` and `langchain-openai`. Also `jinja2`, `anthropic`, `openai` and `pydantic`, which other packages already bring in but our code imports directly.
- Remove: `langchain-neo4j` (no database in v1), `pyvis` (D2), and `langchain` (only `langchain-anthropic` and `langchain-text-splitters` are needed).
- Copy into the project: the vis-network script, with its licence.

## 7. Known limits
- A relationship is missed if no single segment contains a quote that supports it, for example a sentence split across two PDF pages.
- Checking a quote proves that the text exists, not that the LLM understood it correctly.
- Pages that need JavaScript to show their content may fail to load.

## 8. Build order
One module at a time, each with its test and its own commit:

1. `models.py`, dependency changes, and CI running `pytest` and `ruff`
2. `loaders.py`: text, then CSV, PDF and URL
3. `batching.py`
4. `extractor.py` with a fake LLM, and `config.py`
5. `graph.py`
6. `export_ttl.py`
7. `export_html.py`
8. `pipeline.py` and `cli.py`: the first complete run
9. `web.py`
10. README and the acceptance checks in `SPEC.md`
