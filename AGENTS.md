# AGENTS.md

Guidance for AI coding agents (Claude Code, Codex, OpenCode, Aider, …)
working in this repository. ``CLAUDE.md`` is a symlink to this file so
tool-specific conventions point at one source of truth.

## TerraMap

Strategy-game-style 3D data visualisation on topographical maps. Python
package that emits Three.js scenes; output is either a single
self-contained HTML or a deployable static folder.

## Package vs example surface

``terramap.bake`` is the only data-fetch code that belongs in the
package — it's a general-purpose API. Loaders that exist to feed one
specific demo (OWID emissions, country centroids, anything an upcoming
example needs) live next to that example under ``examples/<name>/``,
*not* in ``src/terramap/``. Each example declares its own data dependencies
in its ``requirements.txt`` so the core install stays lean.

## Working in the repo

Lightweight tests live in ``tests/`` (no linter or CI yet — deferred until
the v0.3 surface is stable). They run two ways with no extra setup: ``python
-m pytest tests/`` if pytest is installed, or directly as scripts (``python
tests/test_smoke.py``) otherwise. Install with ``pip install -e .[prepare]``;
for the full local check also run an example end-to-end and open the
resulting HTML.

How the pieces fit together — the Python → config-JSON → Three.js data
flow, the terrain pipeline, and the JS runtime — is in
[docs/architecture.md](docs/architecture.md).

## Status

v0.3.0 — first public release. Real terrain ships from the ``terrain-v1``
GitHub Release; ``Map(region=...)`` fetches and caches it under
``~/.terramap/`` on first use. A region/quality missing from
``terrain_manifest.json`` falls back to procedural with a console warning.
