"""Terminal interface."""
import argparse
import time
from getpass import getpass
from pathlib import Path

from .domain import VaultError
from .generator import generate_password
from .service import Vault
from .storage import SQLiteRepository

IDLE_LIMIT = 120  # seconds
MENU = "\n1) Add  2) Search  3) Generate password  4) Delete  5) Quit\n> "


def open_vault(repo) -> Vault:
    if not Vault.exists(repo):
        print("Creating a new vault. A forgotten master password cannot be recovered.")
        first = getpass("New master password: ")
        if first != getpass("Repeat it: "):
            raise VaultError("Passwords do not match.")
        return Vault.create(repo, first)
    for attempt in range(3):
        try:
            return Vault.unlock(repo, getpass("Master password: "))
        except VaultError as error:
            print(error)
            time.sleep(2**attempt)
    raise VaultError("Too many failed attempts.")


def add(vault: Vault) -> None:
    website = input("Website: ")
    username = input("Username: ")
    password = getpass("Password (blank to generate): ") or generate_password()
    print(f"Saved as entry {vault.add(website, username, password)}.")


def search(vault: Vault) -> None:
    matches = vault.search(input("Website contains (blank for all): "))
    if not matches:
        print("No matches.")
        return
    for c in matches:
        print(f"  [{c.id}] {c.website}  {c.username}  ********")
    choice = input("ID to reveal (Enter to skip): ").strip()
    for c in matches:
        if str(c.id) == choice:
            print(f"Password: {c.password}")


def generate(_vault: Vault) -> None:
    try:
        print(generate_password(int(input("Length [20]: ") or 20)))
    except ValueError as error:
        print(error)


def delete(vault: Vault) -> None:
    choice = input("ID to delete: ").strip()
    if not choice.isdecimal():
        print("Enter a numeric ID.")
    elif input("Type 'yes' to confirm: ") == "yes":
        vault.delete(int(choice))
        print("Deleted.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="passman")
    parser.add_argument("--db", type=Path, default=Path.home() / ".passman.db")
    repo = SQLiteRepository(parser.parse_args().db)
    actions = {"1": add, "2": search, "3": generate, "4": delete}
    try:
        vault = open_vault(repo)
        while True:
            last_active = time.time()
            choice = input(MENU).strip()
            if choice == "5":
                break
            if time.time() - last_active > IDLE_LIMIT:
                print("Locked after inactivity.")
                vault = open_vault(repo)
                continue
            action = actions.get(choice)
            if action:
                try:
                    action(vault)
                except VaultError as error:
                    print(error)
    except VaultError as error:
        raise SystemExit(str(error))
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        repo.close()
