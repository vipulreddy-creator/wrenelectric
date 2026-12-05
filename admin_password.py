"""Interactively create an environment-ready WREN admin password hash."""

import getpass

from admin_passwords import hash_admin_password


def main():
    password = getpass.getpass("New admin password (12+ characters): ")
    confirmation = getpass.getpass("Confirm admin password: ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")
    if password != confirmation:
        raise SystemExit("Passwords did not match.")
    print("ADMIN_PASSWORD_HASH=" + hash_admin_password(password))


if __name__ == "__main__":
    main()
