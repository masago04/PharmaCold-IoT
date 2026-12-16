"""PharmaCold IoT: simulación local reproducible y demostración MQTT pública."""
from pathlib import Path
import gradio as gr
import plotly.graph_objects as go
from mqtt_live import build_mqtt_tab
from simular import (DT, DURACION, SITIOS, ESCENARIOS, ESTRATEGIAS,
                     trayectoria, evaluar, guardar_csv, graficas)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'resultados'
N = DURACION // DT
LABELS = {'normal':'E1 · Funcionamiento normal', 'puerta':'E2 · Apertura prolongada',
          'fallo':'E3 · Fallo frigorífico', 'conexion':'E4 · Pérdida de conectividad'}
SITES = {'camara':'Cámara frigorífica', 'vehiculo':'Vehículo frigorífico'}
DESC = {'normal':'Ambos recintos operan sin incidencias.',
        'puerta':'Apertura de la cámara entre los minutos 10 y 16.',
        'fallo':'Pérdida de capacidad frigorífica del vehículo entre los minutos 15 y 45.',
        'conexion':'Desconexión exterior del vehículo entre los minutos 10 y 25.'}

def ejecutar():
    """Ejecuta el mismo motor y conserva instantáneas de sus contadores reales."""
    OUT.mkdir(exist_ok=True)
    datos={e:{s:trayectoria(e,s) for s in SITIOS} for e in ESCENARIOS}
    snapshots={}; metricas=[]
    for e in ESCENARIOS:
        snapshots[e]={}
        for est in ESTRATEGIAS:
            snap={s:[] for s in SITIOS}
            metricas.extend(evaluar(e,est,datos[e],OUT,'127.0.0.1',1883,True,snap))
            snapshots[e][est]=snap
    guardar_csv(OUT/'metricas.csv',metricas)
    guardar_csv(OUT/'trayectorias.csv',[dict(escenario=e,recinto=s,**r) for e in ESCENARIOS for s in SITIOS for r in datos[e][s]])
    graficas(OUT,datos,metricas)
    return datos,snapshots,metricas

CSS = '''
.gradio-container {max-width:1260px !important; background:#eef3f8 !important; margin:auto !important; color:#172b40 !important;}
#cabecera {background:#142c45;color:white;padding:23px 26px;border-radius:12px;}
#cabecera h1 {color:white;margin:0;font-size:26px;} #cabecera p{color:#c5d8e9;margin:6px 0 0;}
.panel {background:white !important;border:1px solid #dce5ed !important;border-radius:12px !important;padding:13px !important;}
.pc-card {color:#172b40;background:white;padding:5px 5px 0;font:14px/1.45 system-ui,sans-serif;}
.pc-top {display:flex;justify-content:space-between;align-items:center;gap:6px;font-weight:700;font-size:16px;}
.pc-status {font-size:12px;padding:4px 10px;border-radius:20px;}
.normal{background:#e2f5ee;color:#126447}.riesgo{background:#fff0d6;color:#885000}.incidencia{background:#ffe5e9;color:#a62339}
.pc-temp{font-size:36px;font-weight:720;letter-spacing:-1px;margin:12px 0 2px;}.pc-temp small{font-size:14px;color:#60748a;letter-spacing:0;font-weight:400}
.pc-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;margin:12px 0;}.pc-grid div{background:#f4f7fa;border-radius:7px;padding:8px;}.pc-grid b{display:block;font-size:15px;}.pc-grid small,.pc-muted{font-size:11px;color:#60748a;}
.pc-net{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;text-align:center;border-top:1px solid #dce5ed;padding-top:10px;}.pc-net b{display:block;font-size:17px;}.pc-net small{font-size:11px;color:#60748a;}
.pc-track{background:#e8eef4;border-radius:4px;height:13px;overflow:hidden;}.pc-bar{height:100%;border-radius:4px;}.pc-line{display:grid;grid-template-columns:95px 1fr 85px;gap:9px;align-items:center;font-size:12px;margin:7px 0;}.pc-line strong{text-align:right;font-size:12px;}
.pc-events{height:245px;overflow:auto;}.pc-event{display:grid;grid-template-columns:52px 1fr;gap:10px;padding:8px 0;border-bottom:1px solid #dce5ed;font-size:13px;}.pc-event time{color:#60748a;}.pc-card h3{margin:0 0 8px;font-size:17px;}.pc-ok{color:#08724e}.pc-off{color:#b12b41}
'''

def clock(s):
    return f'{int(s)//60:02d}:{int(s)%60:02d}'

