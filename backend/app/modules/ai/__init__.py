"""AI agent layer (Phase 2 §5): pluggable provider behind a typed port.

The default `mock` provider is deterministic and grounded in the seeded content
(no API key, works offline). Set AI_PROVIDER=openai + LLM_API_KEY to route
through any OpenAI-compatible endpoint (LiteLLM) instead.
"""
