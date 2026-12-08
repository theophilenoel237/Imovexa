# Google Sign-In setup

Imovexa uses Django Allauth's Google OAuth 2.0 / OpenID Connect provider. Google
sign-in is optional: the existing email/password registration and login remain
available when the Google OAuth environment variables are empty.

## Google Cloud Console

1. Select or create a Google Cloud project and configure the OAuth consent
   screen. Add the required branding and contact details, and add test users
   while the app is in testing mode.
2. Create an OAuth client ID with application type **Web application**.
3. Add the following exact URI to **Authorized redirect URIs** for local
   development:

   ```text
   http://localhost:8000/auth/google/login/callback/
   ```

4. Add the production URI using the public HTTPS host. For Render's generated
   service domain, use:

   ```text
   https://<your-service>.onrender.com/auth/google/login/callback/
   ```

   If you configure a custom domain, register its callback URL as well. Register
   a separate callback for every production hostname users may use.
   The protocol, hostname, path, and trailing slash must match exactly.

## Environment configuration

Keep the client secret out of source control and frontend code. Add the OAuth
credentials to the server's ignored `.env` file or deployment secret store:

```dotenv
GOOGLE_OAUTH_CLIENT_ID=your-web-client-id
GOOGLE_OAUTH_CLIENT_SECRET=your-web-client-secret
```

Set both values or leave both empty. Restart Django after changing them. The
Google buttons are only rendered when both are configured. Allauth handles the
OAuth state and callback validation; Google email authentication is enabled
only for Google's verified email claims. Existing accounts are connected only
after a verified Google email matches the account, and inactive or restricted
coordinator accounts remain subject to Imovexa's normal access rules.

No additional Imovexa database schema is introduced by this integration.
Apply the installed Allauth migrations in each environment:

```powershell
python manage.py migrate
python manage.py check
```

## Local verification

1. Install the project requirements and configure the Google credentials.
2. Confirm `http://localhost:8000/auth/google/login/callback/` is registered in
   Google Cloud Console.
3. Run `python manage.py runserver`, then open the coordinator registration
   or login page and use **Continue with Google**.
4. Verify a new user is created as a coordinator, has no local password, and
   can complete optional contact and agency details from the existing profile
   page. Verify a previously linked, active coordinator returns to the
   coordinator dashboard.
5. Verify an existing account with the same verified email is used rather than
   duplicated, and pending, suspended, rejected, or inactive accounts cannot
   gain access through Google.
6. Confirm the traditional email/password registration and login still work.
