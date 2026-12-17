"""Deterministic Interior Design Prompt Engineering Engine for Ruumivo."""

from app.ai.prompt_engine.budget_rules import (
    BudgetGuidancePolicy,
    BudgetTierThresholds,
    build_budget_guidance,
)
from app.ai.prompt_engine.color_rules import resolve_color_strategy
from app.ai.prompt_engine.conflicts import (
    detect_and_resolve_conflicts,
    scan_untrusted_preferences_security,
)
from app.ai.prompt_engine.design_plan import build_deterministic_design_plan
from app.ai.prompt_engine.formatters.base import (
    PROVIDER_FORMATTER_VERSION,
    FormattedProviderPrompt,
    format_prompt_for_capability,
)
from app.ai.prompt_engine.preservation import (
    PRESERVATION_LIMITATION_NOTE,
    assemble_mandatory_preservation_rules,
    extract_image_specific_preservation_notes,
)
from app.ai.prompt_engine.room_rules import get_room_design_guidelines
from app.ai.prompt_engine.schemas import (
    DESIGN_PLAN_SCHEMA_VERSION,
    DESIGN_PREFERENCES_SCHEMA_VERSION,
    PROMPT_PACKAGE_SCHEMA_VERSION,
    BudgetGuidancePlan,
    CatalogStyleRecord,
    ColorPalettePreference,
    ColorStrategyPlan,
    DesignConflict,
    DesignPlan,
    DesignPreferences,
    GenerationPromptPackage,
    PromptPackageProvenance,
    PromptSupportedOptions,
    RedesignIntensity,
    StyleProfileDefinition,
)
from app.ai.prompt_engine.service import (
    InteriorPromptService,
    PromptGenerationOptions,
)
from app.ai.prompt_engine.style_definitions import (
    STYLE_DEFINITION_VERSION,
    InteriorStyleCatalogSource,
    SeededInteriorStyleCatalog,
    list_supported_approved_style_slugs,
    resolve_approved_style_profile,
)
from app.ai.prompt_engine.templates.interior_v1 import (
    DEFAULT_VISUAL_AVOIDANCES,
    PHOTOREALISM_QUALITY_DIRECTIVES,
    PROMPT_TEMPLATE_VERSION,
    render_interior_prompt_v1,
)
from app.ai.prompt_engine.validation import (
    DEFAULT_MAX_PROMPT_CHARS,
    compute_reproducibility_sha256,
    validate_rendered_prompt_invariants,
)

__all__ = [
    "DEFAULT_MAX_PROMPT_CHARS",
    "DEFAULT_VISUAL_AVOIDANCES",
    "DESIGN_PLAN_SCHEMA_VERSION",
    "DESIGN_PREFERENCES_SCHEMA_VERSION",
    "PHOTOREALISM_QUALITY_DIRECTIVES",
    "PRESERVATION_LIMITATION_NOTE",
    "PROMPT_PACKAGE_SCHEMA_VERSION",
    "PROMPT_TEMPLATE_VERSION",
    "PROVIDER_FORMATTER_VERSION",
    "STYLE_DEFINITION_VERSION",
    "BudgetGuidancePlan",
    "BudgetGuidancePolicy",
    "BudgetTierThresholds",
    "CatalogStyleRecord",
    "ColorPalettePreference",
    "ColorStrategyPlan",
    "DesignConflict",
    "DesignPlan",
    "DesignPreferences",
    "FormattedProviderPrompt",
    "GenerationPromptPackage",
    "InteriorPromptService",
    "InteriorStyleCatalogSource",
    "PromptGenerationOptions",
    "PromptPackageProvenance",
    "PromptSupportedOptions",
    "RedesignIntensity",
    "SeededInteriorStyleCatalog",
    "StyleProfileDefinition",
    "assemble_mandatory_preservation_rules",
    "build_budget_guidance",
    "build_deterministic_design_plan",
    "compute_reproducibility_sha256",
    "detect_and_resolve_conflicts",
    "extract_image_specific_preservation_notes",
    "format_prompt_for_capability",
    "get_room_design_guidelines",
    "list_supported_approved_style_slugs",
    "render_interior_prompt_v1",
    "resolve_approved_style_profile",
    "resolve_color_strategy",
    "scan_untrusted_preferences_security",
    "validate_rendered_prompt_invariants",
]
