"""Diagnóstico de extracción pública EPA/Qlik. No escribe en Google Sheets.
Dependencias: python -m pip install requests websocket-client
"""
import csv
import json
import math
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from zipfile import ZipFile
import io
import requests
import websocket

HOST = 'https://edap.epa.gov'
APP = '73b2b6a5-70c6-4820-b3fa-186ac094f10d'
SHEET = '807da6b7-4d65-48bc-8615-013e01dd61c4'
TABLE = 'd7f1a42c-7e58-4680-aaa8-a4ec93b3ecb5'
PAGE = HOST + '/public/single/?' + urlencode({'appid': APP, 'opt':'ctxmenu','select':'clearall','sheet':SHEET})
WS = 'wss://edap.epa.gov/public/app/' + APP + '?' + urlencode({'reloadUri':PAGE})
OUT = Path(__file__).resolve().parent
FIELDS = ['Transfer Date by Week','Transfer Year','RIN Year','Fuel (D Code)','QAP Service Type','RIN Price']

class RPCError(RuntimeError): pass

class RPC:
    def __init__(self, ws): self.ws, self.n = ws, 0
    def call(self, handle, method, params=None):
        self.n += 1
        ident = self.n
        self.ws.send(json.dumps({'jsonrpc':'2.0','id':ident,'handle':handle,'method':method,'params':params or [],'delta':False}))
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            self.ws.settimeout(max(0.1,deadline-time.monotonic()))
            raw = self.ws.recv()
            if not raw: raise RPCError('Conexión cerrada durante '+method)
            msg = json.loads(raw)
            if msg.get('id') != ident: continue
            if 'error' in msg:
                err=msg['error']; raise RPCError(f'{method}: código {err.get("code")}; {err.get("message", "sin descripción")}')
            result=msg.get('result',{})
            # Qlik puede responder con un delta de raíz incluso en una consulta inicial.
            return {k:root_value(v) for k,v in result.items()} if msg.get('delta') else result
        raise RPCError('Tiempo de respuesta agotado: '+method)

def root_value(v):
    if isinstance(v,list) and v and isinstance(v[0],dict) and 'op' in v[0]:
        if len(v)==1 and v[0].get('path')=='/' and v[0].get('op') in ('add','replace'):
            return v[0]['value']
        raise RPCError('Delta parcial inesperado; no se puede reconstruir de forma segura')
    return v

def object_handle(result):
    obj=result['qReturn']; h=obj['qHandle']
    if not isinstance(h,int) or h<0: raise RPCError('Handle de objeto inválido')
    return h

def norm(s): return ' '.join(str(s).strip().casefold().split())

def finite(cell):
    n=cell.get('qNum')
    if isinstance(n,(int,float)) and math.isfinite(n): return n
    raise ValueError('Valor numérico no disponible')

def decode(cube, matrix):
    titles=[d.get('qFallbackTitle','') for d in cube['qDimensionInfo']+cube['qMeasureInfo']]
    if len(titles)!=6 or set(map(norm,titles))!=set(map(norm,FIELDS)):
        raise ValueError('Encabezados no reconocidos: '+str(titles))
    # qMatrix ordena dimensiones seguidas de medidas (no el orden visual de tabla).
    ix={name:list(map(norm,titles)).index(norm(name)) for name in FIELDS}
    rows=[]; seen=set()
    for line in matrix:
        if len(line)!=6: raise ValueError('Fila de longitud inesperada')
        c=[line[ix[name]] for name in FIELDS]
        if c[3].get('qText','').strip().upper()!='D4': continue
        # Fecha: texto de Qlik según formato confirmado M/D/YYYY.
        date=datetime.strptime(c[0]['qText'].strip(),'%m/%d/%Y').date()
        ty,vy=finite(c[1]),finite(c[2]); price=finite(c[5]); service=c[4]['qText'].strip()
        if ty!=int(ty) or vy!=int(vy) or not (2010<=vy<=ty<=datetime.now().year+1) or not 0<=price<100 or service not in ('Q-RIN','Unverified'):
            raise ValueError('Fila D4 fuera de controles de calidad')
        key=(date.isoformat(),int(ty),int(vy),'D4',service)
        if key in seen: raise ValueError('Clave D4 duplicada; revisar definición del objeto')
        seen.add(key); rows.append(dict(zip(FIELDS,(*key,price))))
    if not rows: raise ValueError('No se recibieron filas D4')
    return sorted(rows,key=lambda r: tuple(r[f] for f in FIELDS[:5]))

