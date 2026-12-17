# passman

Requires Python 3.10+.

    pip install -r requirements.txt
    python -m passman                 # vault at ~/.passman.db
    python -m passman --db my.db
    python -m unittest discover -s tests -t .

## Layout
- `domain.py`: data types and errors
- `crypto.py`: scrypt key derivation, AES-256-GCM
- `storage.py`: SQLite, parameterised queries
- `service.py`: use cases
- `cli.py`: terminal interface
- `generator.py`: `secrets`-based passwords

## Security notes
- The master password and key are never written to disk.
- Usernames and passwords are encrypted. **Website names are not**, so they can be searched.
- Encryption does not detect deleted rows or an older copy of the database being restored.
- It cannot protect against malware or a keylogger on your machine.
- Python cannot reliably wipe secrets from memory.
- Revealed passwords stay in terminal scrollback.
- The idle lock applies at the next menu entry; it does not clear the screen.
- This is a learning project and has not been audited.
