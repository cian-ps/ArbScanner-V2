import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from dataclasses import asdict

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
import httpx

from backend.auth import create_access_token, create_verification_token, decode_token, hash_password, verify_password
from backend.database import create_user, get_alert_count, get_filtered_alerts, get_recent_alerts, get_user_by_email, get_user_by_id, increment_daily_alert_count, init_db, save_alert, verify_user_email
from backend.detection import detect_arbitrage
from backend.email_service import send_verification_email, send_welcome_email
from backend.ingestion import get_live_score, run_ingestion_loop
from backend.pnl import get_user_pnl, log_bet, update_bet_outcome
from backend.payments import create_checkout_url, handle_subscription_cancelled, handle_subscription_created, handle_subscription_updated, verify_webhook_signature
from backend.telegram_alerts import send_telegram_alert, send_telegram_test_message
from backend import config as cfg


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

_ingestion_task: asyncio.Task | None = None
_telegram_task: asyncio.Task | None = None
_telegram_queue: asyncio.Queue[dict] | None = None
_login_attempts: dict[str, deque[float]] = defaultdict(deque)
security = HTTPBearer(auto_error=False)
LOGIN_RATE_LIMIT_ATTEMPTS = 5
LOGIN_RATE_LIMIT_WINDOW_SECONDS = 5 * 60


def _normalize_limit(limit: int, minimum: int = 1, maximum: int = 500) -> int:
    return max(minimum, min(limit, maximum))


def _normalize_offset(offset: int) -> int:
    return max(0, offset)


def _normalize_ratio(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(value, maximum))


def _normalize_min_arb(value: float) -> float:
    return max(1.0, value)


def _enforce_login_rate_limit(email: str):
    now = time.time()
    attempts = _login_attempts[email]
    while attempts and now - attempts[0] > LOGIN_RATE_LIMIT_WINDOW_SECONDS:
        attempts.popleft()
    if len(attempts) >= LOGIN_RATE_LIMIT_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")
    attempts.append(now)


def _clear_login_rate_limit(email: str):
    _login_attempts.pop(email, None)


async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if not credentials:
        return None
    payload = decode_token(credentials.credentials)
    if not payload:
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    return await get_user_by_id(int(user_id))


async def require_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    user = await get_current_user(credentials)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email not verified")
    return user


async def require_pro(credentials: HTTPAuthorizationCredentials = Depends(security)):
    user = await require_user(credentials)
    if user.tier not in ("pro", "admin"):
        raise HTTPException(status_code=403, detail="Pro subscription required")
    return user


async def require_admin(credentials: HTTPAuthorizationCredentials = Depends(security)):
    user = await require_user(credentials)
    if user.tier != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


async def ingestion_worker():
    logger.info("Ingestion worker started")
    async for snapshot in run_ingestion_loop():
        try:
            alerts = detect_arbitrage(snapshot)
            for alert in alerts:
                await save_alert(alert)
                try:
                    await _queue_telegram_alert(_serialize_alert_for_telegram(alert), stake=200)
                except Exception as exc:
                    logger.error("Error queueing Telegram alert: %s", exc)
        except Exception as exc:
            logger.error("Error processing snapshot: %s", exc)


def _serialize_alert_for_telegram(alert) -> dict:
    data = asdict(alert)
    data["constituent_bets"] = [dict(bet) for bet in data.get("constituent_bets", [])]
    return data


async def _queue_telegram_alert(alert: dict, stake: float = 200):
    payload = {"alert": alert, "stake": stake}
    if _telegram_queue is None:
        asyncio.create_task(send_telegram_alert(alert, stake=stake))
        return
    await _telegram_queue.put(payload)


