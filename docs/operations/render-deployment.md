# Render deployment

Create a Python Web Service from the repository with these commands:

```text
Build Command: bash build.sh
Start Command: gunicorn imovexa_project.wsgi:application --bind 0.0.0.0:$PORT
```

The build script installs `requirements.txt`, collects static files into
`STATIC_ROOT`, and applies database migrations. WhiteNoise serves the collected
static files from the web process.

## Required environment variables

- `DJANGO_SECRET_KEY`: a unique, random secret of at least 50 characters.
- `DJANGO_DEBUG`: set to `False`.
- `DATABASE_URL`: the PostgreSQL connection URL from the database provider.
- `DJANGO_ALLOWED_HOSTS`: comma-separated public hostnames. Render's
  `RENDER_EXTERNAL_HOSTNAME` is also allowed automatically.

Set `DJANGO_CSRF_TRUSTED_ORIGINS` to any additional HTTPS origins (comma
separated); Render's generated HTTPS origin is trusted automatically. Production
HTTPS redirects, secure cookies, and the forwarded-protocol setting are enabled
when `DJANGO_DEBUG=False`.

## Optional Google OAuth environment variables

Set both `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`, or leave
both unset to keep Google sign-in disabled. In Google Cloud Console, register
the authorized redirect URI:

```text
https://<your-service>.onrender.com/auth/google/login/callback/
```

Replace the hostname with the actual Render service hostname, and add another
redirect URI if using a custom domain. Keep the OAuth secret only in Render's
environment-variable settings.

## Free-service storage note

The application stores listing uploads and private documents on its local
filesystem. A Render Free Web Service has an ephemeral filesystem, so uploaded
files can be lost when the service restarts or is redeployed. Use persistent
object storage or a supported persistent disk before relying on the service for
durable uploads. Do not expose the private-document directory publicly.
