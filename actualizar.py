"""Publica exclusivamente datos públicos EPA D4 después de validar el snapshot."""
import csv
import hashlib
import json
import math
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import extractor

ROOT = Path(__file__).resolve().parent
FIELDS = extractor.FIELDS
MIN_COUNT = 3210
MIN_DATE = '2010-07-05'
MIN_LAST = '2026-10-19'

def validate(rows):
    if not isinstance(rows, list) or len(rows) < MIN_COUNT:
        raise ValueError('Cobertura inferior al histórico conciliado')
    result = {}
    for r in rows:
        if set(r) != set(FIELDS): raise ValueError('Esquema inesperado')
        f, ty, vy, d, service, price = (r[k] for k in FIELDS)
        dt = date.fromisoformat(f)
        if dt.weekday() != 0 or dt > datetime.now(timezone.utc).date(): raise ValueError('Fecha inválida')
        if type(ty) is not int or type(vy) is not int or not 2010 <= vy <= ty or not dt.year <= ty <= (dt + timedelta(days=6)).year:
            raise ValueError('Año inválido')
        if d != 'D4' or service not in ('Q-RIN','Unverified') or type(price) not in (int,float) or not math.isfinite(price) or price <= 0:
            raise ValueError('Registro inválido')
        key = (f,ty,vy,d,service)
        if key in result: raise ValueError('Clave duplicada')
        result[key] = price
    dates = [k[0] for k in result]
    if min(dates) > MIN_DATE or max(dates) < MIN_LAST: raise ValueError('Retroceso de cobertura')
    return result

def compare(old,new):
    missing = old.keys() - new.keys()
    if missing: raise ValueError(f'Faltan {len(missing)} claves previas; posible revisión/eliminación EPA. No publicar hasta revisar.')
    return len(new.keys()-old.keys()), sum(not math.isclose(new[k],old[k],rel_tol=0,abs_tol=1e-12) for k in old)

def main():
    with tempfile.TemporaryDirectory() as folder:
        extractor.OUT=Path(folder)
        if extractor.main()!=0: raise RuntimeError('Falló extracción EPA')
        j=extractor.OUT/'EPA_RIN_D4.json'; c=extractor.OUT/'EPA_RIN_D4.csv'
        if not j.exists() or not c.exists(): raise RuntimeError('No se obtuvo JSON directo; fallback Excel no se publica')
        rows=json.loads(j.read_text(encoding='utf-8')); new=validate(rows)
        with c.open(encoding='utf-8-sig',newline='') as f:
            cr=[dict(zip(FIELDS,(r[FIELDS[0]],int(r[FIELDS[1]]),int(r[FIELDS[2]]),r[FIELDS[3]],r[FIELDS[4]],float(r[FIELDS[5]])))) for r in csv.DictReader(f)]
        if validate(cr)!=new: raise ValueError('CSV y JSON difieren')
        dest=ROOT/'data'; out=dest/'EPA_RIN_D4.json'; old=validate(json.loads(out.read_text(encoding='utf-8'))) if out.exists() else {}
        added,revised=compare(old,new)
        # JSON canónico, con la precisión numérica de EPA.
        canonical=[dict(zip(FIELDS,(*k,new[k]))) for k in sorted(new)]
        raw=(json.dumps(canonical,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')
        meta={'source':'https://www.epa.gov/fuels-registration-reporting-and-compliance-help/rin-trades-and-price-information','method':'Qlik JSON-RPC GetHyperCubeData','checked_at_utc':datetime.now(timezone.utc).isoformat(),'count':len(new),'first_week':min(k[0] for k in new),'last_week':max(k[0] for k in new),'sha256':hashlib.sha256(raw).hexdigest(),'new_keys':added,'revised_prices':revised}
        dest.mkdir(exist_ok=True); out.write_bytes(raw); (dest/'metadata.json').write_text(json.dumps(meta,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(meta,indent=2))

if __name__=='__main__': main()