def json_extract(rpc,h):
    layout=rpc.call(h,'GetLayout')['qLayout']
    cube=layout['qHyperCube']; size=cube['qSize']; width,height=size['qcx'],size['qcy']
    print('Tabla JSON:',height,'filas x',width,'columnas')
    if width!=6 or not 1<=height<=100000: raise ValueError('Dimensiones inesperadas')
    matrix=[]
    for top in range(0,height, min(1000,10000//width)):
        count=min(1000,10000//width,height-top)
        pages=rpc.call(h,'GetHyperCubeData',['/qHyperCubeDef',[{'qTop':top,'qLeft':0,'qHeight':count,'qWidth':width}]])['qDataPages']
        if len(pages)!=1 or len(pages[0]['qMatrix'])!=count: raise ValueError('Bloque incompleto')
        if pages[0].get('qArea',{}).get('qTop',top)!=top: raise ValueError('Bloque fuera de posición')
        matrix.extend(pages[0]['qMatrix'])
    if len(matrix)!=height: raise ValueError('Extracción incompleta')
    return decode(cube,matrix)

def export_xlsx(rpc,h,session):
    r=rpc.call(h,'ExportData',['OOXML','','RIN Price Table','P'])
    if r.get('qWarnings'): raise RPCError('Qlik devolvió advertencias de exportación')
    path=r['qUrl']; p=urlsplit(path)
    if p.scheme or p.netloc or not p.path.startswith('/tempcontent/') or not p.path.endswith('.xlsx'):
        raise RPCError('Ruta de exportación inesperada')
    # Conservar la sesión pública recién creada; no reutilizar cookies del usuario.
    for prefix in ('/public',''):
        res=session.get(HOST+prefix+path,timeout=60,allow_redirects=False)
        if res.status_code==200 and res.content.startswith(b'PK'):
            with ZipFile(io.BytesIO(res.content)) as z:
                if 'xl/workbook.xml' not in z.namelist() or z.testzip() is not None: raise ValueError('XLSX inválido')
            dest=OUT/'EPA_RIN_tabla_exportada.xlsx'; dest.write_bytes(res.content)
            print('Excel original descargado:',dest.name,'| bytes:',len(res.content))
            print('AVISO: contiene los D codes de la tabla sin filtrar; no importar sin seleccionar D4.')
            return
        print('Descarga',prefix or '/',': HTTP',res.status_code,'; no se recibió un XLSX')
    raise RPCError('No fue posible descargar el Excel generado en la sesión')

def main():
    session=requests.Session(); session.headers.update({'User-Agent':'Mozilla/5.0','Referer':PAGE})
    ws=None; stage='Página pública'
    try:
        resp=session.get(PAGE,timeout=30); resp.raise_for_status()
        print('Página pública: HTTP',resp.status_code)
        stage='WebSocket'
        # Cookies emitidas para esta sesión anónima propia, sin solicitar credenciales.
        req=requests.Request('GET',HOST+'/public/app/'+APP).prepare()
        cookie=requests.cookies.get_cookie_header(session.cookies,req)
        ws=websocket.create_connection(WS,timeout=30,origin=HOST,cookie=cookie,header=['User-Agent: Mozilla/5.0'])
        print('WebSocket conectado')
        rpc=RPC(ws); stage='OpenDoc'
        app=object_handle(rpc.call(-1,'OpenDoc',[APP]))
        print('Aplicación abierta')
        stage='GetObject'
        try: h=object_handle(rpc.call(app,'GetObject',[TABLE]))
        except RPCError:
            parent=object_handle(rpc.call(app,'GetObject',[SHEET])); h=object_handle(rpc.call(parent,'GetChild',[TABLE]))
        print('Tabla localizada')
        stage='Lectura JSON'
        try:
            rows=json_extract(rpc,h)
        except (RPCError,KeyError,ValueError,TypeError) as exc:
            print('Lectura directa no conciliada:',type(exc).__name__,str(exc)[:250]); stage='ExportData'; export_xlsx(rpc,h,session); return 0
        dest=OUT/'EPA_RIN_D4.json'; dest.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
        with (OUT/'EPA_RIN_D4.csv').open('w',newline='',encoding='utf-8-sig') as f:
            writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader();writer.writerows(rows)
        print('D4:',len(rows),'registros únicos;',rows[0][FIELDS[0]],'a',rows[-1][FIELDS[0]])
        print('Archivos generados: EPA_RIN_D4.json y EPA_RIN_D4.csv')
        return 0
    except Exception as exc:
        # No imprimir URL temporal, cookies ni cabeceras de autenticación.
        if isinstance(exc, websocket.WebSocketBadStatusException):
            detail='HTTP '+str(exc.status_code)
        elif isinstance(exc,requests.exceptions.HTTPError): detail='HTTP '+str(exc.response.status_code)
        elif isinstance(exc,(requests.exceptions.RequestException,websocket.WebSocketException)): detail=type(exc).__name__
        else: detail=str(exc)[:250]
        print('ERROR en',stage,':',type(exc).__name__,detail)
        return 1
    finally:
        if ws is not None:
            try: ws.close()
            except Exception: pass
        session.close()

if __name__=='__main__': sys.exit(main())
