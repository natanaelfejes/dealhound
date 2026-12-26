"""Units of currency per 1 EUR, from the ECB daily file, cached for the day."""
import datetime as dt
import json
import re

from .http import Http

URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"


def parse(xml):
    day = re.search(r"time='([\d-]+)'", xml)
    rates = {c: float(v) for c, v in re.findall(r"currency='([A-Z]{3})' rate='([\d.]+)'", xml)}
    if not day or not rates:
        raise ValueError("ECB: unknown format")
    return {"date": day[1], "rates": rates}


class Rates(dict):
    def __missing__(self, currency):
        raise RuntimeError(f"no exchange rate for {currency}; set fx: in hunt.yaml")


def rates(home, override=None):
    cache, today = home / ".fx.json", dt.date.today().isoformat()
    data = json.loads(cache.read_text(encoding="utf8")) if cache.exists() else None
    if not data or data.get("fetched") != today:
        try:
            data = parse(Http(["www.ecb.europa.eu"], delay=(0, 0)).get(URL).text) | {"fetched": today}
            cache.write_text(json.dumps(data), encoding="utf8")
        except Exception as e:
            print("! ECB rates unavailable, using " + (data["date"] if data else f"only fx: from hunt.yaml ({type(e).__name__})"))
            data = data or {"rates": {}}
    return Rates({"EUR": 1.0} | data["rates"] | {k: float(v) for k, v in (override or {}).items()})
