"""Demostración MQTT en directo; no modifica los experimentos reproducibles."""
from pathlib import Path
import uuid
import atexit
import html
import gradio as gr
import plotly.graph_objects as go
from simular import Central, MQTT, Edge, DT, SITIOS, DURACION

HOST, PORT = 'broker.emqx.io', 8883
N = DURACION // DT

class LiveRun:
    def __init__(self, root, escenario, estrategia, datos, transport_factory=MQTT):
        self.escenario, self.estrategia, self.datos = escenario, estrategia, datos
        self.run_id = uuid.uuid4().hex
        self.prefijo = f'coldchain/sim/{self.run_id}/{escenario}/{estrategia}'
        self.folder = Path(root) / self.run_id
        self.folder.mkdir(parents=True, exist_ok=False)
        self.central = Central(self.folder/'central.db')
        self.transport = None
        self.edges = {}
        self.k = 0
        self.closed = False
        self.error = ''
        self.final = None
        try:
            self.transport = transport_factory(self.central, HOST, PORT, self.prefijo)
            self.edges = {s: Edge(s, estrategia, self.folder/f'{s}.db', self.transport) for s in SITIOS}
        except Exception:
            self.close()
            raise

    def avanzar(self, pasos):
        if self.closed: return
        try:
            for _ in range(max(1, int(pasos))):
                if self.k >= N: break
                for s in SITIOS:
                    self.edges[s].paso(self.datos[s][self.k])
                self.k += 1
                if self.k == N:
                    # Envío final (el último intervalo también cierra un lote).
                    for e in self.edges.values():
                        if e.conectado:
                            e.avisos(); e.sincronizar()
                    self.close()
                    break
        except Exception as exc:
            self.error = str(exc)
            self.close()

    def snapshot(self):
        if self.final is not None: return self.final
        estados = {}
        for s in SITIOS:
            e = self.edges[s]
            registros = self.central.resumen(s)
            adquiridos, confirmados = e.db.execute('SELECT COUNT(*), COALESCE(SUM(confirmado),0) FROM medidas').fetchone()
            alarmas_pendientes = e.db.execute('SELECT COUNT(*) FROM alarmas WHERE confirmado=0').fetchone()[0]
            estados[s] = dict(registros=registros, adquiridos=adquiridos, confirmados=confirmados,
                              pendientes=adquiridos-confirmados, alarmas_pendientes=alarmas_pendientes,
                              publicados=sum(n for n,b in e.contadores.values()),
                              bytes=sum(b for n,b in e.contadores.values()),
                              conectado=e.conectado,
                              recuperados=sum(not self.datos[s][r['seq']]['conectado'] for r in registros['historico']))
        _, recibidos, log = self.transport.estadisticas()
        return estados, recibidos, log

    def close(self):
        if self.closed: return
        self.closed = True
        try:
            if self.transport: self.transport.close()
            if len(self.edges)==len(SITIOS): self.final = self.snapshot()
        finally:
            for e in self.edges.values(): e.db.close()
            self.central.close()