def tarjeta(s,r,c):
    estado=r['estado']; net='En línea' if r['conectado'] else 'Sin conexión'
    comp='Activo' if r['compresor'] else 'Inactivo'
    if r['fallo_real']: comp += ' · fallo sim.'
    values=[('Sensor 1',f"{r['t1']:.2f} °C"),('Sensor 2',f"{r['t2']:.2f} °C"),('Humedad',f"{r['humedad']:.1f} %"),('Exterior',f"{r['exterior']:.0f} °C"),('Puerta','Abierta' if r['puerta'] else 'Cerrada'),('Compresor',comp)]
    mini=''.join(f'<div><small>{k}</small><b>{v}</b></div>' for k,v in values)
    return f'''<div class="pc-card"><div class="pc-top"><span>{SITES[s]}</span><span class="pc-status {estado}">{estado.capitalize()}</span></div>
    <div class="pc-temp">{(r['t1']+r['t2'])/2:.2f} °C <small>media interior</small></div>
    <span class="{'pc-ok' if r['conectado'] else 'pc-off'}">● {net}</span> <span class="pc-muted"> · Adquisición cada 10 s</span>
    <div class="pc-grid">{mini}</div><div class="pc-net"><div><b>{c['generados']}</b><small>Adquiridos</small></div><div><b>{c['confirmados']}</b><small>Confirmados</small></div><div><b>{c['pendientes']}</b><small>Pendientes</small></div></div></div>'''

def grafico(e,s,k,datos):
    r=datos[e][s]; parcial=r[:k+1]; x=[p['t_s']/60 for p in parcial]
    fig=go.Figure()
    fig.add_hrect(y0=2,y1=8,fillcolor='#71ad92',opacity=.12,line_width=0,layer='below')
    for y in (2,8): fig.add_hline(y=y,line_dash='dash',line_color='#b12b41',line_width=1)
    event={'puerta':('camara',10,16,'#c69a50'), 'fallo':('vehiculo',15,45,'#c96868'), 'conexion':('vehiculo',10,25,'#5389b5')}.get(e)
    if event and event[0]==s: fig.add_vrect(x0=event[1],x1=event[2],fillcolor=event[3],opacity=.12,line_width=0,layer='below')
    for var,name,color in [('t1','Sensor 1','#245b8f'),('t2','Sensor 2','#00867e')]:
        fig.add_scatter(x=x,y=[p[var] for p in parcial],name=name,mode='lines+markers' if k==0 else 'lines',line=dict(color=color,width=2))
    ymax=max(9,max(max(p['t1'],p['t2']) for p in r)+.5)
    fig.update_layout(height=250,margin=dict(l=40,r=12,t=12,b=40),paper_bgcolor='white',plot_bgcolor='white',font=dict(color='#172b40',size=11),legend=dict(orientation='h',y=1.02,x=0),xaxis=dict(title='Tiempo (min)',range=[0,60],gridcolor='#e8eef4'),yaxis=dict(title='°C',range=[1,ymax],gridcolor='#e8eef4'),hovermode='x unified')
    return fig

def comparacion(e,k,snaps,metricas):
    def total(est,var): return sum(snaps[e][est][s][k][var] for s in SITIOS)
    def final(est,var): return sum(m[var] for m in metricas if m['escenario']==e and m['estrategia']==est)
    html='<div class="pc-card"><h3>Comparación de comunicaciones</h3><span class="pc-muted">Ambos recintos · acumulado hasta el instante seleccionado</span>'
    for var,label in [('mensajes_telemetry','Mensajes de supervisión'),('bytes_total','Carga útil total (kB)')]:
        p,a=[total(est,var) for est in ESTRATEGIAS]; maxval=max(p,a,1); factor=1000 if var=='bytes_total' else 1
        html+=f'<p><b>{label}</b></p>'
        for name,val,color in [('Periódica',p,'#8799ac'),('Adaptativa',a,'#245b8f')]:
            txt=f'{val/factor:.2f}' if factor==1000 else str(val)
            html+=f'<div class="pc-line"><span>{name}</span><div class="pc-track"><div class="pc-bar" style="width:{100*val/maxval:.2f}%;background:{color}"></div></div><strong>{txt}</strong></div>'
        fp,fa=[final(est,var) for est in ESTRATEGIAS]
        html+=f'<p class="pc-muted">Reducción acumulada: {100*(1-a/p) if p else 0:.1f} % · Al final: {100*(1-fa/fp) if fp else 0:.1f} %</p>'
    return html+'</div>'

def eventos(e,est,k,datos,snaps):
    events=[]
    for s in SITIOS:
        rows=datos[e][s]; cs=snaps[e][est][s]
        for i in range(k+1):
            r=rows[i]; prev=rows[i-1] if i else None; c=cs[i]; pc=cs[i-1] if i else None
            for key,yes,no in [('puerta','Puerta abierta','Puerta cerrada'),('fallo_real','Inicio de fallo simulado','Fin de fallo simulado'),('conectado','Conexión recuperada','Conexión interrumpida')]:
                if prev and r[key]!=prev[key]: events.append((r['t_s'],s,yes if r[key] else no))
            if prev and r['estado']!=prev['estado']: events.append((r['t_s'],s,'Estado: '+r['estado']))
            if c['confirmados']>(pc['confirmados'] if pc else 0): events.append((r['t_s'],s,f"Sincronización: +{c['confirmados']-(pc['confirmados'] if pc else 0)} registros"))
    events.sort(reverse=True)
    rows=''.join(f'<div class="pc-event"><time>{clock(t)}</time><span><b>{SITES[s]}</b> · {v}</span></div>' for t,s,v in events)
    return '<div class="pc-card"><h3>Registro de eventos</h3><div class="pc-events">'+(rows or '<p class="pc-muted">No se han producido eventos.</p>')+'</div></div>'

