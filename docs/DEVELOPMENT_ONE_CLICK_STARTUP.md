# Development one-click startup

Double-click `Start_BrainMagic_Development_Safe.bat` in the Development project root. It runs its PowerShell helper, validates the project Python/Node installations and SQLite file, and waits for backend and frontend HTTP readiness before opening `http://localhost:3001`.

The matching stop action is `Stop_BrainMagic_Development_Safe.bat`. It terminates only the exact PIDs recorded by the safe launcher after checking their process start time, executable, command line, and loopback port ownership. An unrecorded or mismatched process is never killed; startup reports the occupied port and leaves it alone.

## Database preservation

The original running Development backend used the isolated SQLite file under the Copilot session folder. Before switching to a persistent path, the existing database was inventoried, backed up, and cloned with SQLite's online backup API (no schema migration). The clone and timestamped backup passed `PRAGMA integrity_check`; table counts matched. Existing customer and audit rows were preserved.

The persistent Development-only database is:

`%LOCALAPPDATA%\BrainMagic\RealEstateVoiceAI\Development\brainmagic_development.sqlite3`

Its backups are in the adjacent `Backups` directory. The launcher refuses to overwrite, recreate, or migrate a missing/invalid database. Restore or explicitly initialize a database before retrying if it is missing.

The mock OTP test inbox is stored in this same local Development data directory. Startup enables mock delivery and disables real email, AWS credentials/profile lookup, and AWS instance metadata. `DISABLE_AWS_ACCESS=True` also blocks credential resolution before the AWS SDK provider chain, even if an AWS profile remains in `backend/.env`. Startup explicitly sets Development-only login off, mock voice on, live approval off, dry-run on, dataset mode on, and unpublished-property preview off.

Frontend API/WebSocket URLs are set for port 8001 by the startup process and take precedence over `.env.local`; the Development frontend is bound to `127.0.0.1:3001`.
