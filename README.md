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

## Image uploads and storage

Admin image uploads are stored as binary data in PostgreSQL, in the `stored_image` table. This covers the Team Action Photo, Homepage Background Photo, logo, staff photos, alumni photos, and news article photos. The content records store a URL such as `/api/images/<image-id>`, and Flask reads the image bytes from PostgreSQL when the browser requests that URL.

This means uploaded images survive Render spin-downs, service restarts, and redeployments without requiring a Render Persistent Disk. Replacing or deleting content removes the associated stored image record. Existing images that were uploaded to the old `uploads/staff/` folder are still served from that folder while those files remain present; upload them again after deploying this version so they are copied into PostgreSQL.

### Database setup for this update

Set `CREATE_TABLES_ON_STARTUP=true` in the Render service environment for the first deployment with this version. The app's `db.create_all()` call creates the new `stored_image` table without changing or deleting existing tables. Once the table has been created successfully, the setting can be disabled again if that is how the service was previously configured.

PostgreSQL stores image bytes in its binary `BYTEA` column. The existing 12 MB request limit still applies, and images are resized/optimized before they are saved.
