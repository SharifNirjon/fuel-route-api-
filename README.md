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
python manage.py runserver
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

The server runs at http://127.0.0.1:8000/.

## Environment variables

| Variable            | Purpose                       | Default (development only)  |
|---------------------|-------------------------------|-----------------------------|
| `DJANGO_SECRET_KEY` | Django secret key             | an insecure dev-only key    |
| `DJANGO_DEBUG`      | Debug mode (`True` / `False`) | `True`                      |

## Data

Put the fuel price CSV in the `data/` folder.
