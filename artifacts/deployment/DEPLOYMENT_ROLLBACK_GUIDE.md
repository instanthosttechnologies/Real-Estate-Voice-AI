# Deployment Rollback Guide (2026-12-15)

If any critical issue occurs after deploying `BrainMagic_RealEstate_Voice_AI_AWS_Final_20261215.zip`:

1. **Stop Services:** Stop the backend (FastAPI/Uvicorn) and frontend (Next.js) processes.
2. **Restore Previous Application Code:**
   - Restore the pre-deployment application directory backup (or re-extract `BrainMagic_RealEstate_Voice_AI_AWS.zip` while preserving production `.env` files).
3. **Database Rollback (Only if Required):**
   - Note: Replacing the unique `ix_customers_phone` index with a non-unique index is **backward-compatible** with older application reads, unless duplicate phone rows were inserted after deployment.
   - If a full rollback is required, restore from `backup_pre_20261215.dump` (PostgreSQL `pg_restore`) or `backup_pre_20261215.sqlite3`.
4. **Rebuild & Restart:**
   - Run `npm run build` in `frontend/` if restoring source.
   - Start backend and frontend services and verify `GET /health` and `/login` (Admin).
