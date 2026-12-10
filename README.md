# Fuel Route API

A Django API that takes a start and finish city in the USA and returns the driving route, where to buy fuel, and the total fuel cost.

## Setup

Requires Python 3.12 or newer.

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_stations
```

Windows PowerShell:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py load_stations
```

Both data files are already in the repository: the fuel prices at `data/fuel-prices-for-be-assessment.csv` and the US Census places list at `data/2026_Gaz_place_national.txt`. `load_stations` reads them from there, or from other paths given with `--stations` and `--places`. Running it again updates the same rows.

A real run loaded 6,626 stations from 8,151 rows. It dropped 620 non-US rows, and 399 stations could not be matched to a Census place, so they have no coordinates and are never used.

`DJANGO_SECRET_KEY` and `DJANGO_DEBUG` default to development values; set both before deploying.

## Run and use

```bash
python manage.py runserver
```

Send a POST to `http://127.0.0.1:8000/api/v1/route/` with a JSON body, or a GET with the same fields as query parameters: `/api/v1/route/?start=Chicago,%20IL&finish=Denver,%20CO`.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/route/ -H "Content-Type: application/json" -d '{"start": "Chicago, IL", "finish": "Denver, CO"}'
```

```powershell
$body = @{ start = "Chicago, IL"; finish = "Denver, CO" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/route/ -ContentType "application/json" -Body $body
```

Response, cut to two of the seven fuel stops and two of the 2,000 route points:

```json
{
  "distance_miles": 1002.7,
  "total_gallons": "100.27",
  "total_fuel_cost_usd": "291.96",
  "fuel_stops": [
    {"name": "Gulf", "address": "SR-83", "city": "Bensenville", "state": "IL",
     "lat": 41.958011, "lon": -87.943825, "mile_marker": 0.0,
     "price_per_gallon": "3.079", "gallons": "20.02", "cost_usd": "61.65"},
    {"name": "ONE9 #496", "address": "I-80, EXIT 265", "city": "Atalissa", "state": "IA",
     "lat": 41.571687, "lon": -91.166454, "mile_marker": 200.2,
     "price_per_gallon": "3.016", "gallons": "0.17", "cost_usd": "0.52"},
    ...
  ],
  "route_geojson": {"type": "LineString", "coordinates": [[-87.684885, 41.837052], [-87.684649, 41.835525], ...]},
  "map_url": "http://127.0.0.1:8000/map/4c842dddd8d37c57/",
  "meta": {"routing_calls": 1, "cached": false, "elapsed_ms": 2288.1}
}
```

| Field | Meaning |
|---|---|
| `distance_miles` | Driving distance from the routing service. |
| `total_gallons` | Fuel used for the whole trip at 10 mpg. |
| `total_fuel_cost_usd` | Sum of every stop's cost. |
| `fuel_stops` | Stops in travel order: station, location, mile along the route, price, gallons bought, cost. |
| `route_geojson` | The route as a GeoJSON LineString of `[longitude, latitude]` pairs, at most 2,000 points. |
| `map_url` | A page that draws the route and the numbered stops on an OpenStreetMap map. |
| `meta` | About this request only: routing calls made, whether the cache answered, time taken. |

Money is returned as strings so no precision is lost. Errors come back as `{"error": {"code": ..., "message": ...}}` with a matching HTTP status.

## How it works

1. Look up both cities in the places table loaded from the Census list; no geocoding service is called.
2. Make one request to the OSRM routing server for the driving route and its distance.
3. Find every station within 10 miles of the route and give it a mile marker along the route.
4. Plan fuel greedily: at each stop, if a cheaper station is within 500 miles, buy just enough to reach the nearest one; otherwise buy just enough to reach the finish if it is in range, or fill up and go to the cheapest station in range.
5. Cache the plan for an hour, keyed on the normalized city names, so repeat requests and the map page make no routing call.

The plan is cost-minimal because every gallon is bought at the cheapest station that can still deliver it, so moving any purchase elsewhere costs the same or more. A test checks this against a separate dynamic-programming solver on 300 random routes, which must agree on the cost, or on "no plan possible", every time.

## Assumptions

- The vehicle has a 500-mile range and gets 10 miles per gallon, as the task states.
- The tank starts empty, and the first fill is priced at the cheapest station within 50 miles of the start, ignoring the detour, because the task gives no starting fuel.
- The vehicle may arrive at the finish empty, because fuel left over is paid for but not used.
- A station within 10 miles of the route counts as on the route, because a short exit is a normal part of a trip.
- Stations are placed at their city's coordinates from the Census places list, because the CSV has addresses but no coordinates.
- Duplicate rows for one station use the median price, so one odd row does not set the price.
- Canadian stations are dropped, because the task covers routes in the USA.
- Input must be "City, ST", which makes the lookup exact without a geocoding service.
- Routes are car routes from the public OSRM server, which needs no API key.

## Performance

Median of three rounds; each round started a fresh server and made one warm-up request first.

| Trip | Cache | Routing calls | elapsed_ms |
|---|---|---|---|
| Dallas, TX to Houston, TX | uncached | 1 | 718 |
| Dallas, TX to Houston, TX | cached | 0 | 2.4 |
| New York, NY to Los Angeles, CA | uncached | 1 | 1847 |
| New York, NY to Los Angeles, CA | cached | 0 | 1.7 |

The routing request dominates the uncached time: timed alone, it took a median of 589 ms and 1535 ms for the two trips. These measurements are from my machine and vary with the network.

## Tests

```bash
python manage.py test
```

The 58 tests cover the data import, place lookup, the routing client, the station search, the fuel optimizer, the API and the map page. They never use the network: the routing call is always replaced with a fake.

The Postman collection is `postman/fuel-route.postman_collection.json`. In Postman, choose Import and select the file. It holds eight requests against `http://127.0.0.1:8000`, including error cases and a cached repeat.

## Limitations and next steps

- Stations are located at city level, so a stop's position can be several miles off. Next: geocode each station's address once, at import time.
- The detour from the route to a station is not counted. Next: add that distance to the miles driven.
- There is no fuel reserve, so the plan may reach a station with an empty tank. Next: make a minimum reserve a parameter of the optimizer.
- Long trips get many small stops, because a little fuel at a cheaper station always saves money on paper: New York to Los Angeles has 17 stops. Next: add a fixed cost per stop to the optimizer.
- The public OSRM server allows about one request per second and gives no uptime guarantee. Next: run my own OSRM server and set `OSRM_BASE_URL`.
- The cache is in memory and per process, so map links expire after an hour or when the server restarts. Next: use a shared cache such as Redis.
- Routes are for cars, not trucks, so truck restrictions are ignored. Next: use a truck routing profile.

## Project layout

```
config/settings.py              settings: OSRM, cache, DRF
data/                           fuel CSV and Census places file
routing/models.py               Place and Station tables
routing/management/commands/
  load_stations.py              import command
routing/services/
  importing.py                  cleaning, merging and locating stations
  places.py                     "City, ST" parsing and lookup
  routing_client.py             OSRM request and response parsing
  stations.py                   stations near the route, with mile markers
  optimizer.py                  greedy fuel plan
  trip_planner.py               runs the steps and builds the response
routing/views.py                API endpoint and map page
routing/templates/routing/      map page templates
routing/tests/                  tests
postman/                        Postman collection
```
