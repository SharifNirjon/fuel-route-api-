# Fuel Route API

A Django REST API that takes a start and finish location in the USA and returns a driving route, cost-effective fuel stops along the way, and the total fuel cost.

## Requirements

- Python 3.12 or newer

## Setup

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_stations
python manage.py runserver
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py load_stations
python manage.py runserver
```

`load_stations` imports the fuel stations and US places from `data/` (a few seconds). Without it, every city returns 404.

The server runs at http://127.0.0.1:8000/. Try a trip on macOS / Linux:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/route/ -H "Content-Type: application/json" -d '{"start": "Dallas, TX", "finish": "Houston, TX"}'
```

or on Windows (PowerShell):

```powershell
$body = @{ start = "Dallas, TX"; finish = "Houston, TX" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/route/ -ContentType "application/json" -Body $body
```

Or open http://127.0.0.1:8000/api/v1/route/?start=Dallas,%20TX&finish=Houston,%20TX in a browser.

## Environment variables

| Variable            | Purpose                       | Default (development only)  |
|---------------------|-------------------------------|-----------------------------|
| `DJANGO_SECRET_KEY` | Django secret key             | an insecure dev-only key    |
| `DJANGO_DEBUG`      | Debug mode (`True` / `False`) | `True`                      |

## Data

Both input files are included in `data/`:

- `fuel-prices-for-be-assessment.csv`: the fuel stations and their prices.
- `2026_Gaz_place_national.txt`: the US Census Gazetteer list of places, used to give each station and each city its coordinates.

Running `python manage.py load_stations` again is safe: it updates the same rows instead of adding duplicates.
