"""Prueba de concepto académica: frío, Edge, MQTT y sincronización."""
import argparse
import csv
import json
import random
import sqlite3
import threading
import uuid
import ssl
from pathlib import Path
from datetime import datetime, timedelta, timezone

DT, DURACION, LOTE = 10, 3600, 900
SITIOS = ('camara', 'vehiculo')
ESCENARIOS = ('normal', 'puerta', 'fallo', 'conexion')
ESTRATEGIAS = ('periodica', 'adaptativa')
BASE = datetime(2026, 12, 1, tzinfo=timezone.utc)


def codificar(obj):
    return json.dumps(obj, ensure_ascii=True, separators=(',', ':')).encode()


def trayectoria(escenario, sitio):
    """Genera una trayectoria común a las dos estrategias."""
    rng = random.Random(42 if sitio == 'camara' else 43)
    t, u, puerta_s = 5.0, False, 0
    ext = 24.0 if sitio == 'camara' else 30.0
    beta = 0.085 if sitio == 'camara' else 0.10
    registros = []
    for k in range(DURACION // DT):
        s = k * DT
        puerta = escenario == 'puerta' and sitio == 'camara' and 600 <= s < 960
        fallo = escenario == 'fallo' and sitio == 'vehiculo' and 900 <= s < 2700
        conectado = not (escenario == 'conexion' and sitio == 'vehiculo' and 600 <= s < 1500)
        puerta_s = puerta_s + DT if puerta else 0
        # Regulación independiente de Internet y de la pasarela.
        if t >= 5.5:
            u = True
        elif t <= 4.5:
            u = False
        t1 = round(t + rng.uniform(-0.10, 0.10), 3)
        t2 = round(t + 0.12 + rng.uniform(-0.10, 0.10), 3)
        media = (t1 + t2) / 2
        # Ventana de cinco minutos. La causa real del fallo NO se usa en la regla.
        ventana = registros[-30:]
        anomalia = (len(ventana) == 30 and u and not puerta
                    and all(x['compresor'] and not x['puerta'] for x in ventana)
                    and media - (ventana[0]['t1'] + ventana[0]['t2']) / 2 >= 0.35)
        desviacion = min(t1, t2) < 2 or max(t1, t2) > 8
        riesgo = min(t1, t2) <= 3 or max(t1, t2) >= 7 or puerta_s >= 60
        estado = 'incidencia' if desviacion or anomalia else ('riesgo' if riesgo else 'normal')
        registros.append(dict(seq=k, t_s=s, timestamp=(BASE+timedelta(seconds=s)).isoformat(),
                              t1=t1, t2=t2, exterior=ext, humedad=round(65+rng.uniform(-2,2),1),
                              puerta=puerta, compresor=u, estado=estado,
                              anomalia=anomalia, desviacion=desviacion,
                              conectado=conectado, fallo_real=fallo, t_real=round(t,4)))
        t += 0.0015*(ext-t) - beta*int(u)*int(not fallo) + 0.18*int(puerta) + rng.uniform(-0.006,0.006)
    return registros


def medida(r):
    # Excluir variables de verdad-terreno y del escenario.
    return {k:v for k,v in r.items() if k not in ('conectado','fallo_real','t_real')}


class Central:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        for tabla in ('historico','telemetria','alarmas'):
            self.db.execute(f'CREATE TABLE {tabla}(sitio TEXT, seq INTEGER, dato TEXT, PRIMARY KEY(sitio,seq))')
        self.db.commit()

    def recibir(self, sitio, tipo, mensaje):
        if tipo == 'history':
            tabla, datos = 'historico', mensaje['records']
        elif tipo == 'alert':
            tabla, datos = 'alarmas', [mensaje['record']]
        elif tipo == 'telemetry':
            tabla, datos = 'telemetria', [mensaje]
        else:
            return
        with self.lock, self.db:
            self.db.executemany(f'INSERT OR IGNORE INTO {tabla} VALUES(?,?,?)',
                                [(sitio,d['seq'],codificar(d).decode()) for d in datos])

    def ids(self,sitio):
        with self.lock:
            return {r[0] for r in self.db.execute('SELECT seq FROM historico WHERE sitio=?',(sitio,))}

    def resumen(self, sitio):
        """Registros efectivamente almacenados, no valores del modelo."""
        with self.lock:
            out = {}
            for tabla in ('historico','telemetria','alarmas'):
                rows = self.db.execute(f'SELECT dato FROM {tabla} WHERE sitio=? ORDER BY seq',(sitio,)).fetchall()
                out[tabla] = [json.loads(d[0]) for d in rows]
            return out

    def close(self):
        with self.lock:
            self.db.close()


class Directo:
    """Modo de prueba sin red: NO valida MQTT."""
    def __init__(self, central, *args):
        self.central=central
    def online(self, sitio, valor):
        pass
    def enviar(self,sitio,tipo,obj):
        self.central.recibir(sitio,tipo,obj)
    def close(self):
        pass


class MQTT:
    """Clientes independientes, MQTT v5 y confirmación de persistencia.

    La sesión pública es solo una demostración con datos ficticios.
    Se aceptan únicamente payloads que el propio motor haya publicado.
    Esto evita interferencias accidentales, no sustituye autenticación/ACL.
    """
    def __init__(self, central, host, port, prefijo):
        import paho.mqtt.client as mqtt
        self.mqtt, self.central, self.host, self.port, self.prefijo = mqtt, central, host, port, prefijo
        self.nodos, self.ready, self.acks, self.esperado, self.activo = {}, {}, {}, {}, {}
        self.suscrito = threading.Event()
        self.lock = threading.Lock()
        self.enviados, self.recibidos, self.confirmados = set(), set(), set()
        self.log = []
        self.receptor = self._cliente('central')
        def conectar_central(c, userdata, flags, reason, properties):
            if reason == 0:
                c.subscribe([(f'{prefijo}/+/{t}',1) for t in ('history','alert','telemetry')])
        self.receptor.on_connect = conectar_central
        self.receptor.on_subscribe = lambda c,u,m,codes,p: self.suscrito.set() if all(not x.is_failure for x in codes) else None
        def recibir(c, userdata, msg):
            try:
                sitio,tipo=msg.topic.split('/')[-2:]
                key=(msg.topic,bytes(msg.payload))
                with self.lock:
                    if key not in self.enviados:
                        return
                obj=json.loads(msg.payload)
                self.central.recibir(sitio,tipo,obj)
                with self.lock:
                    if key not in self.recibidos:
                        self.recibidos.add(key)
                        r=obj.get('record',obj)
                        stamp=r.get('t_s',obj['records'][-1]['t_s'] if tipo=='history' else 0)
                        self.log.append((stamp,sitio,tipo,len(msg.payload)))
                    if tipo in ('history','alert'):
                        self.confirmados.add((sitio,obj['id']))
                if tipo in ('history','alert'):
                    c.publish(f'{prefijo}/{sitio}/ack',codificar({'id':obj['id']}),qos=1)
            except (ValueError, KeyError, TypeError, sqlite3.Error):
                # No se confirma un registro que no se ha podido guardar.
                return
        self.receptor.on_message = recibir
        try:
            self.receptor.connect(host,port,60)
            self.receptor.loop_start()
            if not self.suscrito.wait(8):
                raise RuntimeError('No se pudo suscribir el receptor central')
            for sitio in SITIOS:
                self.ready[sitio]=threading.Event()
                self.acks[sitio]=threading.Event()
                c=self._cliente(sitio)
                def conectar(c,userdata,flags,reason,properties,s=sitio):
                    if reason == 0:
                        c.subscribe(f'{prefijo}/{s}/ack',qos=1)
                def suscribir(c,userdata,mid,reason_codes,properties,s=sitio):
                    if all(not x.is_failure for x in reason_codes): self.ready[s].set()
                def ack(c,userdata,msg,s=sitio):
                    try:
                        ident=json.loads(msg.payload)['id']
                        with self.lock:
                            valid=(s,ident) in self.confirmados and ident==self.esperado.get(s)
                        if valid: self.acks[s].set()
                    except (ValueError, KeyError, TypeError):
                        pass
                c.on_connect, c.on_subscribe, c.on_message = conectar,suscribir,ack
                self.nodos[sitio]=c
                self.activo[sitio]=False
                self.online(sitio,True)
        except Exception:
            self.close()
            raise

    def _cliente(self, nombre):
        c=self.mqtt.Client(self.mqtt.CallbackAPIVersion.VERSION2,
                           client_id=f'pc-{uuid.uuid4().hex[:16]}-{nombre}',
                           protocol=self.mqtt.MQTTv5)
        c.connect_timeout=6
        if self.port==8883:
            import certifi
            c.tls_set_context(ssl.create_default_context(cafile=certifi.where()))
        return c

    def online(self,sitio,valor):
        if self.activo[sitio] == valor:
            return
        c=self.nodos[sitio]
        if valor:
            self.ready[sitio].clear()
            c.connect(self.host,self.port,60)
            c.loop_start()
            self.activo[sitio]=True
            if not self.ready[sitio].wait(8):
                raise RuntimeError(f'No se pudo conectar {sitio}')
        else:
            c.disconnect()
            c.loop_stop()
            self.activo[sitio]=False

    def enviar(self,sitio,tipo,obj):
        fiable=tipo in ('history','alert')
        topic=f'{self.prefijo}/{sitio}/{tipo}'
        payload=codificar(obj)
        if fiable:
            self.acks[sitio].clear()
        with self.lock:
            if fiable: self.esperado[sitio]=obj['id']
            self.enviados.add((topic,payload))
        info=self.nodos[sitio].publish(topic,payload,qos=int(fiable),retain=False)
        if info.rc != self.mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f'Publicación MQTT rechazada: {sitio}/{tipo}')
        info.wait_for_publish(timeout=8)
        if not info.is_published():
            raise RuntimeError('Publicación MQTT no completada')
        if fiable and not self.acks[sitio].wait(8):
            raise RuntimeError(f'No se recibió ACK de almacenamiento: {sitio}/{tipo}')

    def estadisticas(self):
        with self.lock:
            return len(self.enviados),len(self.recibidos),list(self.log)

    def close(self):
        for sitio,c in self.nodos.items():
            c.disconnect()
            c.loop_stop()
            self.activo[sitio]=False
        self.receptor.disconnect()
        self.receptor.loop_stop()


