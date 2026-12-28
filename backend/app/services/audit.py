from sqlalchemy.orm import Session

from app.models import Audit, User


def note(s: Session, user: User | str, action: str, target: str) -> None:
    s.add(Audit(who=user if isinstance(user, str) else user.name, action=action, target=target))
