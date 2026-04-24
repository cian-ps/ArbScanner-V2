# Deployment

## Docker (One Command)

Create a `.env` file in the project root with your environment variables (for example: `ODDS_API_KEY=<your-api-key>`).

Start the app:

```bash
docker compose up --build -d
```

Open:

```text
http://localhost:8000
```

Useful commands:

```bash
# Follow logs
docker compose logs -f app

# Stop containers
docker compose down

# Rebuild and restart
docker compose up --build -d
```

The compose file maps host port `${PORT:-8000}` to container port `8000` and loads env vars from `.env`.
SQLite data is persisted across restarts via the `arb_scanner_data` volume.

## Local

```bash
pip install -r requirements.txt
cp .env.example .env
python run.py
```

## Notes
- Default app URL: `http://localhost:8000`
- Keep `.env` out of version control
- Use a valid Odds API key before deploying

## GitHub Actions
CI runs `python -m pytest tests -v` on pushes and PRs.
