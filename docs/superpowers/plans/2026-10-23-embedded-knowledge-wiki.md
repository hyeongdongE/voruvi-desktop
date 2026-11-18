# Voruvi embedded knowledge graph implementation plan

Goal: Replace mandatory Obsidian navigation with a local Cytoscape.js graph, preserve all source data, and accelerate exact knowledge lookup without weakening provenance filters.
Architecture: Reuse Gateway raw/, wiki/index.md, wiki/log.md and schema. Add a read-only project-scoped graph/catalog projection; no new graph database, migrations or model calls. Keep existing promotion and Evidence authority. Pin a local Cytoscape browser bundle.
Spec: User approved Cytoscape in My Knowledge; actual titles and evidence-based relationships; Karpathy LLM Wiki pattern.

Constraints: no credentials or main install changes; no Provider calls, commit/push, data resets or mandatory Obsidian. Implement and test in existing isolated snapshot; integrate only baseline-matching file deltas.

- [x] Task 1: Read-only wiki graph/catalog with explicit source citations, unambiguous wikilinks and recorded revision lineage. Preserve unknown/invalid trust; bound visible graph and report truncation. Tests: isolation, collisions, invalid sources, quoted links, no mutation, restart.
- [x] Task 2: Incremental postings search index with exact existing ranking equivalence, Korean tokenization, changed-document invalidation and bounded cache. Existing eligibility checks stay before search. Benchmark ranking and full retrieval separately; do not infer model accuracy/speed gains.
- [x] Task 3: Local Cytoscape graph, title search, node details and keyboard list, stable viewport across renderer refreshes. My Knowledge and /knowledge stay inside app; Obsidian remains optional. Test no external calls, stale project responses, empty/error states and direct-session preservation.
- [x] Task 4: Targeted tests, independent review, full Desktop/Python regression once; isolated Windows package and graph interaction across 18 resolution/theme/zoom cases; SQLite restart and source fingerprint preservation. Integrate minimal deltas, record limits and evidence.

Review focus: no unapproved cross-project references; no fake graph edges/verified statuses; old/damaged source filters retained; no graph reset on recurring runtime events; hard bounds on payload/layout; current content revalidated before AI inclusion.
Source: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f (raw/wiki/schema, index/log, ingest/query/lint; existing implementation reused, no automatic LLM synthesis claimed).
