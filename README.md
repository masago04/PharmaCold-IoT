# PharmaCold IoT

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![IoT](https://img.shields.io/badge/IoT-Edge%20Computing-green)
![MQTT](https://img.shields.io/badge/MQTT-5.0-purple)
![Gradio](https://img.shields.io/badge/Gradio-Interface-orange)
![SQLite](https://img.shields.io/badge/Database-SQLite-blue)

Diseño y simulación de un sistema IoT distribuido para la supervisión, trazabilidad y gestión inteligente de la cadena de frío farmacéutica.

Proyecto desarrollado para la asignatura de **Internet de las Cosas (IoT)** del Máster Universitario en Inteligencia Computacional e Internet de las Cosas de la Universidad de Córdoba.

## Descripción

PharmaCold IoT propone una arquitectura IoT distribuida orientada a la monitorización y gestión de medicamentos termolábiles durante su almacenamiento y transporte.

La solución combina dispositivos de adquisición, controladores frigoríficos, procesamiento en el borde (Edge Computing) y una plataforma centralizada de supervisión.

El proyecto presta especial atención a la detección temprana de anomalías, la continuidad operativa ante interrupciones de conectividad y la optimización de las comunicaciones mediante una estrategia de transmisión adaptativa.

Este repositorio contiene una pequeña demo para visualizar las principales funcionalidades de la arquitectura propuesta.

## Objetivos

- Monitorizar las condiciones ambientales de los recintos frigoríficos.
- Simular la regulación automática de la refrigeración.
- Detectar situaciones de riesgo y anomalías térmicas.
- Adaptar la frecuencia de transmisión al estado térmico.
- Mantener la adquisición y el almacenamiento local durante interrupciones de conectividad.
- Recuperar los registros pendientes tras una desconexión.
- Evaluar la eficiencia de las comunicaciones.
- Proporcionar una interfaz interactiva de supervisión.

## Arquitectura general

La arquitectura del sistema se basa en los siete niveles del modelo de referencia del IoT World Forum.

El escenario completo contempla cuatro cámaras frigoríficas y seis vehículos destinados al transporte de medicamentos.

<p align="center">
  <img src="./docs/img/arquitectura_general.png"
       alt="Arquitectura general de PharmaCold IoT"
       width="800">
</p>

## Prueba de concepto

Para evaluar el comportamiento de la arquitectura propuesta se simulan dos recintos frigoríficos:

- Una cámara frigorífica fija.
- Un vehículo frigorífico.

Cada recinto incorpora sensores virtuales de temperatura, humedad y apertura de puertas, un controlador frigorífico y una pasarela Edge.

La aplicación dispone de dos modalidades defuncionamiento:

| Modalidad | Descripción |
|---|---|
| Simulación local | Evaluación reproducible de los algoritmos sin necesidad de conexión a Internet. |
| MQTT real | Intercambio real de mensajes entre las pasarelas virtuales y la plataforma central mediante un broker MQTT externo. |

<p align="center">
  <img src="./docs/img/arquitectura_demo.png"
       alt="Arquitectura de la prueba de concepto"
       width="750">
</p>

## Tecnologías utilizadas

| Tecnología | Función |
|---|---|
| Python | Motor de simulación y procesamiento Edge. |
| Gradio | Interfaz web interactiva. |
| MQTT 5.0 | Intercambio de mensajes. |
| Eclipse Paho | Clientes MQTT. |
| EMQX Public Broker | Broker MQTT externo. |
| MQTTX Web | Verificación externa de mensajes. |
| SQLite | Almacenamiento local y central. |
| Plotly | Visualización interactiva. |
| Matplotlib | Generación de gráficas experimentales. |

## Estructura del repositorio

```text
PharmaCold-IoT/
├── app.py
├── simular.py
├── mqtt_live.py
├── requirements.txt
├── README.md
├── .gitignore
└── docs/
    ├── Memoria.pdf
    ├── img/
    └── resultados/
```

- `app.py`: interfaz interactiva de supervisión y reproducción de experimentos.
- `simular.py`: modelo térmico, procesamiento local, almacenamiento, estrategias de transmisión y cálculo de métricas.
- `mqtt_live.py`: gestión de las sesiones MQTT reales y visualización de los mensajes recibidos.
- `requirements.txt`: dependencias necesarias.
- `docs/`: memoria, diagramas, capturas y resultados experimentales de referencia.

## Instalación

Se recomienda utilizar Python 3.10–3.13 y un entorno virtual independiente.

Una vez descargado o clonado el repositorio, ejecutar los siguientes comandos desde su directorio raíz.

### Linux / WSL

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Ejecución

### Interfaz interactiva

En Linux:

```bash
python app.py
```

En Windows:

```powershell
.\.venv\Scripts\python.exe app.py
```

La aplicación se ejecutará localmente mediante Gradio.

Acceder a la dirección indicada en la terminal, normalmente:

http://127.0.0.1:7860

<p align="center">
  <img src="./docs/img/interfaz_gradio.png"
       alt="Interfaz de supervisión PharmaCold IoT"
       width="800">
</p>

### Simulación mediante terminal

También es posible ejecutar los experimentos sin utilizar la interfaz gráfica:

```bash
python simular.py --sin-mqtt --salida resultados
```

Los resultados se almacenarán automáticamente en el directorio `resultados/`.

## Escenarios de experimentación

Se contemplan cuatro escenarios, con una duración simulada de 60 minutos y un periodo de adquisición
de 10 segundos.

| Escenario | Descripción |
|---|---|
| E1. Funcionamiento normal | Ambos recintos mantienen condiciones térmicas normales. |
| E2. Apertura prolongada | Apertura de la puerta de la cámara entre los minutos 10 y 16. |
| E3. Fallo frigorífico | Pérdida de capacidad frigorífica del vehículo entre los minutos 15 y 45. |
| E4. Pérdida de conectividad | Desconexión exterior del vehículo entre los minutos 10 y 25. |

Cada escenario se evalúa mediante dos estrategias de transmisión, obteniendo un total de ocho experimentos reproducibles.

## Estrategias de comunicación

### Transmisión periódica

La información de supervisión se transmite cada 10 segundos, siempre que exista conectividad, independientemente del estado térmico.

### Transmisión adaptativa

La frecuencia de transmisión se adapta al estado térmico del recinto.

| Estado | Condición | Transmisión |
|---|---|---|
| Normal | Condiciones térmicas estables. | Cada 60 segundos. |
| Riesgo | Temperaturas próximas a los límites o apertura prolongada. | Cada 10 segundos y aviso al entrar en el estado. |
| Incidencia | Desviación térmica o anomalía frigorífica. | Alarma al entrar en el estado y supervisión cada 10 segundos. |

En ambas estrategias se mantiene la adquisición local cada 10 segundos. Los registros históricos se conservan localmente y se transmiten de forma agrupada cada 15 minutos o tras recuperar la conectividad.

De esta manera se reduce el tráfico de supervisión sin renunciar a la conservación de los registros.

## Comunicaciones MQTT reales

La aplicación permite establecer comunicaciones reales mediante el broker público de EMQX.

| Parámetro | Valor |
|---|---|
| Broker | broker.emqx.io |
| Puerto MQTT/TLS | 8883 |
| Protocolo | MQTT 5.0 |
| Cifrado | TLS |
| Formato de mensajes | JSON |

Para ejecutar una sesión:

1. Acceder a la pestaña **MQTT real**.
2. Seleccionar el escenario y la estrategia.
3. Pulsar **Preparar sesión MQTT**.
4. Pulsar **Reproducir / continuar**.
5. Supervisar los mensajes publicados y recibidos.

<p align="center">
  <img src="./docs/img/interfaz_mqtt.png"
       alt="Supervisión de las comunicaciones MQTT"
       width="800">
</p>

### Verificación mediante MQTTX Web

Se puede utilizar un cliente externo para comprobar la recepción real de mensajes:

https://mqttx.app/web-client

Configurar una conexión con los siguientes parámetros:

| Parámetro | Valor |
|---|---|
| Protocolo | WSS |
| Host | broker.emqx.io |
| Puerto | 8084 |
| Path | /mqtt |
| Usuario y contraseña | Vacíos |

Utilizar un identificador de cliente único y suscribirse al tópico generado por Gradio antes de iniciar la reproducción.

Los mensajes se organizan en diferentes tópicos:

| Tópico relativo | Información |
|---|---|
| telemetry | Telemetría de supervisión. |
| alert | Avisos de riesgo e incidencia. |
| history | Registros históricos. |
| ack | Confirmaciones de almacenamiento. |

Cada sesión dispone de un identificador único para diferenciar sus mensajes de otras ejecuciones.

<p align="center">
  <img src="./docs/img/mqttx.png"
       alt="Verificación de mensajes mediante MQTTX Web"
       width="800">
</p>

## Resultados experimentales

La evaluación permite comparar las estrategias periódica y adaptativa en términos de:

- Evolución de la temperatura.
- Tiempo fuera del intervalo de conservación.
- Detección de anomalías frigoríficas.
- Número de mensajes de supervisión.
- Volumen de carga útil transmitida.
- Registros recuperados tras desconexiones.

### Detección de anomalías

<p align="center">
  <img src="./docs/resultados/temperatura_fallo.png"
       alt="Evolución térmica durante un fallo frigorífico"
       width="700">
</p>

### Comparación de las estrategias de comunicación

<p align="center">
  <img src="./docs/resultados/comparacion_mensajes.png"
       alt="Comparación del número de mensajes"
       width="700">
</p>

<p align="center">
  <img src="./docs/resultados/comparacion_bytes.png"
       alt="Comparación de la carga útil transmitida"
       width="700">
</p>

Los resultados muestran que la estrategia adaptativa permite reducir las comunicaciones de supervisión, manteniendo los registros necesarios para la trazabilidad térmica.

Los resultados completos pueden consultarse en:

- [Métricas experimentales](./docs/resultados/metricas.csv)
- [Trayectorias simuladas](./docs/resultados/trayectorias.csv)

## Alcance y limitaciones

El proyecto constituye una prueba de concepto académica.

Los dispositivos físicos y su comportamiento térmico se representan mediante simulación. El intercambio de mensajes MQTT se realiza mediante comunicaciones reales a través de Internet.

La prueba no permite validar la autonomía energética, la exactitud de los sensores físicos, la cobertura celular ni las latencias de una instalación real.

La trazabilidad individual de los lotes farmacéuticos forma parte del diseño arquitectónico, pero no se implementa completamente en la simulación.

Las métricas de comunicaciones corresponden a la carga útil de los mensajes, sin incluir todas las cabeceras y sobrecargas de los protocolos.

El broker MQTT utilizado es público y compartido, por lo que únicamente deben transmitirse datos ficticios. No constituye una infraestructura de producción.

## Memoria técnica

La memoria recoge la definición de requisitos, la clasificación del sistema, el diseño de los siete niveles arquitectónicos, la selección de tecnologías, la estimación económica, la normativa aplicable y la evaluación experimental.

**[Consultar memoria completa (PDF)](./docs/Memoria.pdf)**

## Autor

**Mario Sánchez Gómez**

Máster Universitario en Inteligencia Computacional e Internet de las Cosas.

Universidad de Córdoba — Curso 2026/2027.
