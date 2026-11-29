"""
weather.py
AlphaPoint Sports — kickoff forecasts for outdoor football games
Dylan Kelly

National Weather Service (api.weather.gov; US government data, free and fine for commercial use; switched from
Open-Meteo on 2026-11-29, whose free API is non-commercial only). Each stadium's forecast grid is looked up once
(/points), then its gridpoint forecast gives hourly temperature, wind, gusts and chance of precipitation, and each game
takes the hour of its kickoff. Forecasts reach about 7 days out; finished games, indoor stadiums and games outside the
US get no forecast.

What gets highlighted (context for the bettor, not a signal): wind of WIND_FLAG+ mph,
a WET_FLAG%+ chance of rain or snow, or temperatures at or below COLD_FLAG°F.
"""

import requests
import pandas as pd

import dashboard_theme as theme

NWS        = 'https://api.weather.gov'
NWS_HEADERS = {'User-Agent': 'AlphaPointSports-weather/1.0', 'Accept': 'application/geo+json'}
WIND_FLAG  = 15     # mph
WET_FLAG   = 50     # % chance of precipitation
COLD_FLAG  = 32     # °F
SNOW_MIX_MAX = 38   # °F; between freezing and this, precipitation is labeled rain/snow

# NFL home stadiums: (latitude, longitude, roof). Shared stadiums appear under both teams.
NFL_STADIUMS = {
    'ARI': (33.5276, -112.2626, 'retractable'), 'ATL': (33.7554, -84.4008, 'retractable'),
    'BAL': (39.2780, -76.6227, 'outdoor'),      'BUF': (42.7738, -78.7870, 'outdoor'),
    'CAR': (35.2258, -80.8528, 'outdoor'),      'CHI': (41.8623, -87.6167, 'outdoor'),
    'CIN': (39.0954, -84.5160, 'outdoor'),      'CLE': (41.5061, -81.6995, 'outdoor'),
    'DAL': (32.7473, -97.0945, 'retractable'),  'DEN': (39.7439, -105.0201, 'outdoor'),
    'DET': (42.3400, -83.0456, 'dome'),         'GB':  (44.5013, -88.0622, 'outdoor'),
    'HOU': (29.6847, -95.4107, 'retractable'),  'IND': (39.7601, -86.1639, 'retractable'),
    'JAX': (30.3239, -81.6373, 'outdoor'),      'KC':  (39.0489, -94.4839, 'outdoor'),
    'LV':  (36.0909, -115.1833, 'dome'),        'LA':  (33.9535, -118.3392, 'dome'),
    'LAC': (33.9535, -118.3392, 'dome'),        'MIA': (25.9580, -80.2389, 'outdoor'),
    'MIN': (44.9737, -93.2577, 'dome'),         'NE':  (42.0909, -71.2643, 'outdoor'),
    'NO':  (29.9511, -90.0812, 'dome'),         'NYG': (40.8135, -74.0745, 'outdoor'),
    'NYJ': (40.8135, -74.0745, 'outdoor'),      'PHI': (39.9008, -75.1675, 'outdoor'),
    'PIT': (40.4468, -80.0158, 'outdoor'),      'SF':  (37.4030, -121.9700, 'outdoor'),
    'SEA': (47.5952, -122.3316, 'outdoor'),     'TB':  (27.9759, -82.5033, 'outdoor'),
    'TEN': (36.1665, -86.7713, 'outdoor'),      'WAS': (38.9078, -76.8645, 'outdoor'),
}


def _nws_get(url):
    r = requests.get(url, headers=NWS_HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def _at(series, t):
    """Value of an NWS gridpoint series ({'values': [{'validTime': 'start/PTnH', 'value': v}]}) at time t (UTC)."""
    for v in (series or {}).get('values') or []:
        start, _, dur = v.get('validTime', '').partition('/')
        try:
            t0 = pd.Timestamp(start).tz_convert('UTC')
            if t0 <= t < t0 + pd.Timedelta(dur):
                return v.get('value')
        except (ValueError, TypeError):
            continue
    return None


def _grid(lat, lon):
    """The gridpoint forecast for one location, or None (outside the US, or the service is down)."""
    try:
        url = _nws_get(f'{NWS}/points/{lat:.4f},{lon:.4f}')['properties']['forecastGridData']
        return _nws_get(url)['properties']
    except Exception:
        return None


def forecasts(games):
    """
    games: [(key, latitude, longitude, kickoff)] for outdoor or retractable-roof games (kickoff tz-aware or ET).
    Returns {key: dict(temp, wind, gust, wet)} for kickoffs inside the forecast window.
    """
    from concurrent.futures import ThreadPoolExecutor
    now = pd.Timestamp.now(tz='UTC')
    want = []
    for key, lat, lon, kick in games:
        if kick is None or pd.isna(kick):
            continue
        t = pd.Timestamp(kick)
        t = (t.tz_localize('America/New_York') if t.tzinfo is None else t).tz_convert('UTC')
        if now - pd.Timedelta(hours=1) < t < now + pd.Timedelta(days=8):
            want.append((key, round(lat, 4), round(lon, 4), t.floor('h')))
    if not want:
        return {}
    spots = sorted({(w[1], w[2]) for w in want})
    with ThreadPoolExecutor(max_workers=6) as pool:
        grids = dict(zip(spots, pool.map(lambda ll: _grid(*ll), spots)))
    if not any(grids.values()):
        print('  ! Weather unavailable (National Weather Service)')
        return {}
    out = {}
    for key, lat, lon, t in want:
        g = grids.get((lat, lon))
        if not g:
            continue
        c, kmh, gust_kmh, wet = (_at(g.get(n), t) for n in
                                 ('temperature', 'windSpeed', 'windGust', 'probabilityOfPrecipitation'))
        if c is None and kmh is None and wet is None:
            continue                                  # kickoff is past the end of the forecast
        out[key] = {'temp': None if c is None else c * 9 / 5 + 32,
                    'wind': None if kmh is None else kmh / 1.609344,
                    'gust': None if gust_kmh is None else gust_kmh / 1.609344,
                    'wet': None if wet is None else int(round(wet))}
    return out


def weather_row(fc, roof='outdoor'):
    """The Weather line for a game card. fc = one forecasts() entry or None; roof: outdoor / dome / retractable."""
    if roof == 'dome':
        return f'<div class="lmove">{theme.k("Weather")}Indoors</div>'
    if not fc:
        return ''
    bits = []
    if fc['temp'] is not None:
        t = round(fc['temp'])
        bits.append(f'<b class="neg">{t}°F</b>' if t <= COLD_FLAG else f'{t}°F')
    if fc['wind'] is not None:
        w = round(fc['wind'])
        gust = f', gusts {round(fc["gust"])}' if fc['gust'] and fc['gust'] >= fc['wind'] + 8 else ''
        bits.append(f'<b class="neg">wind {w} mph{gust}</b>' if w >= WIND_FLAG else f'wind {w} mph{gust}')
    if fc['wet'] is not None:
        # What falls depends on the temperature: snow at or below freezing, a mix just above, rain otherwise
        t = fc['temp']
        kind = 'rain' if t is None or t > SNOW_MIX_MAX else 'snow' if t <= COLD_FLAG else 'rain/snow'
        bits.append(f'<b class="neg">{fc["wet"]}% {kind}</b>' if fc['wet'] >= WET_FLAG else f'{fc["wet"]}% {kind}')
    roof_note = ' · retractable roof' if roof == 'retractable' else ''
    return f'<div class="lmove">{theme.k("Weather")}{" · ".join(bits)}{roof_note}</div>' if bits else ''
