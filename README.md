# MeteoRomania for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

A custom [Home Assistant](https://www.home-assistant.io/) integration that monitors official weather alerts from [Administrația Națională de Meteorologie (ANM)](https://www.meteoromania.ro/) - colour-coded warnings, affected phenomena, validity intervals, and alert maps, all at a glance.

## Features

### Binary sensor

A binary sensor entity (`binary_sensor.meteoromania`) turns **on** whenever ANM has published one or more active weather alerts and **off** when the sky is clear.

The entity exposes **detailed attributes** for every active alert:

| Attribute | Description |
|---|---|
| `has_alerts` | Whether any alerts are currently active |
| `alert_count` | Total number of active alerts |
| `alert N -> type` | Alert type - `INFORMARE METEOROLOGICĂ`, `ATENȚIONARE METEOROLOGICĂ`, `AVERTIZARE NOWCASTING` or `ATENȚIONARE NOWCASTING` |
| `alert N -> color_code` | Alert severity - the most severe of its warnings (`GALBEN`, `PORTOCALIU`, `ROSU`, or `NECUNOSCUT`) |
| `alert N -> interval` | Validity interval (present on `INFORMARE` alerts) |
| `alert N -> title` | Headline of the alert (`INFORMARE` alerts only; omitted when ANM just says "conform textului") |
| `alert N -> phenomena` | Full text of the *informare* (`INFORMARE` alerts only) |
| `alert N -> warning M -> color_code` | Severity of the individual warning |
| `alert N -> warning M -> interval` | Validity interval of the warning |
| `alert N -> warning M -> title` | Headline phenomena for each warning inside the alert |
| `alert N -> warning M -> phenomena` | Full description of weather phenomena (optional) |
| `alert N -> warning M -> url` | Map URL of the parent alert, repeated so every warning can show one |
| `alert N -> url` | HA-served, signed URL of the alert map, generated locally (see [Warning maps](#warning-maps)) |
| `local_alerts` | List of per-warning dicts with `icon`, `text`, `color`, `r`, `g`, `b` (only when a county is configured) |
| `local_summary` | Concise, region-filtered summary string (only when a county is configured) |
| `last_updated` | ISO timestamp of the most recent successful poll |

Example attribute structure:
```
alert 1:
  type: INFORMARE METEOROLOGICĂ
  color_code: PORTOCALIU
  interval: 22 februarie, ora 10:00 - 23 februarie, ora 06:00
  title: Ninsori și intensificări ale vântului
  warning 1:
    color_code: PORTOCALIU
    interval: 22 februarie, ora 10:00 - 23 februarie, ora 06:00
    title: ninsori viscolite, strat de zăpadă
    phenomena: Se vor semnala ninsori abundente...
    url: /api/meteoromania/map/8f14e45fceea167a?authSig=...
  url: /api/meteoromania/map/8f14e45fceea167a?authSig=...
```

> ANM's authoritative per-county (`<judet>`) and per-relief (`<zona>`) severity
> codes are parsed from the same feed and drive both the county filter and the
> map colouring, but they are used internally and are not published as
> attributes.

> Plain warnings (without a national *informare*) come through as
> `type: ATENȚIONARE METEOROLOGICĂ` and omit the alert-level `interval`/`title`.
> Always use `.get()` in templates for optional keys (`interval`, `title`,
> `phenomena`, `url`) - a missing-key subscript makes a Markdown card render blank.

> ANM also publishes a standalone *informare*: free text with no colour code, no
> county codes and no warnings. It comes through with `color_code: NECUNOSCUT`,
> its text in `phenomena` and a grey map, as on ANM's site.

> Short-term *nowcasting* messages (valid for about two hours) come from a second
> ANM feed and follow the general alerts, each as an alert with one warning: the
> phenomenon in `title`, the affected area in `phenomena`. They have no `url`, as
> that feed carries no map data.

The general alerts are polled every **60 minutes**, the nowcasting ones every
**10 minutes**. If one feed fails, the alerts of the other are still shown.

### Warning maps

Each alert exposes a `url` pointing to its colour-coded map of Romania. These
maps are **generated locally** - the integration ships the country outline
(counties + mountains) as a small template and recolours it from the
authoritative `county_codes` / `zone_codes` in the same XML feed it already
fetches. Nothing downloads ANM's multi-megabyte map per dashboard render.

The maps are served by Home Assistant itself at `/api/meteoromania/map/<id>` and
the `url` is **signed** (short-lived token), so a plain dashboard `<img>` can
load it while the endpoint stays authenticated. Drop `url` into a Markdown or
Picture card as-is.

Responses are **gzip-compressed** (~4.7 MB SVG → ~120 KB on the wire), rendered
once and cached per colouring, and browser-cacheable. The `<id>` in the URL is a
hash of the colouring it renders, not the alert's position in the feed, so the
image behind a given URL never changes - a cached map cannot end up beside
another alert's text when ANM reorders its messages. An unchanged colouring
keeps the same signed URL across polls, so browsers keep their cache. If you
would rather keep the verbose alert attributes out of long-term history
entirely, exclude the entity in your `recorder:` config.

## Installation

### HACS (recommended)

1. Open HACS in your Home Assistant instance.
2. Go to **Integrations** -> **⋮** -> **Custom repositories**.
3. Add `https://github.com/leonardpitzu/homeassistant_meteoromania` as an **Integration**.
4. Search for **MeteoRomania** and install it.
5. Restart Home Assistant.

### Manual

1. Copy the `custom_components/meteoromania` folder into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings** -> **Devices & Services** -> **Add Integration**.
2. Search for **MeteoRomania**.
3. On the setup form, *(optionally)* pick your **county** to enable the `local_alerts` / `local_summary` attributes - leave it on *None (show all)* for nationwide coverage. No credentials are needed (ANM data is public).

Only a single instance of the integration is allowed.

You can change the county at any time via **Settings** -> **Devices & Services** -> **MeteoRomania** -> **Configure**.

### Local alerts

When a county is configured, the sensor gains two extra attributes:

#### `local_alerts` (list)

A list of all per-warning dictionaries relevant to your county, sorted by severity (red -> orange -> yellow), each containing:

| Key | Description |
|---|---|
| `icon` | `alert_yellow`, `alert_orange`, or `alert_red` |
| `text` | Compact summary: phenomena + wind speed (if any) + interval |
| `color` | Severity name (`GALBEN`, `PORTOCALIU`, `ROSU`, or `NECUNOSCUT` for an uncoloured *informare*) |
| `r`, `g`, `b` | RGB values for the severity colour |

Example:
```json
[
  {"icon": "alert_yellow", "text": "Strong wind, Snow 40-45km/h 22/4 10h-24/4 10h", "color": "GALBEN", "r": 255, "g": 200, "b": 0},
  {"icon": "alert_orange", "text": "Strong wind 70-90km/h 23/4 12h-20h", "color": "PORTOCALIU", "r": 255, "g": 120, "b": 0}
]
```

This is ideal for driving per-warning screens on ESPHome pixel displays (Awtrix-style), where each item maps to one `icon_screen` call. The companion automation drops yellow alerts when orange or red are present, keeping the display focused on the most important warnings.

A standalone *informare* has no county codes, so it is matched by the regions its text names, sentence by sentence, and the summary uses only the sentences about your region. If the text names no known region, it is shown for every county. The match is per region: "nordul Moldovei" counts for all of Moldova.

A nowcasting message counts for a county when its area text names that county, even if only part of it (such as the mountains) is affected.

#### `local_summary` (string)

A compact multi-line string derived from `local_alerts`, one line per warning with a colour emoji prefix:

```
🟡 Strong wind, Snow 40-45km/h 22/4 10h-24/4 10h
🟠 Strong wind 70-90km/h 23/4 12h-20h
```

Use it in templates:

```yaml
{{ state_attr('binary_sensor.meteoromania', 'local_summary') }}
```

## Dashboard

The following [Markdown card](https://www.home-assistant.io/dashboards/markdown/) renders every active alert and its warnings - colour-coded headers, validity intervals, phenomena descriptions, and one SVG map per alert, after its last warning, as on ANM's page. When there are no alerts it shows a single tidy line:

```yaml
type: markdown
title: Weather Alerts
content: |
  {% set eid = 'binary_sensor.meteoromania' %}
  {% if is_state(eid, 'on') %}
  {% for i in range(1, (state_attr(eid, 'alert_count') | int(0)) + 1) %}
  {% set a = state_attr(eid, 'alert ' ~ i) %}
  {% if a %}
  ### ⚠️ Alert {{ i }} - {{ a.get('type', '') }}
  {% if a.get('color_code', 'NECUNOSCUT') != 'NECUNOSCUT' %}**Cod:** {{ a.get('color_code') }}{% endif %}
  {% if a.get('interval') %}**Interval:** {{ a.get('interval') }}{% endif %}
  {% if a.get('title') %}
  _{{ a.get('title') }}_
  {% endif %}
  {% if a.get('phenomena') %}

  {{ a.get('phenomena') }}
  {% endif %}
  {% set wcount = a.keys() | select('match', '^warning ') | list | count %}
  {% for j in range(1, wcount + 1) %}
  {% set w = a.get('warning ' ~ j) %}
  {% if w %}
  {% set c = (w.get('color_code', '')) | upper %}
  {% set icon = '🟡' if c == 'GALBEN' else '🟠' if c == 'PORTOCALIU' else '🔴' if c == 'ROSU' else '⚪' %}
  #### {{ icon }} Warning {{ j }} - {{ w.get('title', '') }}
  {% if w.get('interval') %}**Interval:** {{ w.get('interval') }}{% endif %}
  {% if w.get('phenomena') %}
  {{ w.get('phenomena') }}
  {% endif %}
  {% endif %}
  {% endfor %}
  {% if a.get('url') %}
  ![Alert {{ i }} map]({{ a.get('url') }})
  {% endif %}
  {% endif %}
  {% endfor %}
  {% else %}
  ✅ No current meteo alerts.
  {% endif %}
```

Put it on its own view and add a **conditional badge** to your main view that only shows up (and links to the alerts view) when something is active:

```yaml
type: entity
entity: binary_sensor.meteoromania
name: Weather Alerts
show_name: true
show_state: false
show_icon: true
visibility:
  - condition: state
    entity: binary_sensor.meteoromania
    state: "on"
tap_action:
  action: navigate
  navigation_path: /lovelace-weather/weather-alert
```

### Other ideas

- Drive an **automation** (e.g. a mobile notification) off the binary sensor's `off` -> `on` transition.
- Feed `local_summary` into a compact text/Markdown card, or `local_alerts` into per-warning screens on an ESPHome pixel display.
- Display a single `url` map directly with a [Picture card](https://www.home-assistant.io/dashboards/picture/).

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
