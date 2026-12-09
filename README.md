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

The admin panel manages the schedule, season records, staff, roster/player profiles, alumni profiles, news articles, the Instagram link, and homepage site settings. Administrators select local image files for the website logo, homepage hero background, Team Action Photo, staff photos, roster profiles, alumni profiles, and news article photos. The Instagram field remains a URL because it is a social-media link, not an image. Public content is read from `/api/staff-profiles`, `/api/alumni`, `/api/news`, and `/api/site-settings`. The frontend requests these same-origin paths directly.

The new tables are `staff_profile`, `alumni_profile`, `news_article`, `site_setting`, and `stored_image`. `db.create_all()` creates missing tables but does not alter existing tables. Keep `CREATE_TABLES_ON_STARTUP=true` for the first successful deployment so these tables are created, then it can be disabled.

## Image uploads and storage

Admin image uploads are selected from the administrator's computer using file inputs and are submitted as `multipart/form-data`. Flask validates and optimizes JPG, PNG, or WEBP images, then stores the image bytes in PostgreSQL in the `stored_image` table. This covers the Team Action Photo, Homepage Background Photo, logo, staff photos, roster profiles, alumni photos, and news article photos. The content records store a same-origin URL such as `/api/images/<image-id>`, and Flask reads the image bytes from PostgreSQL when the browser requests that URL.

This means uploaded images survive Render spin-downs, service restarts, and redeployments without requiring a Render Persistent Disk. Replacing or deleting content removes the associated stored image record. Existing images that were uploaded to the old `uploads/staff/` folder are still served from that folder while those files remain present; upload them again after deploying this version so they are copied into PostgreSQL.

### Database setup for this update

Set `CREATE_TABLES_ON_STARTUP=true` in the Render service environment for the first deployment with this version. The app's `db.create_all()` call creates the new `stored_image` table without changing or deleting existing tables. Once the table has been created successfully, the setting can be disabled again if that is how the service was previously configured.

PostgreSQL stores image bytes in its binary `BYTEA` column. The existing 12 MB request limit still applies. The upload fields accept JPG, PNG, and WEBP images, and the server checks image content and dimensions before resizing/optimizing the image for storage. When editing an existing profile, alumni entry, or news article, leaving the file input empty keeps its current photo. When saving Site Settings, only newly selected files are replaced; existing images remain unchanged when no new file is selected.
