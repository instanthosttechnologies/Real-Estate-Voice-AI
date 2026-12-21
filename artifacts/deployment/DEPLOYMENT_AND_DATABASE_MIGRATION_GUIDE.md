# Deployment and Database Migration Guide (2026-12-15)

**Target:** `https://realestate.brainmagicai.com/`  
**Package:** `BrainMagic_RealEstate_Voice_AI_AWS_Final_20261215.zip`

## 1. Pre-Deployment Backups (Mandatory)
1. Back up the active production application directory (excluding `node_modules` / `.venv`) before extracting the new package.
2. Take a consistent production database backup before running any migration:
   - **PostgreSQL:** `pg_dump -Fc -f backup_pre_20261215.dump "$DATABASE_URL"`
   - **SQLite:** `.backup` / `sqlite3 <db_path> ".backup 'backup_pre_20261215.sqlite3'"`
3. Preserve production `.env`, `backend/.env`, `frontend/.env.local`, AWS Bedrock credentials/profile, SMTP credentials, `OTP_HMAC_SECRET`, reverse proxy / HTTPS / WebSocket (`/api/v1/ws/voice`) routing, and analytics tags. Do **not** overwrite production `.env` files with `.env.production.example`.

## 2. Database Migration (Duplicate Contact Support)
1. **Preflight:** Inspect indexes on `customers` (`ix_customers_phone`, any unique constraint on `email` or `phone`).
2. **PostgreSQL:**
   ```sql
   DROP INDEX IF EXISTS ix_customers_phone;
   CREATE INDEX IF NOT EXISTS ix_customers_phone ON customers (phone);
   -- If a unique constraint exists on customers.phone or customers.email:
   -- ALTER TABLE customers DROP CONSTRAINT IF EXISTS <constraint_name>;
   ```
3. **SQLite (Offline / Non-Destructive):**
   ```bash
   python tools/migrate_customer_contacts.py --database <path_to_sqlite> --backup <new_backup_path>
   python tools/migrate_customer_contacts.py --database <path_to_sqlite> --backup <new_backup_path> --apply
   ```
4. Also run `alembic upgrade head` inside `backend/` if schema revisions are pending.

## 3. Application Build & Restart
1. **Backend:**
   - Install dependencies: `pip install -r backend/requirements.txt`
   - Verify `OTP_HMAC_SECRET` (>= 32 chars), `OTP_REAL_EMAIL_ENABLED=true`, `OTP_SMTP_HOST`, `OTP_SMTP_PORT`, `OTP_SMTP_USER`, `OTP_SMTP_PASSWORD`, `OTP_SMTP_FROM_EMAIL`, and `DEMO_DATASET_PATH` pointing to `BrainMagic_RealEstate_Demo_Sequential.xlsx`.
   - Restart the FastAPI / Uvicorn backend service.
2. **Frontend:**
   - `cd frontend && npm ci && npm run build`
   - Restart the Next.js frontend service.

## 4. Post-Deployment Verification Checklist
- `GET /health` returns HTTP `200` (`status: healthy`).
- Homepage (`/`) renders **I'm a Customer** / **Customer Portal** without vertical page scroll on desktop/laptop.
- **New Customer** (`Full Name`, `Phone Number`, `Email Address`) shows blue validation ticks and activates `Start Conversation` in blue.
- **Existing Customer** (`Email Address` only) activates `Start Conversation` in blue and starts a voice session with general greeting (`Welcome! I'm your property assistant...`) without OTP.
- WebSocket `/api/v1/ws/voice` connects cleanly and exchanges audio.
- Site visit booking triggers **Booking Verification** modal, sends `Verify Your Site Visit | Brainmagic Real Estate AI` email, and confirms visit + sends `Site Visit Confirmed | Brainmagic Real Estate AI` email only upon valid 6-digit OTP.
- Administrator sign-in (`/login` -> `/admin`) remains protected.