class Edge:
    def __init__(self, sitio, estrategia, path, transporte):
        self.sitio,self.estrategia,self.transporte=sitio,estrategia,transporte
        self.db=sqlite3.connect(path, check_same_thread=False)
        self.db.execute('CREATE TABLE medidas(seq INTEGER PRIMARY KEY,dato TEXT,confirmado INTEGER DEFAULT 0)')
        self.db.execute('CREATE TABLE alarmas(seq INTEGER PRIMARY KEY,dato TEXT,confirmado INTEGER DEFAULT 0)')
        self.ultimo_envio=-60
        self.ultimo_estado='normal'
        self.conectado=True
        self.contadores={k:[0,0] for k in ('telemetry','history','alert')}

    def enviar(self,tipo,obj):
        self.transporte.enviar(self.sitio,tipo,obj)
        self.contadores[tipo][0]+=1
        self.contadores[tipo][1]+=len(codificar(obj))

    def sincronizar(self):
        pendientes=self.db.execute('SELECT seq,dato FROM medidas WHERE confirmado=0 ORDER BY seq').fetchall()
        # Lotes pequeños para no crear mensajes de tamaño excesivo.
        for i in range(0,len(pendientes),90):
            lote=pendientes[i:i+90]
            self.enviar('history',{'id':f'h-{lote[0][0]}-{lote[-1][0]}','records':[json.loads(d) for _,d in lote]})
            with self.db:
                self.db.executemany('UPDATE medidas SET confirmado=1 WHERE seq=?',[(s,) for s,_ in lote])

    def avisos(self):
        for seq,dato in self.db.execute('SELECT seq,dato FROM alarmas WHERE confirmado=0 ORDER BY seq').fetchall():
            self.enviar('alert',{'id':f'a-{seq}','record':json.loads(dato)})
            with self.db:
                self.db.execute('UPDATE alarmas SET confirmado=1 WHERE seq=?',(seq,))

    def paso(self,r):
        dato=medida(r)
        cambio=r['estado']!=self.ultimo_estado
        with self.db:
            self.db.execute('INSERT INTO medidas(seq,dato) VALUES(?,?)',(r['seq'],codificar(dato).decode()))
            if cambio and r['estado']!='normal':
                self.db.execute('INSERT INTO alarmas(seq,dato) VALUES(?,?)',(r['seq'],codificar(dato).decode()))
        recupera=not self.conectado and r['conectado']
        if r['conectado']!=self.conectado:
            self.transporte.online(self.sitio,r['conectado'])
        self.conectado=r['conectado']
        if self.conectado:
            self.avisos()  # Prioridad ante históricos.
            intervalo=10 if self.estrategia=='periodica' or r['estado']!='normal' else 60
            if recupera or cambio or r['t_s']-self.ultimo_envio>=intervalo:
                self.enviar('telemetry',dato)
                self.ultimo_envio=r['t_s']
            if recupera or (r['t_s']+DT)%LOTE==0:
                self.sincronizar()
        self.ultimo_estado=r['estado']

    def cerrar(self):
        if self.conectado:
            self.avisos()
            self.sincronizar()
        self.db.close()


