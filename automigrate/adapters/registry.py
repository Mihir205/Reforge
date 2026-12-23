"""
Adapter Registry.

Central registry of all known framework adapters.
Provides framework auto-detection and lookup by name.

Adding a new framework:
    1. Create your adapter in automigrate/adapters/<framework>/adapter.py
    2. Import it here and add it to _ADAPTERS.
"""

from __future__ import annotations

from automigrate.adapters.base import FrameworkAdapter
from automigrate.adapters.discovery import discover


# ---------------------------------------------------------------------------
# Lazy imports to avoid circular deps at module load time
# ---------------------------------------------------------------------------

def _load_adapters() -> list[type[FrameworkAdapter]]:
    """Lazily import and return all known adapter classes."""
    from automigrate.adapters.angular.adapter import AngularAdapter
    from automigrate.adapters.react.adapter import ReactAdapter
    return [AngularAdapter, ReactAdapter]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def list_adapters() -> list[type[FrameworkAdapter]]:
    """Return all registered adapter classes."""
    return _load_adapters()


def upgrade_plugins():
    """Staged upgrades are independent of the agent's file-level migration adapters."""
    from .angular.runner import AngularUpgrade
    from .react.upgrade import ReactUpgrade
    from .vue.upgrade import VueUpgrade

    return {cls.name: cls for cls in (AngularUpgrade, ReactUpgrade, VueUpgrade)}


def inventory(project_path: str) -> list[dict]:
    """Separate framework evidence from installed migration capabilities."""
    apps = discover(project_path)
    registered = {cls.name for cls in list_adapters()}
    upgrades = upgrade_plugins()
    for app in apps:
        for match in app["matches"]:
            match["registered"] = match["framework"] in registered
            match["upgrade_plugin"] = match["framework"] in upgrades
    return apps


def detect_framework(project_path: str) -> FrameworkAdapter | None:
    """Only select a single unambiguous application at the requested root."""
    apps = inventory(project_path)
    if len(apps) == 1 and apps[0]["path"] == "." and apps[0]["status"] == "detected":
        match = apps[0]["matches"][0]
        if match["registered"]:
            return get_adapter(match["framework"])
    return None


def get_adapter(framework_name: str) -> FrameworkAdapter:
    """Return an adapter instance by its name slug.

    Args:
        framework_name: e.g. "angular", "react", "vue".

    Raises:
        ValueError: if no adapter is registered with that name.
    """
    for adapter_cls in _load_adapters():
        if adapter_cls.name == framework_name.lower():
            return adapter_cls()
    registered = [cls.name for cls in _load_adapters()]
    raise ValueError(
        f"No adapter found for framework {framework_name!r}. "
        f"Registered: {registered}"
    )


def get_adapter_for_migration(framework_name: str, migration_type: str) -> FrameworkAdapter:
    """Return an adapter instance, validating that it supports the migration type.

    Args:
        framework_name: e.g. "angular".
        migration_type: e.g. "control_flow".

    Raises:
        ValueError: if adapter not found or migration type not supported.
    """
    adapter = get_adapter(framework_name)
    if not adapter.get_migration(migration_type):
        supported = [m.id for m in adapter.get_migrations()]
        raise ValueError(
            f"Framework {framework_name!r} does not support migration type "
            f"{migration_type!r}. Supported: {supported}"
        )
    return adapter
