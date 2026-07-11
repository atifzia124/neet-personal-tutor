"""Cross-cutting primitives shared by all modules.

The `core` package depends on nothing inside `app.modules`; every module may
depend on `core`. This one-directional rule (Phase 2 §1.3) keeps the dependency
graph acyclic and is enforced in CI by import-linter.
"""
