# Deploying to Render

`render.yaml` defines everything: Postgres (`sms-db`), the Django API (`sms-api`, Docker), the admin/teacher app (`sms-admin`) and the parent app (`sms-parent`) as static sites.

## Steps
1. Push this folder to a GitHub/GitLab repo (the folder containing `render.yaml` must be the repo root).
2. Render dashboard -> **New + -> Blueprint** -> pick the repo. When prompted, fill in:
   - `PLATFORM_ADMIN_USERNAME` / `PLATFORM_ADMIN_PASSWORD` (on `sms-api`) - your Platform Super Administrator login. Use a strong password (Django's password rules apply). Created on first start only; changing the variable later does not change the password.
   - Leave `CORS_ALLOWED_ORIGINS` and the two `VITE_API_BASE_URL` values blank for now.
3. Wait for the first deploy. Note the three URLs Render gives you.
4. Set the values and redeploy:
   - `sms-api` -> `CORS_ALLOWED_ORIGINS` = `https://<sms-admin>.onrender.com,https://<sms-parent>.onrender.com` (no trailing slashes)
   - `sms-admin` and `sms-parent` -> `VITE_API_BASE_URL` = `https://<sms-api>.onrender.com`
   - Manual deploy of both static sites (VITE_* values are baked in at build time).
5. Open the admin site and sign in with the platform admin credentials, **leaving the school code empty**. You land on the Schools list; create a school from there.

## What happens on every API start (`scripts/start.sh`)
`migrate` -> `bootstrap_platform_admin` (no-op if one exists) -> gunicorn on `$PORT`.

## Notes
- Health check: `GET /healthz/`.
- Django admin is at `/django-admin/` and shows empty tenant tables by design (RLS). Treat it as engineering-only.
- The app connects with Render's normal database user. That user is not a superuser, which is what Row-Level Security needs - do not switch it to one.
- Celery/Redis are not needed: nothing in the request path dispatches tasks (`apps/imports/tasks.py` is unused by the views).
- `docker-compose.yml` still works for local use; its `command:` overrides the Dockerfile's start script.
- Free-plan caveats: Render's free Postgres expires after a limited period and free web services sleep when idle. Use paid plans before real schools rely on it.
- Uploaded files are not stored by this app (documents reference external storage), so no persistent disk is required.