def build_app():
    datos,snaps,metricas=ejecutar()
    def render(e,est,k):
        k=max(0,min(N-1,int(k)))
        return (f'<b>Tiempo simulado: {clock((k+1)*DT)} / 60:00</b> · última muestra: {clock(k*DT)} · {DESC[e]}',
                tarjeta('camara',datos[e]['camara'][k],snaps[e][est]['camara'][k]),grafico(e,'camara',k,datos),
                tarjeta('vehiculo',datos[e]['vehiculo'][k],snaps[e][est]['vehiculo'][k]),grafico(e,'vehiculo',k,datos),
                comparacion(e,k,snaps,metricas),eventos(e,est,k,datos,snaps))
    initial=render('fallo','adaptativa',0)
    with gr.Blocks(title='PharmaCold IoT',analytics_enabled=False) as demo:
        gr.HTML('<div id="cabecera"><h1>❄ PharmaCold IoT</h1><p>Supervisión de la cadena de frío farmacéutica</p></div>')
        with gr.Tab("Simulación local"):
            with gr.Group(elem_classes=['panel']):
                with gr.Row():
                    scenario=gr.Dropdown([(v,k) for k,v in LABELS.items()],value='fallo',label='Escenario',interactive=True,scale=3)
                    strategy=gr.Radio([('Adaptativa','adaptativa'),('Periódica','periodica')],value='adaptativa',label='Estrategia',scale=2)
                    speed=gr.Dropdown([('×10',1),('×60',6),('×120',12)],value=6,label='Velocidad',scale=1)
                with gr.Row():
                    play=gr.Button('▶ Reproducir',variant='primary'); pause=gr.Button('Pausar'); reset=gr.Button('Reiniciar'); end=gr.Button('Ver final')
                seek=gr.Slider(0,N-1,value=0,step=1,precision=0,label='Muestra (cada 10 segundos)',interactive=True)
                time_label=gr.HTML(initial[0]); timer=gr.Timer(1,active=False)
            with gr.Row():
                with gr.Column(elem_classes=['panel']):
                    cam=gr.HTML(initial[1]); cp=gr.Plot(initial[2],show_label=False)
                with gr.Column(elem_classes=['panel']):
                    veh=gr.HTML(initial[3]); vp=gr.Plot(initial[4],show_label=False)
            with gr.Row():
                with gr.Column(elem_classes=['panel']): comparison=gr.HTML(initial[5])
                with gr.Column(elem_classes=['panel']): log=gr.HTML(initial[6])
            gr.Markdown('**Alcance:** reproducción acelerada de los resultados calculados por Python al iniciar la aplicación. Los contadores proceden del motor Edge y de SQLite; no se mide tráfico de red real.')
            with gr.Accordion('Resultados para la memoria',open=False):
                gr.File(value=[str(OUT/f) for f in ('metricas.csv','trayectorias.csv','temperatura_normal.png','temperatura_puerta.png','temperatura_fallo.png','temperatura_conexion.png','comparacion_mensajes.png','comparacion_bytes.png')],file_count='multiple',label='CSV y figuras generados por Python',interactive=False)
            outs=[time_label,cam,cp,veh,vp,comparison,log]; inp=[scenario,strategy,seek]
            def jump(e,est,k): return (k,gr.Timer(active=False),*render(e,est,k))
            def tick(e,est,k,sp):
                k=min(N-1,int(k)+int(sp)); return (k,gr.Timer(active=k<N-1),*render(e,est,k))
            def start(e,est,k):
                k=0 if int(k)>=N-1 else int(k);return (k,gr.Timer(active=True),*render(e,est,k))
            opts=dict(concurrency_id='ui',concurrency_limit=1,show_progress='hidden')
            scenario.change(lambda e,est:jump(e,est,0),[scenario,strategy],[seek,timer,*outs],**opts)
            strategy.change(render,inp,outs,**opts)
            seek.input(render,inp,outs,**opts)
            play.click(start,inp,[seek,timer,*outs],**opts)
            pause.click(lambda:gr.Timer(active=False),None,timer,**opts)
            reset.click(lambda e,est:jump(e,est,0),[scenario,strategy],[seek,timer,*outs],**opts)
            end.click(lambda e,est:jump(e,est,N-1),[scenario,strategy],[seek,timer,*outs],**opts)
            timer.tick(tick,[scenario,strategy,seek,speed],[seek,timer,*outs],**opts)
        with gr.Tab("MQTT real"):
            build_mqtt_tab(datos, OUT / "mqtt_real", LABELS, SITES, clock)
    return demo

if __name__=='__main__':
    build_app().queue().launch(server_name='127.0.0.1',share=False,theme=gr.themes.Soft(),css=CSS,inbrowser=True)
