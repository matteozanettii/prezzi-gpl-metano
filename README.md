# Prezzi Gas Oggi — MVP GPL / Metano / HVO

Sito statico generato dagli open data MIMIT (Osservatorio prezzi carburanti,
licenza IODL 2.0, riuso commerciale con attribuzione). Nessuna manutenzione
quotidiana: un comando scarica i dati e rigenera tutto il sito.

## Fonte dati (verificata 25/12/2026)

- Dataset: https://www.mimit.gov.it/it/open-data/elenco-dataset/carburanti-prezzi-praticati-e-anagrafica-degli-impianti
- `https://www.mimit.gov.it/images/exportCSV/anagrafica_impianti_attivi.csv`
- `https://www.mimit.gov.it/images/exportCSV/prezzo_alle_8.csv`
- Formato CSV con separatore `|` (dal 10/02/2026), prima riga "Estrazione del …".
- Frequenza: quotidiana; i prezzi sono quelli in vigore alle 8:00 del giorno
  precedente alla pubblicazione, autodichiarati dai gestori (art. 51 L. 99/2009).
- Licenza IODL 2.0: attribuzione e link alla fonte sono nel footer di ogni pagina.

Filtri qualità applicati: bande di prezzo plausibili per carburante, prezzi
comunicati da oltre 14 giorni esclusi, preferenza self-service, righe
anagrafiche sporche (provincia non valida) scartate. HVO aggrega tutte le
varianti commerciali (HVO, HVOlution, HVO100, ecc.); metano include L-GNC.

## Generare / aggiornare

```bash
python3 build.py                 # download + generazione in site/
python3 build.py --no-download   # rigenera dai CSV in data/ (cache)
BASE_URL=https://nome.pages.dev SITE_NAME="Prezzi Gas Oggi" python3 build.py
```

Solo libreria standard Python 3. Se il download fallisce o il contenuto è
inatteso, lo script mantiene gli ultimi CSV validi in `data/` e lo segnala:
il sito resta online con la data di estrazione visibile in pagina.

Output: `site/` (homepage, pagine carburante/provincia/comune, calcolatore
deviazione, `comuni.json` per la ricerca, `sitemap.xml`, `robots.txt`) e
`build-report.json` con i numeri della build.

## Automazione a manutenzione zero (consigliata)

GitHub Actions con cron giornaliero (`.github/workflows/daily.yml` già pronto):
ogni mattina scarica i dati, rigenera e pubblica su Cloudflare Pages.
Servono, una volta sola: repo GitHub, account Cloudflare, e due secret
(`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`). In alternativa cron locale:
`0 9 * * * cd .../gpl-metano && python3 build.py` + deploy CLI.

## Hosting gratuito: confronto (limiti verificati dic 2026)

| | Cloudflare Pages | Netlify Free | GitHub Pages |
|---|---|---|---|
| Banda | illimitata (statico) | 300 crediti/mese totali: 1 GB = 20 crediti, 1 deploy = 15 crediti → ~30 deploy/mese da soli sforano | 100 GB/mese soft |
| Build/deploy | 500/mese | a crediti (vedi sopra) | 10/ora soft |
| File | 20.000/sito, 25 MiB/file | non dichiarato | sito max 1 GB |
| Uso commerciale | consentito | nessuna restrizione dichiarata | **vietato per business/e-commerce** |

**Consiglio: Cloudflare Pages.** Questo sito ha ~4.900 file / ~33 MB e va
ripubblicato ogni giorno: su Netlify Free i soli deploy giornalieri (30×15 =
450 crediti) superano il budget mensile di 300 crediti, anche se Matteo ha già
un account Netlify (tokbooster2026). GitHub Pages esclude l'uso business.
Cloudflare: banda illimitata, 500 build/mese, dominio gratuito `*.pages.dev`.

## Pubblicità

Ogni pagina ha un placeholder `data-ad-slot="in-page"` con commento esplicito.
**Nessun codice Monetag/Adsterra/HilltopAds è inserito**: vanno aggiunti solo
dopo consenso specifico di Matteo su rete e formato (consiglio: in-page discreti,
niente popunder aggressivi su un sito di utilità locale).

## Prima di andare online manca

1. Ok di Matteo su nome sito e hosting (proposto: Cloudflare Pages, nome da scegliere).
2. Account Cloudflare (gratis) + repo GitHub per l'automazione, o deploy manuale iniziale.
3. `BASE_URL` reale in build (canonical, sitemap, robots).
4. Search Console + Bing Webmaster + IndexNow; analytics privacy-friendly.
5. Consenso su codici pubblicitari e verifica siti sulle reti.
