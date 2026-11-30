import asyncio

from fastapi import FastAPI

from docling_jobkit.convert.manager import (
    DoclingConverterManager,
    DoclingConverterManagerConfig,
)
from docling_jobkit.orchestrators.local.orchestrator import (
    LocalOrchestrator,
    LocalOrchestratorConfig,
)

from docling_serve import app as app_module


async def test_lifespan_starts_the_watchdog_with_idle_unload_off(monkeypatch, tmp_path):
    # The production configuration: local engine, idle unload disabled. The
    # lifespan must reach the stuck-task watchdog without loading any model.
    orch = LocalOrchestrator(
        LocalOrchestratorConfig(
            num_workers=1, shared_models=True, scratch_dir=tmp_path
        ),
        DoclingConverterManager(DoclingConverterManagerConfig()),
    )
    started = asyncio.Event()

    async def fake_watchdog(orchestrator, *args, **kwargs):
        assert orchestrator is orch
        started.set()
        await asyncio.Event().wait()

    settings = app_module.docling_serve_settings
    monkeypatch.setattr(app_module, "get_async_orchestrator", lambda: orch)
    monkeypatch.setattr(app_module, "get_scratch", lambda: tmp_path)
    monkeypatch.setattr(app_module, "stuck_task_watchdog", fake_watchdog)
    monkeypatch.setattr(settings, "load_models_at_boot", False)
    monkeypatch.setattr(settings, "idle_unload_seconds", 0)

    async with app_module.lifespan(FastAPI()):
        await asyncio.wait_for(started.wait(), timeout=5)
