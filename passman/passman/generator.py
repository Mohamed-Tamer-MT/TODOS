import secrets
import string

SYMBOLS = "!@#$%^&*()-_=+[]{}:,.?"
GROUPS = (string.ascii_lowercase, string.ascii_uppercase, string.digits, SYMBOLS)


def generate_password(length: int = 20) -> str:
    if not 12 <= length <= 128:
        raise ValueError("Length must be between 12 and 128.")
    alphabet = "".join(GROUPS)
    while True:  # rejection sampling: every valid password is equally likely
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        if all(any(c in group for c in password) for group in GROUPS):
            return password