async def telegram_delivery_worker():
    logger.info("Telegram delivery worker started")
    while True:
        if _telegram_queue is None:
            await asyncio.sleep(0.1)
            continue

        payload = await _telegram_queue.get()
        try:
            await send_telegram_alert(payload["alert"], stake=payload["stake"])
        except Exception as exc:
            logger.error("Queued Telegram delivery failed: %s", exc)
        finally:
            _telegram_queue.task_done()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _ingestion_task, _telegram_queue, _telegram_task

    cfg.validate_startup_config()
    await init_db()
    _telegram_queue = asyncio.Queue()
    _telegram_task = asyncio.create_task(telegram_delivery_worker())
    _ingestion_task = asyncio.create_task(ingestion_worker())
    logger.info("Application started; ingestion running")
    yield
    if _ingestion_task is not None:
        _ingestion_task.cancel()
        try:
            await _ingestion_task
        except asyncio.CancelledError:
            pass
    if _telegram_queue is not None:
        await _telegram_queue.join()
    if _telegram_task is not None:
        _telegram_task.cancel()
        try:
            await _telegram_task
        except asyncio.CancelledError:
            pass
    logger.info("Application shutdown")


app = FastAPI(
    title="Live Arbitrage Scanner",
    description="Real-time sports arbitrage opportunity detection",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response


@app.get("/api/alerts")
async def get_alerts(limit: int = 50):
    alerts = await get_recent_alerts(limit=_normalize_limit(limit))
    return {"alerts": alerts, "count": len(alerts)}


@app.get("/api/health")
async def health():
    is_active = (
        _ingestion_task is not None
        and not _ingestion_task.done()
        and not _ingestion_task.cancelled()
    )
    return {"status": "running", "ingestion_active": is_active}


def _enrich_alerts_with_scores(alerts: list[dict]) -> list[dict]:
    enriched = []
    for alert in alerts:
        item = dict(alert)
        score = get_live_score(item.get("event_id", ""))
        if score:
            item["live_score"] = score
        enriched.append(item)
    return enriched


@app.get("/api/alerts/all")
async def get_all_alerts(
    limit: int = 200,
    sport: str = None,
    min_confidence: float = 0.0,
    min_arb: float = 1.0,
    offset: int = 0,
):
    limit = min(limit, 500)
    alerts = await get_filtered_alerts(
        limit=_normalize_limit(limit),
        offset=_normalize_offset(offset),
        sport=sport,
        min_confidence=_normalize_ratio(min_confidence),
        min_arb=_normalize_min_arb(min_arb),
    )
    alerts = _enrich_alerts_with_scores(alerts)
    return {
        "alerts": alerts,
        "count": len(alerts),
        "offset": _normalize_offset(offset),
        "tier": "public",
        "limit_applied": _normalize_limit(limit),
        "daily_alert_count": None,
    }


@app.post("/api/auth/register")
async def register(payload: dict):
    email = payload.get("email", "").lower().strip()
    password = payload.get("password", "")
    name = payload.get("name", "").strip()

    if not email or not password or not name:
        raise HTTPException(status_code=400, detail="Email, password and name are required")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Invalid email address")

    existing = await get_user_by_email(email)
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")

    password_hash = hash_password(password)
    await create_user(email=email, name=name, password_hash=password_hash)
    token = create_verification_token(email)
    await send_verification_email(email, token)
    return {"message": "Account created. Check your email to verify your account.", "email": email}


@app.get("/api/auth/verify")
async def verify_email(token: str):
    payload = decode_token(token)
    if not payload or payload.get("type") != "verify":
        raise HTTPException(status_code=400, detail="Invalid or expired verification link")

    email = payload.get("sub")
    success = await verify_user_email(email)
    if not success:
        raise HTTPException(status_code=404, detail="User not found")

    user = await get_user_by_email(email)
    await send_welcome_email(email, user.name)
    return HTMLResponse("""
    <html><body style="font-family:system-ui;background:#080b14;color:#e2e8f0;display:flex;align-items:center;justify-content:center;height:100vh;margin:0">
    <div style="text-align:center;padding:40px;background:#0d1117;border-radius:16px;border:1px solid #1e2736">
    <div style="color:#10b981;font-size:48px;margin-bottom:16px">✓</div>
    <h1 style="color:#10b981;margin-bottom:8px">Email Verified!</h1>
    <p style="color:#64748b;margin-bottom:24px">Your account is now active. You can close this tab and log in.</p>
    <a href="/" style="background:#10b981;color:#000;padding:12px 24px;border-radius:8px;text-decoration:none;font-weight:700">Open ArbScanner Pro</a>
    </div></body></html>
    """)


@app.post("/api/auth/login")
async def login(payload: dict):
    email = payload.get("email", "").lower().strip()
    password = payload.get("password", "")

    _enforce_login_rate_limit(email)

    user = await get_user_by_email(email)
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Please verify your email first")

    _clear_login_rate_limit(email)
    token = create_access_token({"sub": str(user.id)})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "tier": user.tier,
        },
    }


