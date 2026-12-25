"""Recovery of last resort: a lost phone, no backup codes and no other admin.

    python -m scripts.reset_two_step someone@studio.com

Run by whoever operates the server (it needs the database and, with Supabase, the service role key).
Removes that account's authenticator, ends its sessions and prints a new temporary password once.
"""
import sys

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models import User
from app.services import identity, two_step_recovery


def main(argv: list[str]) -> None:
    if len(argv) != 1:
        sys.exit("Usage: python -m scripts.reset_two_step <email or Employee ID>")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(func.lower(User.email) == identity.login_email(argv[0])))
        if user is None or not user.is_active or user.deleted_at is not None:
            sys.exit("No active account with that email or Employee ID")
        password = identity.generate_password()
        two_step_recovery.remove_authenticator(db, user, password, actor_id=user.id, ip=None, action="user.mfa_reset")
        print(f"Authenticator removed for {user.full_name}. Temporary password (shown once): {password}")


if __name__ == "__main__":
    main(sys.argv[1:])
