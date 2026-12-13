"""AMD RDNA 2 assembly-to-Vulkan GLSL prototype."""

from .translator import TranslationError, TranslationResult, translate

__all__ = ["TranslationError", "TranslationResult", "translate"]
