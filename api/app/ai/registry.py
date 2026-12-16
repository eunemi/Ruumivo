"""Centralized AI provider factory, capability/credential gating, and client lifecycle reuse."""

from __future__ import annotations

from collections.abc import Callable

from app.ai.capabilities import (
    CapabilityRegistry,
    ModelCapabilitySpec,
    create_default_capability_registry,
)
from app.ai.errors import (
    AIConfigurationInvalidError,
    AIDisabledError,
    AIModelUnsupportedError,
)
from app.ai.providers.base import BaseImageGenerationProvider, BaseVisionProvider
from app.ai.providers.test_adapters import (
    DeterministicTestImageProvider,
    DeterministicTestVisionProvider,
    SimulationMode,
)
from app.core.config import Settings

VisionProviderFactory = Callable[
    [Settings, ModelCapabilitySpec], BaseVisionProvider
]
ImageProviderFactory = Callable[
    [Settings, ModelCapabilitySpec], BaseImageGenerationProvider
]


def _default_test_vision_factory(
    settings: Settings,
    capability: ModelCapabilitySpec,
    *,
    simulation_mode: SimulationMode = "succeed",
) -> BaseVisionProvider:
    return DeterministicTestVisionProvider(
        settings=settings,
        capabilities=capability,
        simulation_mode=simulation_mode,
    )


def _default_test_image_factory(
    settings: Settings,
    capability: ModelCapabilitySpec,
    *,
    simulation_mode: SimulationMode = "succeed",
) -> BaseImageGenerationProvider:
    return DeterministicTestImageProvider(
        settings=settings,
        capabilities=capability,
        simulation_mode=simulation_mode,
    )


class AIProviderRegistry:
    """Thread/worker-safe provider factory enforcing kill-switch, capabilities, and client reuse.

    Does not automatically fail over across distinct AI providers; fallback strategies
    must be explicitly authorized and configured in future phases.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        capability_registry: CapabilityRegistry | None = None,
        vision_factories: dict[str, VisionProviderFactory] | None = None,
        image_factories: dict[str, ImageProviderFactory] | None = None,
        test_simulation_mode: SimulationMode = "succeed",
    ) -> None:
        self._settings = settings
        self._capabilities = capability_registry or create_default_capability_registry()
        self._vision_factories: dict[str, VisionProviderFactory] = {
            "deterministic_test": lambda cfg, cap: _default_test_vision_factory(
                cfg, cap, simulation_mode=test_simulation_mode
            )
        }
        if vision_factories:
            for key, factory in vision_factories.items():
                self._vision_factories[key.lower()] = factory

        self._image_factories: dict[str, ImageProviderFactory] = {
            "deterministic_test": lambda cfg, cap: _default_test_image_factory(
                cfg, cap, simulation_mode=test_simulation_mode
            )
        }
        if image_factories:
            for key, factory in image_factories.items():
                self._image_factories[key.lower()] = factory

        self._vision_cache: dict[tuple[str, str], BaseVisionProvider] = {}
        self._image_cache: dict[tuple[str, str], BaseImageGenerationProvider] = {}

    def _validate_common_gates(
        self,
        *,
        capability: ModelCapabilitySpec,
        api_key: str | None,
        env_var_name: str,
    ) -> None:
        if not self._settings.ai_enabled:
            raise AIDisabledError()

        if self._settings.is_production and (
            capability.approval_state == "approved_test_only"
            or not capability.allow_in_production
        ):
            raise AIModelUnsupportedError(
                message="Test-only or non-production AI adapters cannot run in production.",
                provider=capability.provider,
                model_id=capability.model_id,
            )

        if capability.approval_state == "approved_test_only" and not self._settings.ai_test_adapters_enabled:
            raise AIConfigurationInvalidError(
                message="AI_TEST_ADAPTERS_ENABLED must be true to instantiate deterministic test adapters.",
                provider=capability.provider,
                model_id=capability.model_id,
            )

        if capability.requires_api_key and not api_key:
            raise AIConfigurationInvalidError(
                message=f"Missing required backend credential {env_var_name} for AI provider.",
                provider=capability.provider,
                model_id=capability.model_id,
            )

    def get_vision_provider(self) -> BaseVisionProvider:
        """Returns cached/reused VisionProvider matching exact configured provider & model."""
        if not self._settings.ai_enabled:
            raise AIDisabledError()

        provider = self._settings.ai_vision_provider
        model_id = self._settings.ai_vision_model
        if not provider or not model_id:
            raise AIConfigurationInvalidError(
                message="AI_VISION_PROVIDER and AI_VISION_MODEL must be configured when AI is enabled."
            )

        capability = self._capabilities.require(
            operation="vision_analysis",
            provider=provider,
            model_id=model_id,
        )
        self._validate_common_gates(
            capability=capability,
            api_key=self._settings.ai_vision_api_key,
            env_var_name="AI_VISION_API_KEY",
        )

        cache_key = (capability.provider.lower(), capability.model_id.lower())
        cached = self._vision_cache.get(cache_key)
        if cached is not None:
            return cached

        factory = self._vision_factories.get(capability.provider.lower())
        if factory is None:
            raise AIConfigurationInvalidError(
                message=(
                    f"No approved runtime adapter is installed for AI vision provider '{capability.provider}'."
                ),
                provider=capability.provider,
                model_id=capability.model_id,
            )

        instance = factory(self._settings, capability)
        self._vision_cache[cache_key] = instance
        return instance

    def get_image_generation_provider(self) -> BaseImageGenerationProvider:
        """Returns cached/reused ImageGenerationProvider matching exact configured provider & model."""
        if not self._settings.ai_enabled:
            raise AIDisabledError()

        provider = self._settings.ai_image_provider
        model_id = self._settings.ai_image_model
        if not provider or not model_id:
            raise AIConfigurationInvalidError(
                message="AI_IMAGE_PROVIDER and AI_IMAGE_MODEL must be configured when AI is enabled."
            )

        capability = self._capabilities.require(
            operation="image_generation",
            provider=provider,
            model_id=model_id,
        )
        self._validate_common_gates(
            capability=capability,
            api_key=self._settings.ai_image_api_key,
            env_var_name="AI_IMAGE_API_KEY",
        )

        cache_key = (capability.provider.lower(), capability.model_id.lower())
        cached = self._image_cache.get(cache_key)
        if cached is not None:
            return cached

        factory = self._image_factories.get(capability.provider.lower())
        if factory is None:
            raise AIConfigurationInvalidError(
                message=(
                    f"No approved runtime adapter is installed for AI image provider '{capability.provider}'."
                ),
                provider=capability.provider,
                model_id=capability.model_id,
            )

        instance = factory(self._settings, capability)
        self._image_cache[cache_key] = instance
        return instance

    async def aclose(self) -> None:
        """Releases any cached provider adapters cleanly on FastAPI or worker shutdown."""
        vision_adapters = list(self._vision_cache.values())
        image_adapters = list(self._image_cache.values())
        self._vision_cache.clear()
        self._image_cache.clear()

        for adapter in vision_adapters:
            await adapter.aclose()
        for adapter in image_adapters:
            await adapter.aclose()
