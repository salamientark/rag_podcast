# MCP Module

## Overview

This module implements an MCP (Model Context Protocol) server for the RAG Podcast system. It exposes the podcast query functionality as an MCP tool that can be used by MCP clients like Claude Desktop.

## Purpose

- Provides a standardized interface to the RAG podcast database via MCP
- Enables stateless RAG queries (no conversation memory at the server level)
- Client-side agentic behavior handled by MCP clients
- French-language podcast content querying

## Key Files

### `server.py`

Entry point for running the MCP server.

- Disables tokenizer parallelism to avoid fork issues with FastMCP
- Supports HTTP transport with configurable host/port (default: 127.0.0.1:9000)

### `config.py`

Core configuration and dependency injection.

- **`load_public_key(path)`**: reads the JWT public key (PEM). Called at import with `JWT_PUBLIC_KEY_PATH`: the module does not import without a readable key file
- **`mcp`**: Global FastMCP instance named "Rag Podcast Server"
- **`config`**: Global QueryConfig instance
- **`get_query_service()`**: Lazy-initializes singleton PodcastQueryService

### `prompts.py`

French-language system prompt for the MCP server.

- Instructs AI to use the MCP tools for all podcast-related queries
- Names no podcast: clients discover them with `list_podcasts`

### `podcast_lookup.py`

`resolve_podcast(identifier)` turns a podcast name or slug into the canonical
name stored in the database. Every tool that takes a `podcast` goes through it.

### `tools/`

| Tool | Purpose |
| --- | --- |
| `list_podcasts()` | Podcasts in the database (name, slug, episode count) |
| `ask_podcast(question, podcast?, episode_number?)` | Semantic search over transcripts; with `podcast` + `episode_number`, inside one episode |
| `list_episodes(beginning, podcast)` | Episode numbers, titles and dates |
| `get_episode_info(date, podcast, episode_number?)` | Metadata of one episode, by number or by date |
| `get_episode_summary(date, podcast, language?, episode_number?)` | Stored summary of one episode, by number or by date |

## Critical Contracts (for reviews)

### Stateless design

The server maintains NO conversation history. Each tool call is independent.
The MCP client handles conversation context, query reformulation and
multi-turn reasoning.

### Singleton service pattern

Single `PodcastQueryService` instance shared across all requests via lazy initialization.

### No hardcoded podcasts

The podcasts are the rows of the `podcasts` table. Do not add a podcast name to
the code or to the prompt: a podcast added from a new RSS feed must work in
every tool once it is synced.

### Episode numbers

`episode_number` in the tools is `Episode.episode_id`: the episode's position
in its podcast, 1 being the oldest. It only identifies an episode together with
its podcast, so a tool that takes a number must also take the podcast.

### Error details stay on the server

The server is built with `mask_error_details=True`: an exception a tool lets
through reaches the client as `Error calling tool '<name>'`, without its text.
Database and provider errors carry hosts and SQL. A message meant for the
client is returned as the tool result, or raised as a `ToolError`.

### Tool naming consistency

`prompts.py` describes each tool and its parameters. Keep it in step with the
tool signatures, and keep `ui/lib/ai/prompts.ts` in step too.

## Gotchas

1. **Tokenizer Parallelism**: Must set `TOKENIZERS_PARALLELISM=false` before importing transformers.

2. **Service Initialization**: Lazy-loaded on first query, not at server startup. First query may be slower.

3. **Language**: System designed for French queries and responses.

4. **Transport**: Currently configured for HTTP. Update `mcp.run()` for stdio.

5. **Import Order**: the tools are imported at the end of `config.py`, after `mcp` is defined.

## Running the Server

```bash
python -m src.mcp.server
python -m src.mcp.server --host 0.0.0.0 --port 8080
```
