"""Erreurs internes de la passerelle : le reste de l'application ne voit jamais celles d'un
fournisseur. `message` est affichable au client ; `detail` ne sert qu'aux logs.
"""

from typing import ClassVar

from app.core.errors import AppError


class ProviderError(AppError):
    """Base. `retryable` : le même appel, relancé plus tard, a une chance d'aboutir."""

    default_code: ClassVar[str] = "provider_failed"
    default_message: ClassVar[str] = "La génération a échoué. Réessayez dans un instant."
    default_status: ClassVar[int] = 502
    default_retryable: ClassVar[bool] = True

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        retryable: bool | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(
            code or self.default_code, message or self.default_message, self.default_status
        )
        self.retryable = self.default_retryable if retryable is None else retryable
        self.detail = detail


class ProviderRateLimited(ProviderError):  # noqa: N818
    """Trop de demandes en même temps (429)."""

    default_code = "provider_rate_limited"
    default_message = "Le service d’IA est très sollicité. Réessayez dans un instant."
    default_status = 503


class ProviderInvalidInput(ProviderError):  # noqa: N818
    """Demande refusée : la relancer telle quelle donnerait le même résultat."""

    default_code = "provider_invalid_input"
    default_message = "Le modèle d’IA n’accepte pas cette demande."
    default_status = 422
    default_retryable = False


class ProviderFailed(ProviderError):  # noqa: N818
    """Panne ou échec chez le fournisseur."""


class ProviderTimeout(ProviderError):  # noqa: N818
    """Le fournisseur n'a pas répondu ou n'a pas fini à temps."""

    default_code = "provider_timeout"
    default_message = "La génération a pris trop de temps. Réessayez."
    default_status = 504
