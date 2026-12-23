# Specification (v1)

Status: agreed 2026-12-23.

`INTENT.md` says why the project exists and what is in scope. This file says exactly how the application must behave. `ARCHITECTURE.md` says how it is built.

## 1. Terms
- **Source:** one file or one web address.
- **Entity:** a thing named in a source, shown as a node. It has a name and a type, e.g. "Ada Lovelace", Person.
- **Relationship:** a typed, directed link between two entities, shown as an edge, e.g. WORKED_WITH.
- **Evidence:** the exact quote that supports a relationship, plus its location.
- **Run:** one build, from one or more sources to one set of outputs.

## 2. Starting a run
- **S1.** `uv run kg-builder` opens the UI. In it the user can add several files and URLs, remove any of them, start the build, see progress, and open the outputs.
- **S2.** `uv run kg-builder <source> [<source> ...]` does the same build without the UI and prints where the outputs are.
- **S3.** Both ways give the same result for the same sources and the same LLM replies.
- **S4.** The UI is only reachable from the user's own computer.
- **S5.** The LLM API key is read from the environment or `.env`. It is never shown, logged or written to an output.
- **S6.** The user can choose a Claude or an OpenAI model with `KG_MODEL`. The model name decides the provider, and only that provider's key is needed. The default is Claude Opus 5.6.

## 3. Inputs
| Type | Accepted as | Location recorded in evidence |
|---|---|---|
| Text | `.txt`, `.md` | File name and chunk number |
| PDF | `.pdf` with selectable text | File name and page number |
| CSV | `.csv` with a header row | File name and row number |
| URL | `http://` or `https://` web page | Address and chunk number |

- **I1.** Text files and CSVs are read as UTF-8.
- **I2.** For a URL, only the main content is used, not menus or adverts.
- **I3.** Each CSV row becomes text that pairs each column name with its value, e.g. `name: Ada; employer: Acme`.
- **I4.** The limit per source is 20 pages for a PDF and 60,000 characters of extracted text for other types (about 3,000 per page).
- **I5.** A source over the limit is rejected with its size and the limit. It is never cut short.

## 4. Extraction
- **E1.** The LLM chooses the entity and relationship types; the user does not supply them.
- **E2.** Every relationship must have at least one piece of evidence.
- **E3.** Each quote is checked against the source text, ignoring differences in spacing. If it is not found, the relationship is dropped and counted in the run summary.

## 5. Merging
- **M1.** Entities with the same name become one node, within and across sources. Case and extra spaces are ignored.
- **M2.** If a merged entity was given different types, the most frequent one is used; on a tie, the first seen.
- **M3.** Relationships with the same start, type and end become one edge that keeps all its evidence.
- **M4.** Different names for the same thing, such as "IBM" and "International Business Machines", are not merged.

## 6. Outputs
- **O1.** Each run writes to a new folder, `output/<date-time>/`, so earlier results are not overwritten.
- **O2.** `graph.html` opens in a browser without the application running. The user can zoom, pan and drag nodes. Nodes show name and type; edges show their type.
- **O3.** Selecting or hovering over an edge shows every quote and location for it.
- **O4.** `ontology.ttl` holds the entity types, relationship types, entities and relationships, and also the evidence. It loads in `rdflib` without errors.
- **O5.** Source text is displayed as text only. Code inside a source never runs in `graph.html`.
- **O6.** Each run ends with a summary: sources used, sources failed, entities, relationships, and relationships dropped.

## 7. Errors
Messages name the source, say what went wrong and what to do next. The user does not see a stack trace.

| Situation | Behaviour |
|---|---|
| No API key | Stop before reading any source |
| File missing, unreadable, or type not supported | Source fails |
| PDF with no selectable text | Source fails; says scanned PDFs are not supported |
| URL unreachable, not a web page, or no readable content | Source fails |
| Source is empty or over the limit | Source fails |
| LLM call still fails after retries | Source fails |
| No relationships found in any source | No files written; the user is told |

- **X1.** If one source fails, the others still run, and the failure appears in the summary.
- **X2.** The command exits with 0 if every source worked and outputs were written, otherwise non-zero.

## 8. Quality
- **Q1.** Tests never call a real LLM or need an API key or network access.
- **Q2.** `uv run pytest` and `uv run ruff check .` pass, and both run on every push.
- **Q3.** The UI and `README.md` say that source text is sent to the LLM provider, so confidential documents should not be used without permission.

## 9. Acceptance checks
Checks 1 to 6 are automated in `tests/test_acceptance.py`, with fake LLM replies. Check 7 is done by hand.

1. One small example of each input type gives both output files.
2. Two sources that name the same entity give one node, with edges traced to both sources.
3. Every edge in `graph.html` has a quote that exists in its source, and a location.
4. `ontology.ttl` loads in `rdflib` and has the same number of entities and relationships as the graph.
5. A relationship with an invented quote is dropped and counted.
6. One bad source among good ones is reported, and the outputs are still written.
7. Using the UI and a real LLM, a user builds and explores a graph from one PDF and one URL.
