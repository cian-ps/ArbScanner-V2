# Deployment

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
