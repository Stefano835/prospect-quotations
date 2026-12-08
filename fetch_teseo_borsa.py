"""
fetch_teseo_borsa.py
─────────────────────
Aggiorna data/teseo.json con l'ULTIMA quota UFFICIALE delle linee Teseo
Etica di Reale Mutua, presa da Borsa Italiana (non da Yahoo).

Perché Borsa Italiana:
- è la quota ufficiale (niente offset di calibrazione come con Yahoo);
- la pagina è leggibile dai runner (Yahoo blocca i bot).

Limite di Borsa Italiana: la pagina espone solo l'ULTIMA quota, non uno
storico scaricabile. Quindi questo script NON riscrive la serie: legge il
teseo.json esistente, vi AGGIUNGE/aggiorna solo il mese più recente di
ciascuna linea e riscrive il file. Lo storico profondo resta intatto.

NON distruttivo: se una linea non è raggiungibile o non si riesce a fare
il parsing, le altre proseguono e i dati già presenti non vengono persi.
Se non si aggiorna nulla, il file non viene riscritto.

Dipendenze: solo standard library (urllib). Nessun pacchetto esterno.

Uso locale:
    python fetch_teseo_borsa.py
"""

import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# =========================================================
# CONFIG
# =========================================================
# (codice Borsa Italiana, nome, chiave colonna nel JSON)
LINEE = [
    ('4TELIGA', 'Teseo Garantita',  'teseo_gar'),
    ('4TELIBI', 'Teseo Bilanciata', 'teseo_bil'),
    ('4TELISV', 'Teseo Sviluppo',   'teseo_svil'),
]
URL_TMPL = 'https://www.borsaitaliana.it/borsa/fondi/dettaglio/{code}.html'
COLUMNS = ['data', 'teseo_gar', 'teseo_bil', 'teseo_svil']

OUTPUT_PATH = Path(__file__).parent / 'data' / 'teseo.json'
UA = 'Mozilla/5.0 (compatible; TeseoFetch/1.0)'


# =========================================================
# PARSING
# =========================================================
def _num_it(s: str) -> float:
    """'15.042,50' o '14,954' -> float. Toglie separatori migliaia e usa il punto."""
    s = s.strip().replace('.', '').replace(',', '.')
    return float(s)


def _mese_iso(data_ddmmyy: str) -> str:
    """'30/09/26' -> '2026-09-01' (normalizzato al primo del mese)."""
    g, m, a = data_ddmmyy.strip().split('/')
    anno = int(a)
    anno += 2000 if anno < 100 else 0
    return f'{anno:04d}-{int(m):02d}-01'


def parse_quota(html: str):
    """
    Dall'HTML della pagina Borsa Italiana estrae (valore_float, data_iso).
    Strategia robusta: trova la riga-intestazione che contiene 'Ultima' e
    'Data', poi legge la prima riga dati successiva e mappa le celle.
    Solleva ValueError se non ci riesce.
    """
    # normalizzo gli spazi
    h = re.sub(r'\s+', ' ', html)

    # 1) individua la tabella con header 'Ultima ... Data'
    m_head = re.search(r'<tr[^>]*>(?=(?:(?!</tr>).)*Ultima)(?=(?:(?!</tr>).)*Data).*?</tr>', h, re.I)
    if m_head:
        headers = [re.sub('<[^>]+>', '', c).strip().lower()
                   for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', m_head.group(0), re.I)]
        # prima riga dati dopo l'header
        resto = h[m_head.end():]
        m_row = re.search(r'<tr[^>]*>(.*?)</tr>', resto, re.I)
        if m_row:
            cells = [re.sub('<[^>]+>', '', c).strip()
                     for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', m_row.group(1), re.I)]
            dati = dict(zip(headers, cells))
            val = dati.get('ultima'); data = dati.get('data')
            if val and data:
                return _num_it(val), _mese_iso(data)

    # 2) fallback: primo numero in formato quota + prima data gg/mm/aa
    m_val = re.search(r'(\d{1,3}(?:\.\d{3})*,\d{2,4})', h)
    m_data = re.search(r'(\d{2}/\d{2}/\d{2,4})', h)
    if m_val and m_data:
        return _num_it(m_val.group(1)), _mese_iso(m_data.group(1))

    raise ValueError('quota/data non trovate nella pagina')


def scarica(code: str) -> str:
    req = urllib.request.Request(URL_TMPL.format(code=code), headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', 'replace')


# =========================================================
# MAIN
# =========================================================
def main() -> int:
    # Carica il JSON esistente (se c'è) per non perdere lo storico
    if OUTPUT_PATH.exists():
        doc = json.loads(OUTPUT_PATH.read_text(encoding='utf-8'))
        rows = doc.get('rows', [])
    else:
        doc, rows = {}, []

    # mappa mese -> [gar, bil, svil] (indici 1..3), preservando l'esistente
    idx_col = {c: i for i, c in enumerate(COLUMNS)}
    per_mese = {}
    for r in rows:
        per_mese[r[0]] = list(r[1:])

    print('Scarico le quote ufficiali da Borsa Italiana…')
    aggiornati = 0
    for code, nome, chiave in LINEE:
        try:
            html = scarica(code)
            val, mese = parse_quota(html)
        except Exception as e:
            print(f'  {nome:18s} → ERRORE: {e}', file=sys.stderr)
            continue
        riga = per_mese.setdefault(mese, [None, None, None])
        col = idx_col[chiave] - 1  # -1: la colonna 0 è la data
        prima = riga[col]
        riga[col] = round(val, 4)
        stato = 'nuovo' if prima is None else ('invariato' if abs((prima or 0) - val) < 1e-9 else f'agg. da {prima}')
        print(f'  {nome:18s} → {val} al {mese}  ({stato})')
        if prima != round(val, 4):
            aggiornati += 1

    if aggiornati == 0:
        print('Nessun nuovo valore: file lasciato invariato.')
        return 0

    # ricostruisci rows ordinate per data
    nuove_rows = []
    for mese in sorted(per_mese):
        gar, bil, svil = per_mese[mese]
        nuove_rows.append([mese, gar, bil, svil])

    payload = {
        'updated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'source': 'Borsa Italiana (quota ufficiale)',
        'frequency': 'monthly',
        'columns': COLUMNS,
        'count': len(nuove_rows),
        'first_date': nuove_rows[0][0],
        'last_date': nuove_rows[-1][0],
        'rows': nuove_rows,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    print(f'\nOK → {OUTPUT_PATH}  ({len(nuove_rows)} righe, {aggiornati} valori aggiornati)')
    print(f'  {nuove_rows[0][0]} → {nuove_rows[-1][0]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
