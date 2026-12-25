#!/usr/bin/env python3
"""Generatore statico prezzi GPL / Metano / HVO da open data MIMIT (IODL 2.0).

Uso:
  python3 build.py              # scarica dati freschi (fallback: cache) e genera site/
  python3 build.py --no-download
  BASE_URL=https://nome.pages.dev python3 build.py

Solo libreria standard. Pensato per cron giornaliero o GitHub Actions:
se il download fallisce usa gli ultimi CSV validi in data/ e lo segnala.
"""
import csv, html, json, os, re, shutil, statistics, sys, unicodedata, urllib.request
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SITE = ROOT / "site"
BASE_URL = os.environ.get("BASE_URL", "https://prezzi-gas.pages.dev").rstrip("/")
SITE_NAME = os.environ.get("SITE_NAME", "Prezzi Gas Oggi")

SOURCES = {
    "anagrafica_impianti_attivi.csv":
        "https://www.mimit.gov.it/images/exportCSV/anagrafica_impianti_attivi.csv",
    "prezzo_alle_8.csv":
        "https://www.mimit.gov.it/images/exportCSV/prezzo_alle_8.csv",
}

FUELS = {
    "gpl":    {"label": "GPL",    "unit": "€/litro", "band": (0.40, 1.60),
               "match": lambda n: n == "GPL"},
    "metano": {"label": "Metano", "unit": "€/kg",    "band": (0.80, 4.00),
               "match": lambda n: n in ("Metano", "L-GNC")},
    "hvo":    {"label": "HVO",    "unit": "€/litro", "band": (1.50, 3.20),
               "match": lambda n: "HVO" in n.upper()},
}
MAX_AGE_DAYS = 14          # prezzi comunicati oltre: esclusi
AD_PLACEHOLDER = """<!-- Adsterra Native Banner pulito, approvato da Matteo il 25/12/2026.
     Nessun popunder, social bar o formato invasivo. -->
<div class="ad" data-ad-slot="adsterra-native">
<script async fetchpriority="high" data-cfasync="false" src="https://bauval.org/21/ce7274a5ecf576a746cd51091e17f4b7"></script>
<div id="container-ce7274a5ecf576a746cd51091e17f4b7"></div>
</div>"""

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
color:#14201a;background:#f6f8f6;line-height:1.45}
header{background:#0b6e3f;color:#fff;padding:14px 16px}header a{color:#fff;text-decoration:none;font-weight:700;font-size:20px}
nav a{color:#dff3e6;margin-right:14px;font-size:15px}
main{max-width:860px;margin:0 auto;padding:16px}
h1{font-size:26px;line-height:1.2}h2{font-size:20px;margin-top:28px}
.card{background:#fff;border:1px solid #dfe7df;border-radius:12px;padding:14px;margin:12px 0}
.big{font-size:34px;font-weight:800;color:#0b6e3f}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden}
th,td{padding:10px;text-align:left;border-bottom:1px solid #e6ece6;font-size:15px}
th{background:#e9f4ec}.price{font-weight:800;color:#0b6e3f;white-space:nowrap}
small{color:#5a6b5f}.ad{border:1px dashed #b9c9bc;color:#8aa08f;text-align:center;
padding:22px;margin:18px 0;border-radius:12px;background:#fbfdfb}
input,select{width:100%;padding:11px;border:1px solid #c8d6ca;border-radius:10px;font-size:16px;margin:4px 0 12px}
label{font-size:14px;font-weight:600}.result{font-size:18px;font-weight:700;margin-top:8px}
ul.cols{columns:2;padding-left:18px}footer{max-width:860px;margin:0 auto;padding:16px;color:#5a6b5f;font-size:13px}
a{color:#0b6e3f}.crumb{font-size:14px;color:#5a6b5f}
@media(max-width:560px){ul.cols{columns:1}th:nth-child(3),td:nth-child(3){display:none}}
"""

CALC_JS = """
function calcDeviazione(el){
  const f=el.closest('.calc');
  const km=parseFloat(f.querySelector('[name=km]').value)||0;
  const consumo=parseFloat(f.querySelector('[name=consumo]').value)||0; // litri o kg per 100 km
  const litri=parseFloat(f.querySelector('[name=litri]').value)||0;
  const caro=parseFloat(f.querySelector('[name=caro]').value)||0;
  const economico=parseFloat(f.querySelector('[name=economico]').value)||0;
  const risparmio=(caro-economico)*litri;
  const costoDeviazione=km*consumo/100*economico;
  const netto=risparmio-costoDeviazione;
  const out=f.querySelector('.result');
  if(litri<=0||caro<=0||economico<=0){out.textContent='Inserisci litri e prezzi.';return;}
  out.textContent=(netto>0?'Conviene: risparmi circa € ':'Non conviene: perdi circa € ')
    +Math.abs(netto).toFixed(2)+' (risparmio pieno € '+risparmio.toFixed(2)
    +' − costo deviazione € '+costoDeviazione.toFixed(2)+').';
}
document.querySelectorAll('.calc input').forEach(i=>i.addEventListener('input',e=>calcDeviazione(e.target)));
document.querySelectorAll('.calc').forEach(c=>calcDeviazione(c.querySelector('input')));
"""

SEARCH_JS = """
const box=document.getElementById('cerca'),res=document.getElementById('risultati');
let idx=null;
box.addEventListener('focus',async()=>{if(!idx){idx=await(await fetch('/comuni.json')).json();}});
box.addEventListener('input',()=>{
  const q=box.value.trim().toLowerCase();res.innerHTML='';
  if(!idx||q.length<2)return;
  idx.filter(c=>c.n.toLowerCase().includes(q)).slice(0,12).forEach(c=>{
    const li=document.createElement('li');
    li.innerHTML=c.f.map(f=>'<a href="/'+f+'/'+c.p.toLowerCase()+'/'+c.s+'/">'+f.toUpperCase()+'</a>').join(' · ')
      +' — '+c.n+' ('+c.p+')';
    res.appendChild(li);});
});
"""


def slugify(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "comune"


def esc(s):
    return html.escape(str(s or "").strip())


def download():
    DATA.mkdir(parents=True, exist_ok=True)
    ok = True
    for name, url in SOURCES.items():
        tmp = DATA / (name + ".tmp")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "prezzi-gas-mvp/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            head = tmp.read_bytes()[:200].decode("utf-8", "replace")
            if "Estrazione del" not in head or tmp.stat().st_size < 100_000:
                raise ValueError("contenuto inatteso")
            tmp.replace(DATA / name)
            print(f"  scaricato {name} ({(DATA/name).stat().st_size} byte)")
        except Exception as e:
            ok = False
            tmp.unlink(missing_ok=True)
            print(f"  ATTENZIONE download {name} fallito ({e}); uso cache precedente")
    return ok


def read_csv(name):
    lines = (DATA / name).read_text(encoding="utf-8", errors="replace").splitlines()
    extraction = lines[0].strip()                      # "Estrazione del 2026-12-24"
    date = extraction.rsplit(" ", 1)[-1]
    return date, list(csv.DictReader(lines[1:], delimiter="|"))


def load():
    date, impianti = read_csv("anagrafica_impianti_attivi.csv")
    _, prezzi = read_csv("prezzo_alle_8.csv")
    ref = datetime.strptime(date, "%Y-%m-%d")
    stations = {}
    skipped = 0
    for a in impianti:
        prov = (a.get("Provincia") or "").strip()
        if len(prov) != 2 or not prov.isalpha():       # righe sporche con pipe nell'indirizzo
            skipped += 1
            continue
        stations[a["idImpianto"]] = {
            "id": a["idImpianto"], "bandiera": a.get("Bandiera", "").strip(),
            "nome": a.get("Nome Impianto", "").strip(),
            "indirizzo": a.get("Indirizzo", "").strip(),
            "comune": (a.get("Comune") or "").strip().title(),
            "prov": prov.upper(), "tipo": a.get("Tipo Impianto", "").strip(),
            "lat": a.get("Latitudine", ""), "lon": a.get("Longitudine", ""),
        }
    # fuel -> station_id -> best price (self preferito, poi più recente)
    best = {f: {} for f in FUELS}
    for p in prezzi:
        sid = p.get("idImpianto")
        if sid not in stations:
            continue
        name = (p.get("descCarburante") or "").strip()
        fuel = next((f for f, cfg in FUELS.items() if cfg["match"](name)), None)
        if not fuel:
            continue
        try:
            price = float(p["prezzo"])
            when = datetime.strptime(p["dtComu"].strip(), "%d/%m/%Y %H:%M:%S")
        except (ValueError, KeyError):
            continue
        lo, hi = FUELS[fuel]["band"]
        if not (lo <= price <= hi):                    # segnaposto / outlier
            continue
        if ref - when > timedelta(days=MAX_AGE_DAYS):
            continue
        cand = {"price": price, "self": p.get("isSelf") == "1", "when": when,
                "variant": name}
        cur = best[fuel].get(sid)
        if cur is None or (cand["self"], cand["when"]) > (cur["self"], cur["when"]):
            best[fuel][sid] = cand
    return date, stations, best, skipped


def page(title, desc, body, path):
    canon = f"{BASE_URL}{path}"
    return f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="google-site-verification" content="BGUHpO5Y4BDSjS9zNjca-uEilcfFxhID3103iU4ORpA">
<meta name="msvalidate.01" content="21C8ACD489955991958289E89FCC5D9F">
<title>{esc(title)}</title><meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{canon}">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="website"><meta property="og:url" content="{canon}">
<style>{CSS}</style></head><body>
<header><a href="/">{esc(SITE_NAME)}</a>
<nav><a href="/gpl/">GPL</a><a href="/metano/">Metano</a><a href="/hvo/">HVO</a>
<a href="/calcolatore-deviazione/">Calcolatore deviazione</a></nav></header>
<main>{body}</main>
<footer>Prezzi autodichiarati dai gestori all'Osservatorio prezzi carburanti del
Ministero delle Imprese e del Made in Italy (MIMIT), open data con licenza
<a href="https://www.dati.gov.it/content/italian-open-data-license-v20">IODL 2.0</a>:
<a href="https://www.mimit.gov.it/it/open-data/elenco-dataset/carburanti-prezzi-praticati-e-anagrafica-degli-impianti">fonte dati</a>.
Verifica sempre il prezzo sul totem prima di fare rifornimento.
Il sito mostra pubblicità di terze parti (Adsterra), che possono usare cookie o tecnologie simili secondo le loro informative.</footer>
</body></html>"""


def calc_block(caro, economico, unit_label):
    return f"""<section class="card calc"><h2>Conviene deviare per risparmiare?</h2>
<label>Km extra andata e ritorno<input name="km" type="number" min="0" step="0.5" value="6"></label>
<label>Consumo ({unit_label} ogni 100 km)<input name="consumo" type="number" min="0" step="0.1" value="8"></label>
<label>Quanto fai il pieno ({unit_label})<input name="litri" type="number" min="0" step="1" value="35"></label>
<label>Prezzo vicino a te (€)<input name="caro" type="number" min="0" step="0.001" value="{caro:.3f}"></label>
<label>Prezzo economico (€)<input name="economico" type="number" min="0" step="0.001" value="{economico:.3f}"></label>
<p class="result" aria-live="polite"></p>
<script>{CALC_JS}</script></section>"""


def station_rows(items, unit):
    rows = []
    for st, pr in items:
        mode = "self" if pr["self"] else "servito"
        maps = (f' <a href="https://www.google.com/maps/search/?api=1&query={st["lat"]},{st["lon"]}"'
                f' rel="nofollow noopener" target="_blank">mappa</a>') if st["lat"] else ""
        rows.append(
            f"<tr><td><strong>{esc(st['bandiera'] or st['nome'])}</strong><br>"
            f"<small>{esc(st['indirizzo'])} — {esc(st['comune'])} ({st['prov']}){maps}</small></td>"
            f"<td class='price'>{pr['price']:.3f} {unit}</td>"
            f"<td>{mode}<br><small>{pr['when']:%d/%m/%Y}</small></td></tr>")
    return ("<table><thead><tr><th>Distributore</th><th>Prezzo</th><th>Modalità</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>")


def write(path, content):
    p = SITE / path.lstrip("/")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return path


def build():
    if "--no-download" not in sys.argv:
        print("Download dati MIMIT…")
        download()
    date, stations, best, skipped = load()
    date_it = datetime.strptime(date, "%Y-%m-%d").strftime("%d/%m/%Y")
    print(f"Estrazione MIMIT {date}: {len(stations)} impianti validi "
          f"({skipped} righe sporche scartate)")
    if SITE.exists():
        shutil.rmtree(SITE)
    SITE.mkdir(parents=True)
    urls, stats = [], {}

    # raggruppa: fuel -> (prov, comune) -> [(station, price)]
    grouped = {}
    for fuel in FUELS:
        g = defaultdict(list)
        for sid, pr in best[fuel].items():
            st = stations[sid]
            g[(st["prov"], st["comune"])].append((st, pr))
        for k in g:
            g[k].sort(key=lambda x: x[1]["price"])
        grouped[fuel] = g
        prices = [p["price"] for p in best[fuel].values()]
        stats[fuel] = {"stations": len(prices), "comuni": len(g),
                       "min": min(prices), "avg": statistics.mean(prices),
                       "median": statistics.median(prices)}

    # homepage
    cards = "".join(
        f"""<div class="card"><h2><a href="/{f}/">Prezzi {FUELS[f]['label']} oggi</a></h2>
        <p class="big">{stats[f]['avg']:.3f} {FUELS[f]['unit']}</p>
        <p>Media nazionale · minimo {stats[f]['min']:.3f} · {stats[f]['stations']} distributori
        in {stats[f]['comuni']} comuni</p></div>""" for f in FUELS)
    body = f"""<h1>Prezzi GPL, metano e HVO oggi in Italia</h1>
    <p>Distributori più economici per comune, aggiornati dai dati ufficiali MIMIT.
    Ultima estrazione: <strong>{date_it}</strong> (prezzi in vigore alle 8:00).</p>
    <div class="card"><label for="cerca">Cerca il tuo comune</label>
    <input id="cerca" type="search" placeholder="Es. Piacenza" autocomplete="off">
    <ul id="risultati"></ul></div>{cards}{AD_PLACEHOLDER}
    <p>Hai un'auto a gas? Prima di deviare verso il distributore economico usa il
    <a href="/calcolatore-deviazione/">calcolatore di deviazione</a>: ti dice se il
    risparmio sul pieno ripaga i chilometri extra.</p>
    <script>{SEARCH_JS}</script>"""
    urls.append(write("/index.html", page(
        f"Prezzi GPL, metano e HVO oggi — distributori economici per comune | {SITE_NAME}",
        "Prezzi GPL, metano e HVO aggiornati dai dati ufficiali MIMIT: trova il distributore più economico nel tuo comune e calcola se conviene deviare.",
        body, "/")))

    # calcolatore standalone
    body = f"""<h1>Calcolatore deviazione: conviene fare strada per il pieno economico?</h1>
    <p>Inserisci chilometri extra, consumo e prezzi: il calcolo è immediato e resta nel tuo browser.</p>
    {calc_block(stats['gpl']['avg'], stats['gpl']['min'], 'litri')}{AD_PLACEHOLDER}"""
    urls.append(write("/calcolatore-deviazione/index.html", page(
        "Calcolatore deviazione pieno GPL/metano: conviene deviare?",
        "Calcola se deviare verso un distributore GPL o metano più economico ripaga i chilometri extra.",
        body, "/calcolatore-deviazione/")))

    comuni_index = {}
    for fuel, cfg in FUELS.items():
        g = grouped[fuel]
        by_prov = defaultdict(list)
        for (prov, comune), items in g.items():
            by_prov[prov].append((comune, items))
        # pagina carburante: province + più economici Italia
        all_items = sorted(((stations[s], p) for s, p in best[fuel].items()),
                           key=lambda x: x[1]["price"])[:15]
        prov_links = "".join(
            f'<li><a href="/{fuel}/{prov.lower()}/">{cfg["label"]} in provincia {prov}</a>'
            f' <small>({sum(len(i) for _, i in cs)} distributori)</small></li>'
            for prov, cs in sorted(by_prov.items()))
        body = f"""<h1>Prezzi {cfg['label']} oggi in Italia</h1>
        <p>Media nazionale <strong>{stats[fuel]['avg']:.3f} {cfg['unit']}</strong>,
        minimo {stats[fuel]['min']:.3f}. {stats[fuel]['stations']} distributori in
        {stats[fuel]['comuni']} comuni. Estrazione MIMIT {date_it}.</p>
        {AD_PLACEHOLDER}<h2>I più economici in Italia</h2>{station_rows(all_items, cfg['unit'])}
        <h2>Cerca per provincia</h2><ul class="cols">{prov_links}</ul>"""
        urls.append(write(f"/{fuel}/index.html", page(
            f"Prezzi {cfg['label']} oggi: media {stats[fuel]['avg']:.3f} {cfg['unit']}, distributori economici",
            f"Prezzi {cfg['label']} aggiornati {date_it} dai dati MIMIT: media nazionale, distributori più economici e ricerca per provincia e comune.",
            body, f"/{fuel}/")))

        for prov, comuni in sorted(by_prov.items()):
            prov_items = sorted((x for _, items in comuni for x in items),
                                key=lambda x: x[1]["price"])
            pavg = statistics.mean(p["price"] for _, p in prov_items)
            comune_links = "".join(
                f'<li><a href="/{fuel}/{prov.lower()}/{slugify(c)}/">{cfg["label"]} a {esc(c)}</a>'
                f' <small>da {items[0][1]["price"]:.3f}</small></li>'
                for c, items in sorted(comuni))
            body = f"""<p class="crumb"><a href="/{fuel}/">{cfg['label']}</a> › provincia {prov}</p>
            <h1>{cfg['label']} più economico in provincia di {prov}</h1>
            <p>{len(prov_items)} distributori, media {pavg:.3f} {cfg['unit']},
            minimo {prov_items[0][1]['price']:.3f} a {esc(prov_items[0][0]['comune'])}.
            Estrazione MIMIT {date_it}.</p>{AD_PLACEHOLDER}
            <h2>I più economici della provincia</h2>{station_rows(prov_items[:20], cfg['unit'])}
            <h2>Comuni</h2><ul class="cols">{comune_links}</ul>"""
            urls.append(write(f"/{fuel}/{prov.lower()}/index.html", page(
                f"{cfg['label']} economico provincia {prov}: da {prov_items[0][1]['price']:.3f} {cfg['unit']} oggi",
                f"Distributori {cfg['label']} più economici in provincia di {prov}, prezzi aggiornati {date_it} dai dati ufficiali MIMIT.",
                body, f"/{fuel}/{prov.lower()}/")))

            for comune, items in comuni:
                slug = slugify(comune)
                cavg = statistics.mean(p["price"] for _, p in items)
                unit_label = "kg" if fuel == "metano" else "litri"
                body = f"""<p class="crumb"><a href="/{fuel}/">{cfg['label']}</a> ›
                <a href="/{fuel}/{prov.lower()}/">provincia {prov}</a> › {esc(comune)}</p>
                <h1>{cfg['label']} più economico a {esc(comune)} oggi</h1>
                <div class="card"><p class="big">{items[0][1]['price']:.3f} {cfg['unit']}</p>
                <p>{esc(items[0][0]['bandiera'])} — {esc(items[0][0]['indirizzo'])}.
                Media a {esc(comune)}: {cavg:.3f} {cfg['unit']} su {len(items)} distributori.
                Estrazione MIMIT {date_it}.</p></div>
                {station_rows(items, cfg['unit'])}{AD_PLACEHOLDER}
                {calc_block(cavg, items[0][1]['price'], unit_label)}
                <p><small>Prezzi comunicati dai gestori; la data in tabella è l'ultima
                comunicazione di ciascun distributore.</small></p>"""
                urls.append(write(f"/{fuel}/{prov.lower()}/{slug}/index.html", page(
                    f"{cfg['label']} a {comune} oggi: da {items[0][1]['price']:.3f} {cfg['unit']} ({len(items)} distributori)",
                    f"Prezzi {cfg['label']} a {comune} ({prov}) aggiornati {date_it}: distributore più economico, media comunale e calcolatore di deviazione.",
                    body, f"/{fuel}/{prov.lower()}/{slug}/")))
                key = (comune, prov)
                comuni_index.setdefault(key, {"n": comune, "p": prov, "s": slug, "f": []})
                comuni_index[key]["f"].append(fuel)

    (SITE / "comuni.json").write_text(
        json.dumps(sorted(comuni_index.values(), key=lambda c: c["n"]),
                   ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (SITE / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n", encoding="utf-8")
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        loc = BASE_URL + ("/" if u == "/index.html" else u.replace("index.html", ""))
        sm.append(f"<url><loc>{loc}</loc><lastmod>{date}</lastmod></url>")
    sm.append("</urlset>")
    (SITE / "sitemap.xml").write_text("\n".join(sm), encoding="utf-8")

    total_bytes = sum(p.stat().st_size for p in SITE.rglob("*") if p.is_file())
    report = {"estrazione_mimit": date, "pagine": len(urls),
              "comuni_indicizzati": len(comuni_index),
              "dimensione_mb": round(total_bytes / 1e6, 1),
              "carburanti": {f: {**{k: round(v, 3) if isinstance(v, float) else v
                                     for k, v in s.items()}} for f, s in stats.items()}}
    (ROOT / "build-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    build()
