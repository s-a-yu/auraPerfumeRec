# Deploying Aura

Everything runs on free tiers: **Render** (API), **Vercel** (frontend), **Supabase** (database + auth), **Groq** (LLM), **UptimeRobot** (keeps the API awake).

Never commit secrets: they go in the Render, Vercel and Supabase dashboards only.

## 0. Before you start

- `main` builds and tests pass: `npm test` and `cd my-app && npx react-scripts build`
- Accounts: Render and Vercel (sign in with GitHub and grant access to this repo)
- Google sign-in set up (step 1)

## 1. Google sign-in (Supabase + Google Cloud)

1. [Google Cloud Console](https://console.cloud.google.com) → new project "Aura".
2. **APIs & Services → OAuth consent screen**: External; app name "Aura"; your support email; scopes `openid`, `email`, `profile`. Then **Publish app** (with only these basic scopes no Google review is needed; unpublished apps only allow listed test users).
3. **Credentials → Create credentials → OAuth client ID → Web application**.
   Authorized redirect URI: `https://<project-ref>.supabase.co/auth/v1/callback`
4. Supabase → **Authentication → Sign In / Providers → Google**: enable, paste the client ID and secret.
5. Supabase → **Sign In / Providers → Email**: turn off new email sign-ups until you have a domain + SMTP (see "Later"). Existing email accounts can still log in.

## 2. API on Render

1. Render → **New → Blueprint** → pick this repo. It reads [`render.yaml`](render.yaml).
2. Fill in the secrets it asks for:

   | variable | value |
   |---|---|
   | `DATABASE_URL` | Supabase → Connect → **Session pooler** string, with password |
   | `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
   | `GROQ_API_KEY` | from https://console.groq.com/keys |
   | `CORS_ORIGINS` | your Vercel URL (step 3). Use `http://localhost:3000` for the first deploy, then update. |

3. Deploy. The build installs packages and downloads the embedding model (a few minutes).
4. Check `https://<your-api>.onrender.com/health` returns `{"status":"ok"}`.

## 3. Frontend on Vercel

1. Vercel → **Add New → Project** → import this repo.
2. **Root Directory: `my-app`**. Framework preset: Create React App (auto-detected).
3. Environment variables:

   | variable | value |
   |---|---|
   | `REACT_APP_SUPABASE_URL` | `https://<project-ref>.supabase.co` |
   | `REACT_APP_SUPABASE_PUBLISHABLE_KEY` | `sb_publishable_...` (public by design) |
   | `REACT_APP_API_URL` | `https://<your-api>.onrender.com` |
   | `REACT_APP_EMAIL_SIGNUP` | `false` |

4. Deploy. [`my-app/vercel.json`](my-app/vercel.json) makes deep links like `/chat` work on refresh.
5. Note: Vercel builds with `CI=true`, so any ESLint warning fails the build. Keep the build warning-free.

## 4. Connect the pieces

1. Render → aura-api → Environment: set `CORS_ORIGINS=https://<your-app>.vercel.app` (comma-separate if you add a custom domain later). Render redeploys.
2. Supabase → **Authentication → URL Configuration**:
   - Site URL: `https://<your-app>.vercel.app`
   - Redirect URLs: `https://<your-app>.vercel.app/**` and `http://localhost:3000/**`

## 5. Keep the API awake

Render's free tier sleeps after 15 idle minutes (first request then takes 30-60 s).
[UptimeRobot](https://uptimerobot.com) (free) → New monitor → HTTP(s) → `https://<your-api>.onrender.com/health`, every 5 minutes.
One always-on service fits in Render's 750 free hours/month.

## 6. Smoke test

- Home page: pick notes → recommendations appear
- Sign up with Google → header shows Dashboard
- Ask Aura: send a message → picks with reasons; save one
- Dashboard: saved perfume appears; remove it
- Refresh on `/chat` and `/dashboard` → no 404

## Limits (configurable via Render env vars)

| limit | default | env var |
|---|---|---|
| chat turns per user per minute | 4 | `CHAT_LIMIT_PER_MINUTE` |
| chat turns per user per day | 60 | `CHAT_LIMIT_PER_DAY` |
| chat turns per minute, all users | 8 | `CHAT_LIMIT_GLOBAL_PER_MINUTE` |
| `/recommend` + `/perfumes/search` per IP per minute | 60 | `PUBLIC_LIMIT_PER_MINUTE` |

The global chat limit matches Groq's free tier (~8k tokens/min per model, ~3k tokens per turn, three models in the fallback chain). Raise it only if you move to a paid Groq tier.

## Later: email sign-up with confirmation

Needs a domain (~$10/yr):

1. Buy a domain; add it to Vercel (and `CORS_ORIGINS`, Supabase URLs).
2. [Resend](https://resend.com) (free tier): add + verify the domain (DNS records).
3. Supabase → Authentication → Emails → **SMTP settings**: Resend's SMTP host/user/key; sender `no-reply@yourdomain`.
4. Supabase: turn email sign-ups back on with **Confirm email** enabled; raise the email rate limit.
5. Add [Cloudflare Turnstile](https://developers.cloudflare.com/turnstile/) (free) to sign-up/login and enable CAPTCHA protection in Supabase Auth.
6. Vercel: `REACT_APP_EMAIL_SIGNUP=true`.