@app.get("/api/auth/me")
async def get_me(user=Depends(require_user)):
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "tier": user.tier,
        "daily_alert_count": user.daily_alert_count,
        "daily_limit": cfg.FREE_DAILY_ALERT_LIMIT if user.tier == "free" else None,
    }


@app.post("/api/analyze")
async def analyze_alert(payload: dict):
    alert = payload.get("alert", {})
    stake = float(payload.get("stake", 200))
    arb_pct = float(alert.get("arbitrage_percentage", 1.0))
    profit_pct = (arb_pct - 1.0) * 100
    guaranteed_profit = stake * (arb_pct - 1.0)

    prompt = _build_analysis_prompt(alert, stake)

    messages = [{"role": "user", "content": prompt}]

    if cfg.MINIMAX_API_KEY:
        try:
            import anthropic

            client = anthropic.Anthropic(
                api_key=cfg.MINIMAX_API_KEY,
                base_url="https://api.minimax.io/anthropic",
            )
            response = await asyncio.to_thread(
                lambda: client.messages.create(
                    model="MiniMax-M2.7",
                    max_tokens=1000,
                    messages=[{"role": "user", "content": prompt}],
                )
            )
            text_blocks = [block.text for block in response.content if hasattr(block, "text")]
            analysis_text = "\n".join(text_blocks).strip()
            if not analysis_text:
                raise ValueError("MiniMax returned no text blocks")
            verdict = _extract_verdict(analysis_text)
            return {
                "analysis": analysis_text,
                "verdict": verdict,
                "guaranteed_profit": round(guaranteed_profit, 2),
                "profit_pct": round(profit_pct, 2),
                "provider": "minimax",
            }
        except Exception as e:
            logger.warning(f"MiniMax failed, trying Kimi fallback: {e}")

    if cfg.KIMI_API_KEY:
        try:
            from openai import AsyncOpenAI

            kimi_client = AsyncOpenAI(
                api_key=cfg.KIMI_API_KEY,
                base_url="https://api.moonshot.ai/v1",
            )
            response = await kimi_client.chat.completions.create(
                model="kimi-k2.5",
                messages=[
                    {"role": "system", "content": "You are a helpful sports arbitrage betting analyst."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=1000,
            )
            analysis_text = response.choices[0].message.content
            verdict = _extract_verdict(analysis_text)
            return {
                "analysis": analysis_text,
                "verdict": verdict,
                "guaranteed_profit": round(guaranteed_profit, 2),
                "profit_pct": round(profit_pct, 2),
                "provider": "kimi",
            }
        except Exception as e:
            logger.error(f"Kimi fallback also failed: {e}")

    return {
        "analysis": "AI analysis unavailable. Check your MINIMAX_API_KEY and KIMI_API_KEY in .env.",
        "verdict": "UNKNOWN",
        "guaranteed_profit": round(guaranteed_profit, 2),
        "profit_pct": round(profit_pct, 2),
        "provider": "none",
    }


@app.post("/api/pnl/log")
async def log_pnl_bet(payload: dict, user=Depends(require_pro)):
    return await log_bet(
        user_id=user.id,
        alert_id=payload.get("alert_id", ""),
        event_name=payload.get("event_name", ""),
        sport=payload.get("sport", ""),
        stake=float(payload.get("stake", 0)),
        arb_pct=float(payload.get("arb_pct", 1.0)),
        expected_profit=float(payload.get("expected_profit", 0)),
        bookmakers=payload.get("bookmakers", []),
        notes=payload.get("notes", ""),
    )


@app.patch("/api/pnl/{record_id}")
async def update_pnl(record_id: int, payload: dict, user=Depends(require_pro)):
    return await update_bet_outcome(
        record_id=record_id,
        user_id=user.id,
        actual_profit=float(payload.get("actual_profit", 0)),
        outcome=payload.get("outcome", "WIN"),
    )


@app.get("/api/pnl")
async def get_pnl(user=Depends(require_pro)):
    return await get_user_pnl(user.id)


def _build_analysis_prompt(alert: dict, stake: float) -> str:
    bets = alert.get("constituent_bets", [])
    arb_pct = float(alert.get("arbitrage_percentage", 1.0))
    profit_pct = (arb_pct - 1.0) * 100
    guaranteed_profit = stake * (arb_pct - 1.0)
    sport = alert.get("sport", "unknown").upper()
    event_id = alert.get("event_id", "unknown")
    is_opaque_event = bool(re.fullmatch(r"[A-Z]+_[0-9a-f]+", event_id, re.IGNORECASE))
    event_name = event_id.replace("_", " ").title()
    confidence = float(alert.get("confidence_score", 0))
    persistence = float(alert.get("persistence_prediction", 0))
    market_type = alert.get("market_type", "unknown").upper()
    priority = float(alert.get("priority_score", 0))
    timestamp = alert.get("timestamp", 0)
    event_search_instruction = (
        "Use the sportsbook's live event list for this sport and match the market, odds, and outcomes shown below because the feed does not include a human-readable event name."
        if is_opaque_event
        else f"Use \"{event_name}\" as the primary search term on each bookmaker."
    )

    bet_lines = []
    for i, bet in enumerate(bets, 1):
        leg_stake = stake * float(bet.get("stake_proportion", 0))
        bookmaker = bet.get("bookmaker_id", "unknown").replace("_", " ").title()
        outcome = bet.get("outcome_id", "unknown").replace("_", " ").title()
        odds = bet.get("odds_decimal", 0)
        prop = bet.get("stake_proportion", 0) * 100
        implied_prob = (1 / odds * 100) if odds > 0 else 0
        bet_lines.append(
            f"  LEG {i}: {outcome}\n"
            f"    Bookmaker : {bookmaker}\n"
            f"    Decimal Odds : {odds}\n"
            f"    Implied Probability : {implied_prob:.1f}%\n"
            f"    Your Stake : ${leg_stake:.2f} ({prop:.1f}% of total)\n"
            f"    Payout if wins : ${leg_stake * odds:.2f}\n"
        )
    bets_block = "\n".join(bet_lines)

    if confidence >= 0.85:
        conf_label = "VERY HIGH — Multiple consecutive snapshots confirm this opportunity"
    elif confidence >= 0.70:
        conf_label = "HIGH — Data is fresh and consistent across recent snapshots"
    elif confidence >= 0.50:
        conf_label = "MODERATE — Some latency or inconsistency detected in the data feed"
    elif confidence >= 0.30:
        conf_label = "LOW — Stale data or sudden appearance; treat with caution"
    else:
        conf_label = "VERY LOW — Likely a data artifact; do not act"

    if persistence >= 0.70:
        pers_label = "STABLE — Window likely open for 20+ seconds"
    elif persistence >= 0.50:
        pers_label = "MODERATE — Act within 10-15 seconds"
    elif persistence >= 0.30:
        pers_label = "VOLATILE — Act within 5 seconds or skip"
    else:
        pers_label = "CLOSING — Window almost certainly gone; verify before acting"

    sport_context = {
        "TENNIS": "Tennis odds shift extremely fast during active points. Changeovers and set breaks offer the most stable windows. Live tennis arbs typically last 3-15 seconds.",
        "SOCCER": "Soccer odds are relatively stable between goals. Arbs near half-time or after a red card tend to close faster. Typical window: 10-30 seconds.",
        "BASKETBALL": "Basketball odds move constantly in the final 2 minutes. Early game arbs are more stable. Typical window: 5-20 seconds.",
        "HOCKEY": "Hockey arbs are less common but tend to persist slightly longer than basketball. Power play situations increase volatility.",
    }.get(sport, "Monitor market volatility carefully for this sport.")

    return f"""
================================================================================
PROFESSIONAL ARBITRAGE ANALYSIS ENGINE — FULL REPORT
================================================================================
You are a senior quantitative sports arbitrage analyst with 15 years of 
professional experience at a tier-1 European sportsbook. You have deep expertise 
in pricing inefficiencies, bookmaker behavior, account management, and real-time 
execution of arbitrage strategies. You are advising a client who is new to arbing 
but intelligent and motivated to learn. Your analysis must be thorough, honest, 
precise, and immediately actionable.

This is a LIVE opportunity requiring analysis within seconds. Be direct.
Do not pad your response. Every word must add value.

================================================================================
SECTION A — OPPORTUNITY BRIEF
================================================================================
Event         : {event_name}
Sport         : {sport}
Market Type   : {market_type}
Alert ID      : {alert.get("alert_id", "N/A")}
Detected At   : {timestamp} (Unix ms)

FINANCIAL SUMMARY:
  Total Stake          : ${stake:.2f}
  Arbitrage Margin     : {profit_pct:.4f}%
  Guaranteed Profit    : ${guaranteed_profit:.2f} (regardless of outcome)
  Return on Stake      : {arb_pct:.6f}x
  Priority Score       : {priority:.6f}

SYSTEM SCORES:
  Confidence Score     : {confidence*100:.1f}% — {conf_label}
  Persistence Score    : {persistence*100:.1f}% — {pers_label}

CONSTITUENT BETS:
{bets_block}

SPORT CONTEXT:
  {sport_context}

EVENT SEARCH GUIDANCE:
  {event_search_instruction}

================================================================================
SECTION B — YOUR ANALYSIS TASK
================================================================================
Produce a complete, professional arbitrage analysis report with ALL of the 
following sections. Use the exact section headers shown. Do not skip any section.
Be specific. Use numbers. Explain your reasoning.

---

## SECTION 1: EXECUTIVE VERDICT
State ONE of: STRONG BUY | BUY | CAUTION | SKIP
Then in exactly 3 sentences: what is this opportunity, why is this your verdict, 
and what is the single most important factor driving your decision.

Format:
VERDICT: [YOUR VERDICT]
[3 sentence summary]

---

## SECTION 2: MATHEMATICAL VERIFICATION
Verify the arbitrage mathematics independently. Show your working:
- Recalculate each implied probability from the decimal odds
- Sum the implied probabilities
- Confirm the arbitrage percentage
- Calculate what $1000 would return (scale independently of the given stake)
- State clearly: is this mathematically valid? Are the numbers consistent?
- Flag any anomalies in the odds structure (e.g. one leg suspiciously high)

---

## SECTION 3: CONFIDENCE DEEP DIVE
Analyze the confidence score of {confidence*100:.1f}% in detail:
- What does this score tell us about data quality?
- Is the scrape latency acceptable for live trading?
- Has this opportunity appeared consistently or just once?
- What is the probability this is a genuine market inefficiency vs a data error?
- Give a confidence-adjusted expected value calculation:
  EV = (probability_real × guaranteed_profit) - (probability_fake × stake_at_risk)
  Use your judgment for probability_real based on the confidence score.

---

## SECTION 4: TIMING AND PERSISTENCE ANALYSIS
The persistence score is {persistence*100:.1f}%.
- How many seconds does this realistically give the bettor to act?
- What sport-specific factors affect how fast this closes?
- What market forces will correct this inefficiency?
- Is this a bookmaker pricing lag, a steam move, or a genuine error?
- Optimal execution sequence: which leg to place first and why?
- What is the maximum acceptable delay between placing leg 1 and leg 2?

---

## SECTION 5: STEP-BY-STEP EXECUTION GUIDE
Write precise, numbered instructions a complete beginner can follow RIGHT NOW.
For each leg:
- Exact bookmaker name to open
- Best available search term or fallback navigation instruction to find the event
- Which market to navigate to
- Which outcome button to click
- Exact dollar amount to enter
- What to check before confirming (verify the odds match)
Then: the exact order to confirm bets and why that order matters.
Include a final verification step after all bets are placed.

---

## SECTION 6: RISK REGISTER
List every risk factor for this specific opportunity, rated LOW / MEDIUM / HIGH:
1. Odds Movement Risk — likelihood odds change before you finish placing
2. Bookmaker Rejection Risk — chance one bookmaker refuses the bet
3. Account Limitation Risk — will this bet pattern trigger bookmaker restrictions?
4. Data Accuracy Risk — could the scanner have wrong odds?
5. Liquidity Risk — is the stake size within normal limits for these bookmakers?
6. Execution Risk — how many steps could go wrong in the process?
For each risk: describe it, rate it, and give a specific mitigation strategy.

---

## SECTION 7: ACCOUNT MANAGEMENT INTELLIGENCE
Based on the bookmakers involved in this opportunity:
- Are any of these bookmakers known to be aggressive at limiting arbers?
- What stake size would attract less scrutiny (suggested safe stake)?
- Should the bettor round stakes to avoid looking algorithmic?
- How often should they place non-arb bets on these bookmakers to blend in?
- Any bookmaker-specific warnings or tips for this particular pair?

---

## SECTION 8: COMPARABLE OPPORTUNITY BENCHMARK
Put this opportunity in context:
- Is {profit_pct:.2f}% a good arb margin? (Industry average, typical ranges)
- How does this compare to typical {sport} arb opportunities?
- Is the confidence score typical or unusual for this type of market?
- Would a professional arber act on this? Under what conditions?
- What minimum margin threshold should this bettor use as their personal filter?

---

## SECTION 9: FINAL RECOMMENDATION SCORECARD
Rate this opportunity 1-10 on each dimension:
| Dimension | Score (1-10) | Brief Reason |
|-----------|-------------|--------------|
| Profit Margin Quality | X/10 | ... |
| Data Reliability | X/10 | ... |
| Execution Feasibility | X/10 | ... |
| Account Safety | X/10 | ... |
| Time Pressure Manageability | X/10 | ... |
| Overall Opportunity Score | X/10 | ... |

Then: FINAL ACTION: [ACT NOW / ACT WITH CAUTION / MONITOR ONLY / SKIP]
One sentence explaining the final action recommendation.

================================================================================
ANALYSIS GUIDELINES
================================================================================
- Be brutally honest. If this opportunity is marginal, say so.
- Use exact numbers throughout. Never be vague about amounts.
- If confidence is below 50%, weight your verdict toward CAUTION or SKIP.
- If persistence is below 30%, emphasize the extreme time pressure.
- If profit margin is below 0.8%, note that transaction costs may negate the edge.
- If any bookmaker in the legs is known for limiting arbers, flag this prominently.
- Your job is to PROTECT the bettor from bad trades as much as to identify good ones.
- A SKIP verdict with clear reasoning is more valuable than a reckless BUY.
================================================================================
"""


def _extract_verdict(text: str) -> str:
    verdict_match = re.search(r"^VERDICT:\s*(STRONG BUY|BUY|CAUTION|SKIP)\b", text, re.MULTILINE | re.IGNORECASE)
    if verdict_match:
        return verdict_match.group(1).upper()

    normalized = text.upper()
    if "STRONG BUY" in normalized:
        return "STRONG BUY"
    if "CAUTION" in normalized:
        return "CAUTION"
    if "SKIP" in normalized:
        return "SKIP"
    if "BUY" in normalized:
        return "BUY"
    return "UNKNOWN"


@app.get("/api/stats")
async def stats():
    alerts = await get_recent_alerts(limit=500)
    total_alerts = await get_alert_count()
    if not alerts:
        return {
            "total_alerts": total_alerts,
            "avg_arb_pct": 1.0,
            "avg_confidence": 0,
            "by_sport": {},
        }

    by_sport = {}
    for alert in alerts:
        by_sport[alert["sport"]] = by_sport.get(alert["sport"], 0) + 1

    return {
        "total_alerts": total_alerts,
        "avg_arb_pct": round(
            sum(alert["arbitrage_percentage"] for alert in alerts) / len(alerts),
            4,
        ),
        "avg_confidence": round(
            sum(alert["confidence_score"] for alert in alerts) / len(alerts),
            4,
        ),
        "by_sport": by_sport,
    }


app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")


@app.get("/api/payments/checkout")
async def get_checkout_url(user=Depends(require_user)):
    checkout_url = await create_checkout_url(user.email, user.name)
    if not checkout_url:
        raise HTTPException(status_code=503, detail="Payment service not configured")
    return {"checkout_url": checkout_url}


@app.get("/api/payments/status")
async def get_payment_status(user=Depends(require_user)):
    return {
        "tier": user.tier,
        "subscription_id": user.subscription_id or "",
        "is_pro": user.tier == "pro",
    }


@app.post("/api/webhooks/lemonsqueezy")
async def lemonsqueezy_webhook(request: dict):
    import json as _json
    from fastapi import Request
    # This endpoint is also handled below with raw body access
    raise HTTPException(status_code=405, detail="Use raw body endpoint")


@app.post("/api/webhooks/lemonsqueezy")
async def lemonsqueezy_webhook_raw(request: Request):
    body = await request.body()
    signature = request.headers.get("X-Signature", "")

    if not verify_webhook_signature(body.decode("utf-8"), signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    try:
        payload = _json.loads(body)
        meta = payload.get("meta", {})
        event_name = meta.get("event_name", "")
        data = payload.get("data", {})

        if event_name == "subscription_created":
            success = await handle_subscription_created(data)
        elif event_name == "subscription_updated":
            success = await handle_subscription_updated(data)
        elif event_name == "subscription_cancelled":
            success = await handle_subscription_cancelled(data)
        else:
            logger.info(f"Unhandled webhook event: {event_name}")
            success = True

        return {"received": True, "event": event_name, "processed": success}
    except Exception as e:
        logger.error(f"Error processing webhook: {e}")
        raise HTTPException(status_code=400, detail="Invalid webhook payload")


@app.get("/api/admin/users")
async def admin_get_users(
    limit: int = 100,
    offset: int = 0,
    admin=Depends(require_admin)
):
    """Return all registered users with stats — admin only."""
    from backend.database import get_all_users, get_user_stats
    users = await get_all_users(limit=min(limit, 500), offset=offset)
    stats = await get_user_stats()
    return {
        "users": users,
        "stats": stats,
        "count": len(users)
    }


@app.get("/api/telegram/status")
async def telegram_status(admin=Depends(require_admin)):
    return {
        "configured": bool(cfg.TELEGRAM_BOT_TOKEN and cfg.TELEGRAM_CHAT_ID),
        "bot_token_configured": bool(cfg.TELEGRAM_BOT_TOKEN),
        "chat_id": cfg.TELEGRAM_CHAT_ID,
        "min_tier": (cfg.TELEGRAM_MIN_TIER or "A").upper(),
    }


@app.post("/api/telegram/test")
async def telegram_test(admin=Depends(require_admin)):
    return await send_telegram_test_message()


@app.patch("/api/admin/users/{user_id}/tier")
async def admin_update_user_tier(
    user_id: int,
    payload: dict,
    admin=Depends(require_admin)
):
    """Manually upgrade or downgrade any user's tier — admin only."""
    new_tier = payload.get("tier", "free")
    if new_tier not in ("free", "pro"):
        raise HTTPException(status_code=400, detail="Invalid tier. Use 'free' or 'pro'")

    from backend.database import AsyncSessionLocal, UserRecord
    from sqlalchemy import select as sa_select

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            sa_select(UserRecord).where(UserRecord.id == user_id)
        )
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if user.tier == "admin":
            raise HTTPException(status_code=400, detail="Cannot change admin tier")
        old_tier = user.tier
        user.tier = new_tier
        await session.commit()
        logger.info(
            f"Admin {admin.email} changed user {user.email} "
            f"tier: {old_tier} -> {new_tier}"
        )
        return {
            "success": True,
            "user_id": user_id,
            "email": user.email,
            "old_tier": old_tier,
            "new_tier": new_tier
        }


@app.get("/api/admin/system")
async def admin_system_stats(admin=Depends(require_admin)):
    """Return full system statistics — admin only."""
    from backend.database import get_user_stats, get_recent_alerts
    user_stats = await get_user_stats()
    recent_alerts = await get_recent_alerts(limit=500)
    by_sport = {}
    total_margin = 0
    for a in recent_alerts:
        sport = a.get("sport", "unknown")
        by_sport[sport] = by_sport.get(sport, 0) + 1
        total_margin += a.get("arbitrage_percentage", 1.0) - 1.0
    avg_profit = round(total_margin / len(recent_alerts) * 100, 3) if recent_alerts else 0
    return {
        "user_stats": user_stats,
        "alert_stats": {
            "total_alerts": len(recent_alerts),
            "by_sport": by_sport,
            "avg_profit_pct": avg_profit,
        }
    }






