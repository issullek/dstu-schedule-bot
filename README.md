# DSTU Schedule Bot — Docker deployment on Render

This version installs Tesseract OCR and the Russian language data inside the Docker image.

## Render settings
1. Open the existing service → Settings → Build → Source → Edit.
2. Keep the same GitHub repository and `main` branch.
3. Change Runtime/Language to **Docker**.
4. Dockerfile Path: `./Dockerfile`.
5. Save/Deploy.
6. In Docker runtime there is no separate Python Build Command or Start Command: Dockerfile handles both.
7. Keep `BOT_TOKEN` in Environment. Render provides `PORT` and `RENDER_EXTERNAL_URL`.

Do not put the bot token in the Dockerfile or GitHub.

## Commands
- `/start` — choose faculty and group
- `/week` — pages where the selected group is detected
- `/groups` — group codes detected across the PDF
- `/refresh` — download and OCR the full faculty PDF

Note: OCR processes all pages, but this prototype currently returns matching pages as text rather than a fully structured timetable by lesson/day. OCR output must be checked against the official PDF.
