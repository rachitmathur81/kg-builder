# KG Builder

Turn documents and web pages into a knowledge graph you can explore. Every link in the graph shows the exact quote it came from, and where that quote is.

KG Builder runs on your own computer and uses a Claude or OpenAI model to find the relationships.

> **Privacy:** the text of your sources is sent to the company whose model you use, Anthropic or OpenAI. Do not use confidential documents without permission.

## Set up

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and an API key from [Anthropic](https://platform.claude.com/) or [OpenAI](https://platform.openai.com/api-keys). API use costs money, so set a spending limit in your account.

1. Get the code:
   ```
   git clone https://github.com/rachitmathur81/kg-builder.git
   cd kg-builder
   uv sync
   ```
2. Copy `.env.example` to `.env` (on Mac or Linux, use `cp` instead of `copy`):
   ```
   copy .env.example .env
   ```
3. Open `.env` and fill in the key for the model you want:

   | To use | Fill in | Set `KG_MODEL` to |
   |---|---|---|
   | Claude | `ANTHROPIC_API_KEY` | nothing (Claude Opus 5.6), or another `claude-...` model |
   | OpenAI | `OPENAI_API_KEY` | a `gpt-...` model |

   Git ignores `.env`. Never put a real key in any other file.

## Use

**In your browser:**
```
uv run kg-builder
```
Add files or web addresses, select **Build graph**, then **Open graph**. Keep the terminal open while you work, and press Ctrl+C there to stop.

**From the command line:**
```
uv run kg-builder report.pdf staff.csv https://example.com/news
```

| Source | Limit |
|---|---|
| `.pdf` with selectable text | 20 pages |
| `.txt`, `.md`, web page | 60,000 characters |
| `.csv` with a header row, separated by commas | 60,000 characters, counting the column names in every row |

## Results

Each run creates a new folder, `output/<date-time>/`, with two files:

- `graph.html`: the graph. It works offline. Select a line to see its quotes, or a node to see its links.
- `ontology.ttl`: the same facts in [Turtle](https://www.w3.org/TR/turtle/) format, for other tools.

Both contain text from your sources, so treat them with the same care.

## Good to know

- Each quote is checked against the source. If it is not there, the relationship is dropped and counted. This proves that the text exists, not that the model understood it correctly.
- "Acme" and "ACME" become one node. "IBM" and "International Business Machines" do not.
- If one source fails, the others are still used, and you are told why it failed.
- Scanned PDFs, and web pages that need JavaScript or a sign-in, are not supported.

## Development

```
uv run pytest
uv run ruff check .
```
The tests never call a real LLM, so they need no key and cost nothing. Both commands also run on GitHub for every push.

- [Intent](docs/INTENT.md): why this exists and what is in scope
- [Specification](docs/SPEC.md): exactly how it behaves
- [Architecture](docs/ARCHITECTURE.md): how it is built, and why

The graph is drawn with [vis-network](https://github.com/visjs/vis-network), which is included under the [MIT licence](src/kg_builder/assets/vis-network.LICENSE.txt).
