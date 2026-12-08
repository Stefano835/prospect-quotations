"""
fetch_teseo.py
─────────────────────
Scarica le quotazioni MENSILI delle 3 linee Teseo Etica di Reale Mutua
da Yahoo Finance e produce data/teseo.json.

Teseo è tenuto in un file separato da quotations.json perché le sue linee
sono quotate con frequenza MENSILE (primo del mese), mentre le linee
Dual Plus sono settimanali: unirle nello stesso allineamento "per date
comuni" azzererebbe le righe (le date settimanali e mensili non coincidono).

Allineamento fra le 3 linee Teseo: si usa l'UNIONE delle date, non
l'intersezione. In questo modo un mese resta nel file anche se una sola
linea lo ha già pubblicato; per le linee che ancora non hanno quel mese
si scrive `null`. (Prima si usava l'intersezione: bastava che a una linea
mancasse un mese perché quel mese sparisse da TUTTE le linee — da qui i
buchi, es. maggio 2026, e il ritardo dell'ultimo mese disponibile.)
Il front-end (Serie Storiche) già gestisce i `null` per singola serie.

Dipendenze: yfinance pandas

Uso locale:
    pip install yfinance pandas
    python fetch_teseo.py

In CI puo' girare nello stesso workflow di fetch_quotations.py, oppure in
un workflow dedicato (una volta al mese e' piu' che sufficiente).
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf

# =========================================================
# CONFIG
# =========================================================
# NOTA: i ticker Yahoo dei fondi Teseo vanno confermati al primo run.
# Reale li identifica come 0P0000G35M / 0P0000G35O / 0P0000G35P; su Yahoo
# il simbolo completo richiede di norma il suffisso di mercato ".F".
# Se il download restituisce "Nessun dato", prova a togliere/cambiare il
# suffisso, oppure verifica il simbolo esatto sulla pagina Yahoo del fondo.
LINEE = [
    # (ticker yahoo,       nome,                 offset di calibrazione)
    ('0P0000G35M.F',       'Teseo Garantita',    -0.48),  # offset empirico vs NAV reale
    ('0P0000G35O.F',       'Teseo Bilanciata',   -0.49),  # offset empirico vs NAV reale
    ('0P0000G35P.F',       'Teseo Sviluppo',     +1.33),  # offset empirico vs NAV reale
]

# Bastano pochi anni: lo storico profondo (dal 2000/2007) e' gia' nel
# simulatore; qui servono solo le mensilita' recenti per tenere fresco il file.
ANNI_STORICO = 5

OUTPUT_PATH = Path(__file__).parent / 'data' / 'teseo.json'


# =========================================================
# FETCH
# =========================================================
def scarica_serie(ticker: str, offset: float):
    """Scarica serie MENSILE e applica eventuale offset."""
    df = yf.download(
        ticker,
        period=f'{ANNI_STORICO}y',
        interval='1mo',
        progress=False,
        auto_adjust=False,
    )
    if df is None or df.empty:
        raise RuntimeError(f"Nessun dato per {ticker}")

    serie = df['Close']
    if hasattr(serie, 'iloc') and serie.ndim > 1:
        serie = serie.iloc[:, 0]
    serie = serie.dropna() + offset
    return serie


def main() -> int:
    print(f"Scarico {len(LINEE)} linee Teseo (mensili) da Yahoo Finance…")

    serie_per_linea = []
    for ticker, nome, offset in LINEE:
        try:
            s = scarica_serie(ticker, offset)
            print(f"  {nome:20s} → {len(s):4d} osservazioni "
                  f"(ultima: {s.index[-1].date()}, offset: {offset:+.2f})")
            serie_per_linea.append(s)
        except Exception as e:
            print(f"  {nome:20s} → ERRORE: {e}", file=sys.stderr)
            return 1

    # Allineo per data usando l'UNIONE di tutte le date: un mese resta anche
    # se è presente in una sola linea; le linee mancanti vengono scritte come
    # null. Evita che un mese incompleto per una linea azzeri l'intero mese.
    tutte_le_date = set()
    for s in serie_per_linea:
        tutte_le_date |= set(s.index)
    date_ordinate = sorted(tutte_le_date)

    if not date_ordinate:
        print("ERRORE: nessuna data disponibile fra le serie Teseo", file=sys.stderr)
        return 1

    rows = []
    for d in date_ordinate:
        valori = []
        for s in serie_per_linea:
            if d in s.index:
                valori.append(round(float(s.loc[d]), 4))
            else:
                valori.append(None)  # → null in JSON: linea senza quel mese
        rows.append([d.strftime('%Y-%m-%d'), *valori])

    payload = {
        'updated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'source': 'Yahoo Finance via yfinance',
        'frequency': 'monthly',
        'columns': ['data', 'teseo_gar', 'teseo_bil', 'teseo_svil'],
        'offsets': {'teseo_gar': -0.48, 'teseo_bil': -0.49, 'teseo_svil': 1.33},
        'count': len(rows),
        'first_date': rows[0][0],
        'last_date': rows[-1][0],
        'rows': rows,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding='utf-8')

    print(f"\nOK → {OUTPUT_PATH}")
    print(f"  {len(rows)} righe · {rows[0][0]} → {rows[-1][0]}")
    # Riepilogo copertura per linea (quante date non-null su totale)
    for i, (_, nome, _) in enumerate(LINEE):
        n = sum(1 for r in rows if r[i + 1] is not None)
        print(f"    {nome:20s} {n}/{len(rows)} mesi valorizzati")
    return 0


if __name__ == '__main__':
    sys.exit(main())
