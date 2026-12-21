"""
LLM Transformation Node.

Handles ambiguous transformations using an LLM grounded by framework-specific
documentation retrieved from the active FrameworkAdapter.

The adapter provides:
  - Migration docs (injected as {context} in the system prompt)
  - System prompt template
  - Few-shot examples

This node is framework-agnostic: Angular, React, Vue, etc. all run through
the same node — the adapter controls what the LLM sees.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from httpx import TimeoutException
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from ollama import ResponseError

from automigrate.agent.state import MigrationState

logger = logging.getLogger(__name__)


def _get_adapter(state: MigrationState):
    """Load the framework adapter from state."""
    from automigrate.adapters.registry import get_adapter
    framework = state.get("framework", "angular")
    try:
        return get_adapter(framework)
    except ValueError:
        logger.warning("Unknown framework %r — falling back to angular adapter", framework)
        return get_adapter("angular")


class ModelUnavailable(RuntimeError):
    """A transport or configuration failure that another prompt cannot resolve."""


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    match = re.fullmatch(r"```(?:html|jsx|tsx|typescript|ts|js)?\s*\n(.*?)\n```", text, re.S)
    return match.group(1).strip() if match else text


def llm_transform_node(state: MigrationState) -> dict:
    """LangGraph node for LLM-based transformation.

    Loads the framework adapter from state, retrieves migration docs,
    builds a framework-specific prompt, and calls the configured LLM.
    """
    current_file = state.get("current_file")
    if not current_file:
        return {}

    project_path = state["project_path"]
    full_path = str(Path(project_path) / current_file.file_path)

    try:
        content = Path(full_path).read_text(encoding="utf-8")
    except OSError:
        logger.error("Could not read %s", full_path)
        return {"transformed_content": None}

    # ── Load adapter ─────────────────────────────────────────────────────────
    adapter = _get_adapter(state)
    migration_type = state.get("migration_type", adapter.get_default_migration().id)

    # ── Retrieve migration docs (RAG context) ─────────────────────────────────
    context = adapter.get_migration_docs(migration_type)

    # ── Build system prompt ───────────────────────────────────────────────────
    failure_ctx = state.get("failure_context", {}).get(current_file.file_path, "")
    system_prompt_template = adapter.get_llm_system_prompt(migration_type)

    # Inject context into the system prompt template
    system_prompt = system_prompt_template.replace("{context}", context)

    if failure_ctx:
        system_prompt += (
            f"\n\nPREVIOUS FAILURE CONTEXT (read carefully before rewriting):\n{failure_ctx}"
        )

    messages = [SystemMessage(content=system_prompt)]
    for question, answer in adapter.get_llm_examples(migration_type):
        messages.extend([HumanMessage(content=question), AIMessage(content=answer)])

    findings = adapter.discover_candidates(content, migration_type)
    summary = "\n".join(
        f"Line {item['line']}: {item['pattern_id']} {item.get('reason', '')}"
        for item in findings
    )
    messages.append(HumanMessage(content=(
        f"Parser findings:\n{summary}\nMigrate this file:\n{content}"
    )))

    try:
        model = ChatOllama(
            model=os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b"),
            temperature=0,
            base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            client_kwargs={"timeout": float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "60"))},
        )
        response = model.invoke(messages)
    except (TimeoutException, TimeoutError) as exc:
        raise ModelUnavailable("Ollama timed out. Check the local model and retry.") from exc
    except (ConnectionError, ResponseError, OSError) as exc:
        raise ModelUnavailable("Ollama unavailable. Check the server and configured model.") from exc

    text = response.content if isinstance(response.content, str) else ""
    return {"transformed_content": _strip_code_fence(text)}
