# KisanIQ

**Should I sell my crop today, or wait, and at which mandi?**

KisanIQ helps Indian farmers answer that question. It reads mandi prices and weather,
forecasts a likely price *range* for the next 7 to 14 days, and turns it into plain
advice: SELL, WAIT or HOLD. It is an early-stage project, starting with Madhya Pradesh.
Its forecasts are estimates, not guarantees.

## What is inside

| Folder | What it does |
|---|---|
| `app/modules/sync` | Collects mandi prices from AGMARKNET through data.gov.in |
| `app/modules/forecast` | Checks data quality, trains the models, predicts price ranges |
| `app/modules/advisory` | Turns a forecast into advice. The AI only words it, it never decides |
| `app/modules/public` | The farmer website |
| `app/modules/partner`, `admin` | Pages for mandi owners and buyers, and the admin dashboard |
| `app/modules/weather`, `soil`, `cropcal`, `schemes`, ... | Smaller farmer tools |
| `migrations` | Database changes (Alembic) |

Built with FastAPI, SQLAlchemy, XGBoost and Prophet.

## Run it on your computer

You need Python 3.12.

```bash
git clone https://github.com/abhaysharma9575663200/kisaniq.git
cd kisaniq
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Linux or macOS
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000. No keys are needed: it starts with an empty SQLite
database, so the price pages stay empty until you collect data:

```bash
python -m app.modules.sync.ingest 14
```

This uses the public sample key of data.gov.in, which allows few requests, and that
service is sometimes slow or down; the command retries by itself. For regular
use, get your own free key there. Copy `.env.example` to `.env` and put your keys in it.
Never commit `.env`.

To put it on a server, see [DEPLOY.md](DEPLOY.md).

## Contribute

Everyone is welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

[AGPL-3.0](LICENSE). You may use, change and share KisanIQ. If you run a changed version
as a service, you must offer its source code to the people who use it.
