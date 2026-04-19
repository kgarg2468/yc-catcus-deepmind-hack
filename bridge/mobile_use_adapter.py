import asyncio
import os

import structlog

log = structlog.get_logger()


def _build_cactus_llm_config():
    """Point every mobile-use role at the local Cactus OpenAI-compat shim.
    Requires OPENAI_BASE_URL (e.g. http://127.0.0.1:8787/v1) and OPENAI_API_KEY
    (any non-empty value; the shim ignores it) to be set in the environment."""
    from minitap.mobile_use.config import LLM, LLMConfig, LLMConfigUtils, LLMWithFallback

    model_name = "cactus"

    def fb() -> LLMWithFallback:
        return LLMWithFallback(
            provider="openai", model=model_name, fallback=LLM(provider="openai", model=model_name)
        )

    return LLMConfig(
        planner=fb(),
        orchestrator=fb(),
        contextor=fb(),
        cortex=fb(),
        executor=fb(),
        utils=LLMConfigUtils(outputter=fb(), hopper=fb()),
    )


class MobileUseAdapter:
    def __init__(self, target: str, simulator_name: str = "", android_serial: str = ""):
        self._target = target
        self._simulator_name = simulator_name
        self._android_serial = android_serial
        self._agent = None
        self._lock = asyncio.Lock()

    async def init(self) -> None:
        if self._target == "ios-sim" and self._simulator_name:
            os.environ.setdefault("MOBILE_USE_SIMULATOR_NAME", self._simulator_name)
        if self._target in ("android-usb", "android-emu") and self._android_serial:
            os.environ.setdefault("ANDROID_SERIAL", self._android_serial)

        from minitap.mobile_use.sdk import Agent
        from minitap.mobile_use.sdk.builders.agent_config_builder import AgentConfigBuilder
        from minitap.mobile_use.sdk.types.agent import AgentProfile

        profile = AgentProfile(name="wooly", llm_config=_build_cactus_llm_config())
        config = (
            AgentConfigBuilder()
            .add_profile(profile)
            .with_default_profile("wooly")
            .build()
        )
        agent = Agent(config=config)
        await agent.init(retry_count=5, retry_wait_seconds=2)
        self._agent = agent
        log.info("adapter.init.ok", target=self._target, profile="wooly")

    async def run_task(self, goal: str) -> None:
        if self._agent is None:
            raise RuntimeError("adapter not initialized")
        async with self._lock:
            await self._agent.run_task(goal=goal)