def evaluar(escenario,estrategia,trayectorias,raiz,host,port,sin_mqtt, instantaneas=None):
    carpeta=raiz/escenario/estrategia
    carpeta.mkdir(parents=True,exist_ok=True)
    for nombre in ('central','camara','vehiculo'):
        p=carpeta/f'{nombre}.db'
        if p.exists(): p.unlink()  # Solo bases de esta ejecución.
    central=Central(carpeta/'central.db')
    prefijo=f'coldchain/sim/{uuid.uuid4().hex}/{escenario}/{estrategia}'
    transporte=(Directo if sin_mqtt else MQTT)(central,host,port,prefijo)
    edges={s:Edge(s,estrategia,carpeta/f'{s}.db',transporte) for s in SITIOS}
    def capturar(k):
        if instantaneas is None:
            return
        for sitio, edge in edges.items():
            confirmados = len(central.ids(sitio))
            instantaneas[sitio].append(dict(
                generados=k+1, confirmados=confirmados,
                pendientes=k+1-confirmados,
                **{f'mensajes_{tipo}': n for tipo,(n,b) in edge.contadores.items()},
                **{f'bytes_{tipo}': b for tipo,(n,b) in edge.contadores.items()},
                bytes_total=sum(b for n,b in edge.contadores.values())))
    try:
        for k in range(DURACION//DT):
            for s in SITIOS:
                edges[s].paso(trayectorias[s][k])
            capturar(k)
        for e in edges.values(): e.cerrar()
        if instantaneas is not None:
            for sitio in SITIOS: instantaneas[sitio].pop()
            capturar(DURACION//DT-1)
        resultados=[]
        for s,e in edges.items():
            r=trayectorias[s]
            ids=central.ids(s)
            offline={x['seq'] for x in r if not x['conectado']}
            fallos=[x['t_s'] for x in r if x['fallo_real']]
            detectados=[x['t_s'] for x in r if x['anomalia'] and x['fallo_real']]
            fila=dict(escenario=escenario,estrategia=estrategia,recinto=s,
                      temperatura_max=round(max(x['t_real'] for x in r),2),
                      fuera_rango_s=sum(DT for x in r if not 2<=x['t_real']<=8),
                      compresor_activo_s=sum(DT for x in r if x['compresor']),
                      fallo_deteccion_s=(detectados[0]-fallos[0] if fallos and detectados else ''),
                      registros_generados=len(r),registros_centrales=len(ids),
                      registros_sin_conexion=len(offline),registros_recuperados=len(offline & ids))
            for tipo,(n,b) in e.contadores.items():
                fila[f'mensajes_{tipo}']=n
                fila[f'bytes_{tipo}']=b
            fila['mensajes_total']=sum(x[0] for x in e.contadores.values())
            fila['bytes_total']=sum(x[1] for x in e.contadores.values())
            resultados.append(fila)
            assert len(ids)==len(r),f'Faltan registros: {escenario}/{estrategia}/{s}'
        return resultados
    finally:
        transporte.close()
        central.close()


def guardar_csv(path, filas):
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(filas[0])); w.writeheader(); w.writerows(filas)


def graficas(raiz, datos, metricas):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    for esc,s in [('normal','camara'),('puerta','camara'),('fallo','vehiculo'),('conexion','vehiculo')]:
        r=datos[esc][s]; x=[d['t_s']/60 for d in r]
        fig,ax=plt.subplots(figsize=(8,3.8))
        ax.plot(x,[d['t1'] for d in r],label='Temperatura interior 1',linewidth=1.5)
        ax.plot(x,[d['t2'] for d in r],label='Temperatura interior 2',linewidth=1,alpha=.7)
        ax.axhline(2,linestyle='--',label='Límites 2–8 °C'); ax.axhline(8,linestyle='--',color=ax.lines[-1].get_color())
        if esc=='puerta': ax.axvspan(10,16,alpha=.16,label='Puerta abierta')
        if esc=='fallo': ax.axvspan(15,45,alpha=.16,label='Fallo simulado')
        if esc=='conexion': ax.axvspan(10,25,alpha=.16,label='Sin conexión')
        for i,d in enumerate(r):
            if d['estado']=='incidencia' and (i==0 or r[i-1]['estado']!='incidencia'):
                ax.axvline(x[i],linestyle=':',alpha=.7,label='Inicio de incidencia' if not any(z.get_label()=='Inicio de incidencia' for z in ax.lines) else '_nolegend_')
        ax.set(xlabel='Tiempo simulado (min)',ylabel='Temperatura (°C)',title=f'{esc.capitalize()} — {s}',xlim=(0,60))
        ax.grid(alpha=.2); ax.legend(fontsize=8,loc='best'); fig.tight_layout(); fig.savefig(raiz/f'temperatura_{esc}.png',dpi=180); plt.close(fig)
    for variable,nombre,ylabel in [('mensajes_telemetry','comparacion_mensajes','Mensajes de supervisión'),('bytes_total','comparacion_bytes','Carga útil total (kB)')]:
        fig,ax=plt.subplots(figsize=(8,3.8)); xs=list(range(len(ESCENARIOS)))
        for j,est in enumerate(ESTRATEGIAS):
            valores=[sum(d[variable] for d in metricas if d['escenario']==esc and d['estrategia']==est) / (1000 if variable=='bytes_total' else 1) for esc in ESCENARIOS]
            ax.bar([i+(j-.5)*.36 for i in xs],valores,width=.36,label=est.capitalize())
        ax.set_xticks(xs,ESCENARIOS); ax.set_ylabel(ylabel); ax.legend(); ax.grid(axis='y',alpha=.2); fig.tight_layout(); fig.savefig(raiz/f'{nombre}.png',dpi=180); plt.close(fig)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',default='127.0.0.1'); p.add_argument('--port',type=int,default=1883)
    p.add_argument('--salida',type=Path,default=Path('resultados'))
    p.add_argument('--sin-mqtt',action='store_true',help='Prueba lógica local sin broker ni validación de MQTT')
    args=p.parse_args(); args.salida.mkdir(parents=True,exist_ok=True)
    datos={esc:{s:trayectoria(esc,s) for s in SITIOS} for esc in ESCENARIOS}
    metricas=[]
    for esc in ESCENARIOS:
        for est in ESTRATEGIAS:
            print(f'Ejecutando {esc} / {est}...',flush=True)
            metricas.extend(evaluar(esc,est,datos[esc],args.salida,args.host,args.port,args.sin_mqtt))
    guardar_csv(args.salida/'metricas.csv',metricas)
    guardar_csv(args.salida/'trayectorias.csv',[dict(escenario=esc,recinto=s,**r) for esc in ESCENARIOS for s in SITIOS for r in datos[esc][s]])
    graficas(args.salida,datos,metricas)
    for esc in ESCENARIOS:
        a,b=[sum(d['mensajes_telemetry'] for d in metricas if d['escenario']==esc and d['estrategia']==est) for est in ESTRATEGIAS]
        c,d=[sum(x['bytes_total'] for x in metricas if x['escenario']==esc and x['estrategia']==est) for est in ESTRATEGIAS]
        print(f'{esc:9} | mensajes {a:4} -> {b:4} ({100*(1-b/a):.1f}% menos) | bytes totales {c} -> {d} ({100*(1-d/c):.1f}% menos)')
    print('Modo:', 'prueba lógica SIN MQTT' if args.sin_mqtt else 'MQTT real local')
    print('Resultados en:',args.salida.resolve())

if __name__=='__main__':
    main()
