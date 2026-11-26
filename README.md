# Xtuti E-Commerce Store (Railway Ready)

Simple, fast e-commerce storefront for the 41-product Xtuti catalog (`XT-001` to `XT-041`), built with zero external dependencies so it deploys cleanly on **Railway.com**.

## Contact Shown in Header
- **Mobile:** `9810069119`
- **Email:** `xtutithestore_@hotmail.com`
- **Address:** `237 lower, Ground floor, C Block, Kailash Hills, East of Kailash, New Delhi, Delhi 110065`

## Run Locally
```bash
python server.py
```
Then open `http://localhost:8080`.

## Deploy to Railway.com (Temporary / Live Hosting)
1. Push this `xtuti-railway-store` folder to a GitHub repository (or use Railway CLI: `railway up`).
2. On [railway.com](https://railway.com), click **New Project → Deploy from GitHub repo** (or `railway init && railway up`).
3. Railway automatically detects Python, runs `python server.py`, and exposes your public `*.up.railway.app` URL.
4. Click **Settings → Networking → Generate Domain** to get your live temporary link.