def build_mqtt_tab(datos, root, labels, sites, clock):
    """Una sesión de demostración por instancia local de la aplicación."""
    run = None
    atexit.register(lambda: run.close() if run else None)
    empty = '<div class="pc-card"><p class="pc-muted">Sin mensajes recibidos.</p></div>'

    def chart(rows):
        fig = go.Figure()
        fig.add_hrect(y0=2,y1=8,fillcolor='#71ad92',opacity=.12,line_width=0,layer='below')
        for y in (2,8): fig.add_hline(y=y,line_dash='dash',line_color='#b12b41',line_width=1)
        for var, name, color in [('t1','Sensor 1','#245b8f'),('t2','Sensor 2','#00867e')]:
            fig.add_scatter(x=[r['t_s']/60 for r in rows],y=[r[var] for r in rows],name=name,mode='lines+markers',line=dict(color=color,width=2),marker=dict(size=3))
        ymax=max([9]+[max(r['t1'],r['t2'])+.5 for r in rows])
        fig.update_layout(height=250,margin=dict(l=40,r=12,t=12,b=40),paper_bgcolor='white',plot_bgcolor='white',font=dict(color='#172b40',size=11),legend=dict(orientation='h',y=1.02,x=0),xaxis=dict(title='Tiempo simulado (min)',range=[0,60],gridcolor='#e8eef4'),yaxis=dict(title='°C',range=[1,ymax],gridcolor='#e8eef4'),hovermode='x unified')
        return fig

    def card(s,d):
        rows=d['registros']['telemetria']
        r=rows[-1] if rows else None
        status=('Enlace habilitado' if d['conectado'] else 'Desconexión programada')
        estado=r['estado'] if r else None
        head=f'<div class="pc-card"><div class="pc-top"><span>{sites[s]}</span>'+ (f'<span class="pc-status {estado}">{estado.capitalize()}</span>' if estado else '')+'</div>'
        if r:
            head+=f'<div class="pc-temp">{(r["t1"]+r["t2"])/2:.2f} °C <small>última telemetría</small></div><p>Muestra recibida: {clock(r["t_s"])} · Puerta: {"abierta" if r["puerta"] else "cerrada"} · Compresor: {"activo" if r["compresor"] else "inactivo"}</p><p>Humedad: {r["humedad"]:.1f} % · Exterior: {r["exterior"]:.1f} °C</p>'
        else: head+='<p>Esperando primera telemetría recibida.</p>'
        return head+f'<p class="{"pc-ok" if d["conectado"] else "pc-off"}">{status}</p><div class="pc-net"><div><b>{d["adquiridos"]}</b><small>Adquiridos local</small></div><div><b>{d["confirmados"]}</b><small>ACK históricos</small></div><div><b>{d["pendientes"]}</b><small>Pendientes</small></div></div><p class="pc-muted">Registros de desconexión recuperados en central: {d["recuperados"]} · Alarmas pendientes: {d["alarmas_pendientes"]}</p></div>'

    def render(active=False, error=''):
        if run is None:
            return (gr.Timer(active=False), 'Sin sesión MQTT. '+html.escape(error), '', 0, empty,chart([]),empty,chart([]),empty,empty)
        d,recibidos,log=run.snapshot()
        pub=sum(x['publicados'] for x in d.values()); pending=sum(x['pendientes'] for x in d.values()); by=sum(x['bytes'] for x in d.values())
        text = ('Error: '+html.escape(run.error)) if run.error else ('Finalizado' if run.k==N else ('Detenido' if run.closed else ('Reproduciendo' if active else 'Preparado / pausado')))
        status=f'**{text}** · {labels[run.escenario]} · {run.estrategia} · {clock(run.k*DT)} / 60:00'
        net=f'<div class="pc-card"><h3>Comunicaciones reales</h3><div class="pc-grid"><div><small>Publicados por Edge</small><b>{pub}</b></div><div><small>Recibidos únicos en central</small><b>{recibidos}</b></div><div><small>Registros pendientes</small><b>{pending}</b></div></div><p>Carga útil publicada: {by/1000:.2f} kB · No incluye cabeceras ni ACK descendentes.</p><p class="pc-muted">Los mensajes de supervisión usan QoS 0; la recepción puede ser inferior. Históricos y alarmas usan QoS 1 + ACK de aplicación.</p></div>'
        entries=''.join(f'<div class="pc-event"><time>{clock(t)}</time><span><b>{sites[s]}</b> · {typ} · {size} B</span></div>' for t,s,typ,size in reversed(log[-80:]))
        events='<div class="pc-card"><h3>Recepción real en central</h3><div class="pc-events">'+(entries or '<p>Sin mensajes recibidos todavía.</p>')+'</div></div>'
        return (gr.Timer(active=active and not run.closed),status,run.prefijo+'/#',run.k,card('camara',d['camara']),chart(d['camara']['registros']['telemetria']),card('vehiculo',d['vehiculo']),chart(d['vehiculo']['registros']['telemetria']),net,events)

    def preparar(e, est):
        nonlocal run
        if run: run.close()
        run=None
        try: run=LiveRun(root,e,est,datos[e])
        except Exception as exc: return render(error=str(exc))
        return render()
    def play():
        return render(active=run is not None and not run.closed)
    def tick(speed):
        if run and not run.closed: run.avanzar(speed)
        return render(active=True)
    def stop():
        if run: run.close()
        return render()

    gr.Markdown('### MQTT real · EMQX público\nSolo datos ficticios. Primero prepara la sesión, copia el tópico en MQTTX Web y luego inicia. Los gráficos muestran exclusivamente telemetría recibida por el suscriptor central; durante la desconexión el valor remoto permanece desactualizado. No se permite saltar instantes en este modo.')
    with gr.Group(elem_classes=['panel']):
        with gr.Row():
            escenario=gr.Dropdown([(v,k) for k,v in labels.items()],value='fallo',label='Escenario (próxima sesión)')
            estrategia=gr.Radio([('Adaptativa','adaptativa'),('Periódica','periodica')],value='adaptativa',label='Estrategia (próxima sesión)')
            velocidad=gr.Dropdown([('×10 nominal',1),('×30 nominal',3),('×60 nominal',6)],value=3,label='Velocidad máxima')
        with gr.Row():
            prep=gr.Button('Preparar sesión MQTT',variant='primary'); start=gr.Button('▶ Reproducir / continuar'); pause=gr.Button('Pausar'); end=gr.Button('Detener y cerrar')
        state=gr.Markdown('Sin sesión MQTT.')
        topic=gr.Textbox(label='Tópico para MQTTX Web (suscripción)',interactive=False)
        progress=gr.Slider(0,N,value=0,step=1,label='Intervalos completados (10 s simulados)',interactive=False)
        timer=gr.Timer(1,active=False)
    with gr.Row():
        with gr.Column(elem_classes=['panel']): c=gr.HTML(empty); cp=gr.Plot(chart([]),show_label=False)
        with gr.Column(elem_classes=['panel']): v=gr.HTML(empty); vp=gr.Plot(chart([]),show_label=False)
    with gr.Row():
        with gr.Column(elem_classes=['panel']): net=gr.HTML(empty)
        with gr.Column(elem_classes=['panel']): events=gr.HTML(empty)
    gr.Markdown('Los experimentos completos y comparables se conservan en el modo local. Las bases de esta sesión MQTT se guardan por separado en `resultados/mqtt_real/`. Si falla Internet o el broker, se detiene la prueba y se conservan los datos ya adquiridos. El broker es compartido y no autentica a los usuarios; no usar datos reales.')
    outs=[timer,state,topic,progress,c,cp,v,vp,net,events]
    opts=dict(concurrency_id='mqtt_live',concurrency_limit=1,show_progress='hidden')
    prep.click(preparar,[escenario,estrategia],outs,**opts)
    start.click(play,None,outs,**opts)
    pause.click(lambda: render(False),None,outs,**opts)
    end.click(stop,None,outs,**opts)
    timer.tick(tick,velocidad,outs,**opts)
