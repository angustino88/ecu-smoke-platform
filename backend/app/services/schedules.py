from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cronsim import CronSim, CronSimError

from app.services.errors import ServiceError


def next_time(cron: str, timezone: str, after: datetime) -> datetime:
    try:
        local = after.astimezone(ZoneInfo(timezone))
        return next(CronSim(cron, local)).astimezone(UTC)
    except (CronSimError, StopIteration) as error:
        raise ServiceError(f"{cron!r} is not a time. Example: 0 22 * * 1-5") from error
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ServiceError(f"{timezone!r} is not a time zone. Example: Europe/Berlin") from error
