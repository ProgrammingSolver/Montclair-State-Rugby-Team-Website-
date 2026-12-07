# Montclair State Rugby Website

## Render deployment

This project runs as one Flask web service on Render. Flask serves the public website, admin page, JavaScript, CSS, images, and API from the same origin. No Cloudflare Pages project, Pages Functions, proxy, or `RENDER_API_URL` variable is used.

### Render settings

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --bind 0.0.0.0:$PORT app:app`
- `DATABASE_URL`: Render PostgreSQL **Internal Database URL**
- `SECRET_KEY`: a long random secret
- `CREATE_TABLES_ON_STARTUP`: set to `true` for the first deployment after adding the content tables

Open the website at the Render service root and the admin panel at `/admin` on that same Render hostname.

## Content management

The admin panel manages multiple staff/player profiles, alumni profiles, news articles, the site logo URL, the Instagram URL, the homepage hero background image URL, and the About the Club photo URL. Public content is read from `/api/staff-profiles`, `/api/alumni`, `/api/news`, and `/api/site-settings`. The frontend requests these same-origin paths directly.

The new tables are `staff_profile`, `alumni_profile`, `news_article`, and `site_setting`. `db.create_all()` creates missing tables but does not alter existing tables. Keep `CREATE_TABLES_ON_STARTUP=true` for the first successful deployment so these tables are created, then it can be disabled.

## Images

New profile, alumni, news, logo, homepage hero background, and About the Club photo fields accept image URLs. Use publicly accessible HTTPS URLs from durable object storage or an image host such as Cloudinary for media. Render's temporary filesystem is not durable across deploys/restarts. Existing staff photo upload endpoints remain available but use the configured local upload directory.
