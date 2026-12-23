# Intent
Build a small application with a simple local UI that accepts documents or web addresses and turns their content into an explorable knowledge graph. The second goal is to learn software engineering by building it.

## In scope (v1)
- **Interface:** a simple UI, run locally, is the main way in. The user picks files or pastes URLs, starts the build and opens the result.
- **Inputs:** text, PDF, URL and CSV. One run accepts several sources and merges matching entities into one graph.
- **Size:** up to about 20 pages per source. Larger sources get a clear message, not a silent failure or cut-off.
- **CSV:** each row is turned into text and goes through the same LLM extraction as other sources.
- **Outputs, per run:**
  - `graph.html`: the explorable graph.
  - One ontology file in Turtle format (`.ttl`): the entity and relationship types, plus the extracted entities and links.
- **Traceability:** every edge keeps the exact supporting quote and its location (file or URL, plus page, row or chunk).

## Out of scope (v1)
- User accounts and hosting
- Scanned PDFs (no OCR)
- Neo4j or any other database; output is files only
- Adding to a graph saved by an earlier run
- A packaged executable that runs without Python or uv
- CSV column mapping without an LLM

## Done when
### Product
- `uv run kg-builder` opens the UI, and a user can build a graph from files and URLs without using the command line further
- `uv run kg-builder <source> [<source> ...]` creates the same outputs without the UI
- Each of the four input types works, and a run with several sources gives one merged graph
- An entity that appears in two sources under the same name is one node, with edges traced to both sources
- Selecting or hovering over any edge in `graph.html` shows its quote and location
- The `.ttl` file loads in `rdflib` without errors
- Tests pass without calling an LLM

### Learning
- I can explain what each module does and why it exists, without help
- `docs/ARCHITECTURE.md` describes the current design and the main decisions
- The commit history shows small steps, one module at a time, each with its test
- Tests and `ruff` run automatically on every push (CI)
