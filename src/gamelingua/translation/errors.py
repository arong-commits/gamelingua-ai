"""Translation exceptions."""


class TranslationError(Exception):
    """Base class for all translation errors."""


class InvalidInputError(TranslationError):
    """The input text is not a translatable English string."""


class ModelLoadError(TranslationError):
    """The translation model could not be loaded."""


class InferenceError(TranslationError):
    """Inference failed."""
