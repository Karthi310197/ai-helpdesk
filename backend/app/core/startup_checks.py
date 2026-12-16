import logging

logger = logging.getLogger("startup")

WEAK_SECRETS = {"", "dev-only-change-me", "replace-with-a-long-random-string", "changeme"}


def jwt_problem(settings) -> str | None:
    if settings.jwt_secret in WEAK_SECRETS or len(settings.jwt_secret) < 32:
        return "JWT_SECRET must be a random value of at least 32 characters"
    return None


def production_problems(settings) -> list[str]:
    found = []
    if (problem := jwt_problem(settings)) is not None:
        found.append(problem)
    if "helpdesk:helpdesk@" in settings.database_url:
        found.append("DATABASE_URL still uses the default database password")
    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if "*" in origins:
        found.append("CORS_ORIGINS must list your real site, not *")
    if settings.webhook_url and not (settings.webhook_secret and settings.webhook_token):
        found.append("WEBHOOK_SECRET and WEBHOOK_TOKEN are required when WEBHOOK_URL is set")
    return found


def enforce(settings) -> None:
    """Refuse to start an unsafe production configuration. In development, only warn."""
    if settings.environment == "production":
        found = production_problems(settings)
        if found:
            raise RuntimeError("Unsafe production configuration:\n- " + "\n- ".join(found))
    elif (warning := jwt_problem(settings)) is not None:
        logger.warning("%s (acceptable for local development only)", warning)
