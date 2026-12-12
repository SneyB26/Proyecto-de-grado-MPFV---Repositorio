"""Función Lambda del monitoreo fotovoltaico (MPFV).

El mismo código sirve para los tres sistemas (local, USA e India). Lo que cambia entre ellos
viene en el paquete del modelo que genera la celda 8 de los notebooks de modelado, y cada
imagen de Docker lleva el paquete de un sistema. Con cada archivo diario se hace lo mismo que
en la celda 9:
  1. Con las variables medidas ese día se estima lo que debió producir el sistema y se calculan
     los indicadores operativos (estado, limpieza, mantenimiento y vida útil).
  2. Si existe el pronóstico publicado el día anterior, se compara con la potencia real.
  3. Con el día recibido se pronostica la curva del día siguiente.
Cada día queda marcado con su uso en el modelado: entrenamiento, prueba o referencia (no usado).

Rutas de API Gateway (la misma URL para los tres sistemas):
  POST /infer   {"file": "Data/Local/dia_AAAA-MM-DD.csv"}   procesa un día guardado en S3
                {"datos": [...], "fecha": "AAAA-MM-DD"}      procesa las mediciones enviadas
  GET  /data    ?sistema=local|usa|india                    historial de un sistema
  GET  /latest  ?sistema=local|usa|india                    último día procesado de un sistema
Si existe la variable de entorno CLAVE_INFERENCIA, POST /infer exige la misma clave en el
encabezado x-api-key; las consultas GET siguen abiertas para la página y la ESP32.
"""
import base64
import hmac
import io
import json
import os
import pickle
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import boto3
import numpy as np
import pandas as pd
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError
from sklearn.base import clone
from sklearn.metrics import mean_squared_error, r2_score

# CARGA DEL MODELO
with open("/var/task/modelo_fv.pkl", "rb") as f:
    paquete = pickle.load(f)

config = paquete["config"]
metadata = paquete["metadata"]
estimacion = config["estimacion"]
indicadores = config["indicadores"]

PREFIJO = metadata["prefijo"]                  # local, usa o india
DEVICE_ID = f"FV_{PREFIJO.upper()}"            # clave de partición del sistema en DynamoDB
CLAVE_SISTEMA = "SISTEMA"                      # registro con la descripción del sistema, no es un día
PASO_HORAS = config["resolucion_minutos"] / 60
HORAS = np.linspace(*config["VENTANA_SOLAR"], config["n_points_day"])
ALGORITMOS_CON_PESOS = ("Extra Trees", "Random Forest", "Gradient Boosting")

# AWS: el mismo bucket y la misma tabla para los tres sistemas
BUCKET = os.environ.get("BUCKET", "modelo-fv-randomfores-barrios")
TABLA_DYNAMODB = os.environ.get("TABLA_DYNAMODB", "fv_predictions")
# Clave opcional de POST /infer; sin la variable de entorno, la ruta queda abierta como antes
CLAVE_INFERENCIA = os.environ.get("CLAVE_INFERENCIA", "")

dynamodb = boto3.resource("dynamodb")
tabla = dynamodb.Table(TABLA_DYNAMODB)
s3 = boto3.client("s3")


class ErrorDeDatos(Exception):
    """Error en la solicitud o en el archivo diario: se responde con 400, no es una falla de la Lambda."""


# RESPUESTA HTTP Y CONVERSIONES PARA DYNAMODB
def respuesta_http(cuerpo, estado=200):
    return {
        "statusCode": estado,
        "headers": {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "*",
            "Content-Type": "application/json"
        },
        "body": json.dumps(cuerpo)
    }


def a_dynamodb(valor):
    """DynamoDB no acepta float ni NaN: los números pasan a Decimal y los NaN a None."""
    if isinstance(valor, dict):
        return {clave: a_dynamodb(v) for clave, v in valor.items()}
    if isinstance(valor, (list, tuple, np.ndarray)):
        return [a_dynamodb(v) for v in valor]
    if isinstance(valor, (bool, np.bool_)):
        return bool(valor)
    if isinstance(valor, (int, float, np.integer, np.floating)):
        return Decimal(str(round(float(valor), 4))) if np.isfinite(valor) else None
    return valor


def decimal_a_float(valor):
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, list):
        return [decimal_a_float(v) for v in valor]
    if isinstance(valor, dict):
        return {clave: decimal_a_float(v) for clave, v in valor.items()}
    return valor


# DESCRIPCIÓN DEL SISTEMA Y LECTURA DE DYNAMODB
def info_sistema():
    """Lo que la página necesita para mostrar el sistema. Se guarda junto a sus días, así la página
    puede mostrar cualquier sistema aunque la imagen cargada en la Lambda sea la de otro."""
    centro, sigma = indicadores["centro"], indicadores["sigma"]
    return {
        "device_id": DEVICE_ID,
        "date": CLAVE_SISTEMA,
        "prefijo": PREFIJO,
        "nombre": metadata["sistema"],
        "unidad_potencia": config["unidad_potencia"],
        "horas": [f"{int(h):02d}:{round(h % 1 * 60):02d}" for h in HORAS],
        "pronostico": f"{config['algoritmo']} | {config['estrategia']}",
        "estimacion": f"{estimacion['algoritmo']} | {estimacion['estrategia']}",
        "variables_estimacion": estimacion["variables"],
        "variables_requeridas": config["variables_requeridas"],
        "centro": centro,
        "sigma": sigma,
        # Límites del índice de desempeño (100 % = centro de la relación energía real / estimada)
        "limite_advertencia": (centro - indicadores["sigmas_advertencia"] * sigma) / centro * 100,
        "limite_accion": (centro - indicadores["sigmas_accion"] * sigma) / centro * 100,
        "limite_sobreproduccion": (centro + indicadores["sigmas_advertencia"] * sigma) / centro * 100,
        "irradiacion_minima": indicadores["irradiacion_minima"],
        "dias_limpieza": indicadores["dias_limpieza"],
        "dias_mantenimiento": indicadores["dias_mantenimiento"],
        "metricas_prueba": metadata["metricas_prueba"],
        "periodo_entrenamiento": metadata["periodo_entrenamiento"],
        "periodo_prueba": metadata.get("periodo_prueba"),
        "fecha_paquete": metadata["fecha_creacion"]
    }


def leer_tabla(device_id):
    """Descripción y días procesados de un sistema, en orden de fecha. La tabla es pequeña, así que
    se usa scan con filtro por device_id, con los mismos permisos de la Lambda original."""
    filtro = {"FilterExpression": Attr("device_id").eq(device_id)}
    respuesta = tabla.scan(**filtro)
    items = respuesta.get("Items", [])
    while "LastEvaluatedKey" in respuesta:
        respuesta = tabla.scan(ExclusiveStartKey=respuesta["LastEvaluatedKey"], **filtro)
        items.extend(respuesta.get("Items", []))
    items = [decimal_a_float(item) for item in items]
    sistema = next((item for item in items if item["date"] == CLAVE_SISTEMA), None)
    dias = sorted((item for item in items if item["date"] != CLAVE_SISTEMA), key=lambda item: item["date"])
    return sistema, dias


def consultar_sistema(prefijo):
    """Historial de un sistema para la página (GET /data)."""
    prefijo = (prefijo or PREFIJO).lower()
    if not re.fullmatch(r"[a-z]+", prefijo):
        raise ErrorDeDatos(f"Sistema no válido: {prefijo}")
    sistema, dias = leer_tabla(f"FV_{prefijo.upper()}")
    if sistema is None and prefijo == PREFIJO:
        sistema = decimal_a_float(a_dynamodb(info_sistema()))
    return {"modelo_cargado": PREFIJO, "sistema": sistema, "registros": dias}


# LECTURA Y PREPARACIÓN DE LOS DÍAS
def fecha_del_archivo(ruta):
    coincidencia = re.search(r"dia_(\d{4}-\d{2}-\d{2})\.csv$", ruta)
    if coincidencia is None:
        raise ErrorDeDatos(f"El nombre del archivo debe ser dia_AAAA-MM-DD.csv: {ruta}")
    return coincidencia.group(1)


def leer_csv_s3(ruta):
    try:
        objeto = s3.get_object(Bucket=BUCKET, Key=ruta)
    except s3.exceptions.NoSuchKey:
        raise ErrorDeDatos(f"No existe el archivo s3://{BUCKET}/{ruta}")
    return pd.read_csv(io.BytesIO(objeto["Body"].read()))


def preparar_dia(df_dia):
    """Mismo preprocesamiento de la celda 9: orden, ventana solar, columnas y número de registros."""
    df_dia = df_dia.copy()
    if "fecha_hora" not in df_dia.columns:
        raise ErrorDeDatos("El archivo no tiene la columna fecha_hora")
    df_dia["fecha_hora"] = pd.to_datetime(df_dia["fecha_hora"], errors="coerce")
    df_dia = df_dia.dropna(subset=["fecha_hora"]).sort_values("fecha_hora").reset_index(drop=True)
    hora = df_dia["fecha_hora"].dt.hour + df_dia["fecha_hora"].dt.minute / 60
    inicio, fin = config["VENTANA_SOLAR"]
    df_dia = df_dia[(hora >= inicio) & (hora <= fin)].reset_index(drop=True)
    faltan = [v for v in config["variables_requeridas"] if v not in df_dia.columns]
    if faltan:
        raise ErrorDeDatos(f"Al archivo le faltan las columnas {faltan}")
    for variable in config["variables_requeridas"]:
        df_dia[variable] = pd.to_numeric(df_dia[variable], errors="coerce")
    if df_dia[config["variables_requeridas"]].isna().any().any():
        raise ErrorDeDatos("El día tiene valores faltantes dentro de la ventana solar")
    if len(df_dia) != config["n_points_day"]:
        raise ErrorDeDatos(f"Se esperaban {config['n_points_day']} registros y llegaron {len(df_dia)}")
    if df_dia["fecha_hora"].dt.date.nunique() != 1:
        raise ErrorDeDatos("El archivo debe contener mediciones de una sola fecha")
    return df_dia


def dias_para_pronostico(ruta, dia, df_dia):
    """Días que necesita el pronóstico, del más antiguo al día recibido. Si la estrategia usa más de
    un día, los anteriores se leen de la misma carpeta de S3; si falta alguno no hay pronóstico."""
    dias = [df_dia]
    for j in range(1, config["dias_previos"]):
        if ruta is None:
            return None
        anterior = os.path.join(os.path.dirname(ruta), f"dia_{dia - timedelta(days=j)}.csv")
        try:
            dias.insert(0, preparar_dia(leer_csv_s3(anterior)))
        except (ErrorDeDatos, ClientError):
            return None
    return dias


# MODELOS: ESTIMACIÓN DEL MISMO DÍA Y PRONÓSTICO DEL DÍA SIGUIENTE (iguales a la celda 9)
def estimar_mismo_dia(df_dia):
    """Potencia que debió producir el sistema con las variables medidas ese mismo día."""
    curvas = [df_dia[v].to_numpy(dtype=float) for v in estimacion["variables"]]
    if estimacion["por_curva"]:
        x = np.concatenate(curvas).reshape(1, -1)
    else:
        if estimacion["hora"]:
            curvas.append(HORAS)
        x = np.column_stack(curvas)
    salida = np.asarray(paquete["model_estimacion"].predict(x)).ravel()
    if estimacion["hibrido"]:
        salida = (irradiancia_efectiva(df_dia) + salida) * estimacion["P_NOM"]
    return np.clip(salida, 0, None)


def irradiancia_efectiva(df_dia):
    """Ec. 1: POA_eff = POA (1 + γ (T_panel - T_ref)), normalizada por 1000 W/m²."""
    return (df_dia["irradiancia"].to_numpy(dtype=float)
            * (1 + config["gamma"] * (df_dia["temp_panel"].to_numpy(dtype=float) - config["T_ref"]))
            / config["IRRADIANCIA_REFERENCIA"])


def cielo_despejado(fecha):
    """Irradiancia de cielo despejado (Haurwitz) promediada en cada intervalo de la ventana."""
    b = 2 * np.pi * (fecha.timetuple().tm_yday - 1) / 365
    declinacion = (0.006918 - 0.399912 * np.cos(b) + 0.070257 * np.sin(b) - 0.006758 * np.cos(2 * b)
                   + 0.000907 * np.sin(2 * b) - 0.002697 * np.cos(3 * b) + 0.00148 * np.sin(3 * b))
    ecuacion_tiempo = 229.18 * (0.000075 + 0.001868 * np.cos(b) - 0.032077 * np.sin(b)
                                - 0.014615 * np.cos(2 * b) - 0.040849 * np.sin(2 * b))
    minutos = HORAS[:, None] * 60 + (np.arange(6) + 0.5) * config["resolucion_minutos"] / 6
    hora_solar = minutos + ecuacion_tiempo + 4 * config["longitud"] - 60 * config["huso_horario"]
    angulo_horario = np.radians(hora_solar / 4 - 180)
    latitud = np.radians(config["latitud"])
    coseno = np.sin(latitud) * np.sin(declinacion) + np.cos(latitud) * np.cos(declinacion) * np.cos(angulo_horario)
    return np.where(coseno > 0, 1098 * coseno * np.exp(-0.059 / np.clip(coseno, 1e-3, None)), 0).mean(axis=1)


def pronosticar_siguiente(dias, fecha_objetivo):
    """Curva de potencia del día siguiente a partir de los días previos (del más antiguo al día T)."""
    if config["hibrido"]:
        poa = irradiancia_efectiva(dias[-1])
        x = np.concatenate([poa, [poa.sum(), poa.max()]])
    else:
        curvas = [np.concatenate([dia[v].to_numpy(dtype=float) for v in config["variables"]]) for dia in dias]
        x = np.mean(curvas, axis=0) if config["agregacion"] == "promedio" else np.concatenate(curvas)
        if config["calendario"]:
            angulo = 2 * np.pi * fecha_objetivo.timetuple().tm_yday / 365.25
            x = np.concatenate([x, [np.sin(angulo), np.cos(angulo)]])
        if config["cielo_despejado"]:
            # Curva de cielo despejado del día T+1 e índice de claridad del día T
            cielo_T = cielo_despejado(fecha_objetivo - timedelta(days=1))
            claridad_T = dias[-1]["irradiancia"].to_numpy(dtype=float).sum() / cielo_T.sum()
            x = np.concatenate([x, cielo_despejado(fecha_objetivo), [claridad_T]])
    x = x.reshape(1, -1)
    if config["ponderacion_estacional"]:
        # Reentrenamiento con más peso a los días de entrenamiento cercanos en el año
        datos = paquete["model"]
        centro = date.fromordinal(fecha_objetivo.toordinal() // 7 * 7 + 3)
        distancia = np.array([min(abs(f.timetuple().tm_yday - centro.timetuple().tm_yday),
                                  365 - abs(f.timetuple().tm_yday - centro.timetuple().tm_yday)) for f in datos["fechas"]])
        piso = config["peso_minimo_estacional"]
        pesos = piso + (1 - piso) * np.exp(-distancia ** 2 / (2 * config["ancho_estacional"] ** 2))
        modelo = clone(datos["plantilla"])
        if config["algoritmo"] in ALGORITMOS_CON_PESOS:
            modelo.fit(datos["X"], datos["y"], sample_weight=pesos)
        else:
            modelo.fit(datos["X"], datos["y"])
        salida = modelo.predict(x)[0]
    elif config["combinacion"]:
        datos = paquete["model"]
        salida = datos["pesos"] * datos["componente"].predict(x)[0] + (1 - datos["pesos"]) * datos["climatologia"]
    else:
        salida = paquete["model"].predict(x)[0]
    if config["hibrido"]:
        salida = (poa + salida) * config["P_NOM"]
    return np.clip(salida, 0, None)


# INDICADORES OPERATIVOS (iguales a la celda 9)
def estado_operativo(relacion, irradiacion):
    """Compara la relación energía real / estimada con los límites de control."""
    if irradiacion < indicadores["irradiacion_minima"]:
        return "Irradiación insuficiente"
    if not np.isfinite(relacion):
        return "Sin estimación"
    desviacion = (relacion - indicadores["centro"]) / indicadores["sigma"]
    if abs(desviacion) <= indicadores["sigmas_advertencia"]:
        return "Operación óptima"
    if desviacion > indicadores["sigmas_accion"]:
        return "Sobreproducción significativa"
    if desviacion > indicadores["sigmas_advertencia"]:
        return "Sobreproducción"
    if desviacion < -indicadores["sigmas_accion"]:
        return "Requiere inspección"
    return "Posible pérdida"


def recomendaciones(relaciones_dia):
    """Limpieza y mantenimiento según cuántos días evaluados seguidos la relación queda bajo cada límite."""
    advertencia = indicadores["centro"] - indicadores["sigmas_advertencia"] * indicadores["sigma"]
    accion = indicadores["centro"] - indicadores["sigmas_accion"] * indicadores["sigma"]
    n_l, n_m = indicadores["dias_limpieza"], indicadores["dias_mantenimiento"]
    limpieza = len(relaciones_dia) >= n_l and all(r < advertencia for r in relaciones_dia[-n_l:])
    mantenimiento = len(relaciones_dia) >= n_m and all(r < accion for r in relaciones_dia[-n_m:])
    return "Recomendada" if limpieza else "No requerida", "Preventivo" if mantenimiento else "No requerido"


def vida_util(relaciones_dia):
    """Proyección simplificada, no una medición de degradación física. El desempeño relativo R es
    la mediana de la relación energía real / estimada de los últimos días, dividida por el centro
    de los días de validación y prueba. Vida restante en años:
    (min(R, 1) - capacidad de fin de vida) / tasa de degradación anual.
    Los días bajo el límite de acción son fallas, no degradación, y no se cuentan."""
    accion = indicadores["centro"] - indicadores["sigmas_accion"] * indicadores["sigma"]
    sin_fallas = [r for r in relaciones_dia if r >= accion]
    n = indicadores["dias_vida_util"]
    if len(sin_fallas) < n:
        return None, None
    relativo = float(np.median(sin_fallas[-n:]) / indicadores["centro"])
    anios = max(min(relativo, 1.0) - indicadores["capacidad_fin_vida"], 0) / indicadores["degradacion_anual"]
    return relativo, anios


# PROCESAMIENTO DE UN DÍA (POST /infer)
def uso_del_dia(fecha):
    """entrenamiento, prueba o referencia: días que no se usaron en el modelado (como abril de 2022 en USA)."""
    inicio_entrenamiento, fin_entrenamiento = metadata["periodo_entrenamiento"]
    inicio_prueba, fin_prueba = metadata.get("periodo_prueba") or (None, None)
    if inicio_entrenamiento <= fecha <= fin_entrenamiento:
        return "entrenamiento"
    if inicio_prueba is not None and inicio_prueba <= fecha <= fin_prueba:
        return "prueba"
    return "referencia"


def procesar_dia(cuerpo):
    """Lo que hace la celda 9 con un archivo diario: estimar, comparar y pronosticar. Si el día ya
    estaba en DynamoDB se reemplaza; los días deben enviarse en orden de fecha."""
    if "file" in cuerpo:
        ruta = cuerpo["file"]
        # Cada imagen solo procesa los días de su sistema: Data/Local, Data/USA o Data/India
        if os.path.basename(os.path.dirname(ruta)).lower() != PREFIJO:
            raise ErrorDeDatos(f"El archivo {ruta} no es del sistema cargado en la Lambda ({metadata['sistema']}). "
                               f"Despliega la imagen de su sistema o envía un archivo de la carpeta del sistema cargado.")
        fecha = fecha_del_archivo(ruta)
        df_dia = preparar_dia(leer_csv_s3(ruta))
    elif "datos" in cuerpo:
        ruta = None
        df_dia = preparar_dia(pd.DataFrame(cuerpo["datos"]))
        fecha = cuerpo.get("fecha") or str(df_dia["fecha_hora"].dt.date.iloc[0])
    else:
        raise ErrorDeDatos('La solicitud debe traer "file" (ruta del día en S3) o "datos".')
    if str(df_dia["fecha_hora"].dt.date.iloc[0]) != fecha:
        raise ErrorDeDatos(f"La fecha del archivo ({fecha}) no coincide con la de las mediciones")
    dia = date.fromisoformat(fecha)

    # Pérdida sintética opcional, como en la celda 10, para validar las alertas en AWS
    perdida = float(cuerpo.get("perdida_sintetica", 0))
    if not 0 <= perdida < 1:
        raise ErrorDeDatos("perdida_sintetica debe ser una fracción entre 0 y 1, por ejemplo 0.10")
    if perdida:
        for variable in [v for v in ("potencia", "energia", "corriente") if v in df_dia.columns]:
            df_dia[variable] = df_dia[variable] * (1 - perdida)

    # Días anteriores del mismo sistema (si el día ya existía, su registro viejo no cuenta)
    _, registros = leer_tabla(DEVICE_ID)
    previos = [r for r in registros if r["date"] < fecha]
    potencia_real = df_dia["potencia"].to_numpy(dtype=float)
    energia_real = potencia_real.sum() * PASO_HORAS
    centro, sigma = indicadores["centro"], indicadores["sigma"]

    # 1. Monitoreo: real frente a lo estimado con el clima medido ese mismo día
    potencia_estimada = estimar_mismo_dia(df_dia)
    energia_estimada = potencia_estimada.sum() * PASO_HORAS
    relacion = energia_real / energia_estimada if energia_estimada > 0 else np.nan
    irradiacion = df_dia["irradiancia"].to_numpy(dtype=float).sum() * PASO_HORAS / 1000
    estado = estado_operativo(relacion, irradiacion)
    # Las recomendaciones y la vida útil solo usan los días evaluados
    evaluado = estado not in ("Irradiación insuficiente", "Sin estimación")
    relaciones_dia = [r["relacion"] for r in previos if r["evaluado"]] + ([relacion] if evaluado else [])
    limpieza, mantenimiento = recomendaciones(relaciones_dia)
    relativo, anios = vida_util(relaciones_dia)
    registro = {
        "device_id": DEVICE_ID,
        "date": fecha,
        "uso": uso_del_dia(fecha),
        # se conserva para la página publicada, que muestra si el día fue de entrenamiento
        "dentro_del_entrenamiento": uso_del_dia(fecha) == "entrenamiento",
        "perdida_sintetica": perdida * 100,
        "irradiacion": irradiacion,
        "potencia_real": potencia_real,
        "potencia_estimada": potencia_estimada,
        "energia_real": energia_real,
        "energia_estimada": energia_estimada,
        "relacion": relacion,
        "evaluado": evaluado,
        "indice_desempeño": relacion / centro * 100,
        "desviacion_sigmas": (relacion - centro) / sigma,
        "estado": estado,
        "limpieza": limpieza,
        "mantenimiento": mantenimiento,
        "desempeno_relativo": relativo,
        "vida_util_anios": anios
    }

    # 2. Precisión del pronóstico publicado ayer para hoy
    anterior = previos[-1] if previos else None
    registro.update({"pronostico_del_dia": None, "energia_pronosticada": None, "error_energia_pronostico": None,
                     "r2_pronostico": None, "rmse_pronostico": None})
    if anterior is not None and anterior.get("fecha_objetivo") == fecha and anterior.get("pronostico_siguiente"):
        pronostico = np.array(anterior["pronostico_siguiente"], dtype=float)
        registro.update({
            "pronostico_del_dia": pronostico,
            "energia_pronosticada": pronostico.sum() * PASO_HORAS,
            "error_energia_pronostico": (pronostico.sum() * PASO_HORAS - energia_real) / energia_real * 100,
            "r2_pronostico": r2_score(potencia_real, pronostico),
            "rmse_pronostico": np.sqrt(mean_squared_error(potencia_real, pronostico))
        })

    # 3. Pronóstico del día siguiente
    fecha_objetivo = dia + timedelta(days=1)
    dias = dias_para_pronostico(ruta, dia, df_dia)
    pronostico_siguiente = pronosticar_siguiente(dias, fecha_objetivo) if dias is not None else None
    registro.update({
        "fecha_objetivo": str(fecha_objetivo),
        "pronostico_siguiente": pronostico_siguiente,
        "energia_pronostico_siguiente": None if pronostico_siguiente is None else pronostico_siguiente.sum() * PASO_HORAS,
        "procesado": datetime.now(timezone.utc).isoformat(timespec="seconds")
    })

    item = a_dynamodb(registro)
    tabla.put_item(Item=item)
    tabla.put_item(Item=a_dynamodb(info_sistema()))
    return {**decimal_a_float(item), "mensaje": "Día procesado correctamente."}


# LAMBDA HANDLER
def lambda_handler(event, context):
    try:
        metodo = event.get("requestContext", {}).get("http", {}).get("method") or event.get("httpMethod", "")
        ruta = event.get("rawPath") or event.get("resource") or event.get("path") or ""
        parametros = event.get("queryStringParameters") or {}

        # OPTIONS (CORS)
        if metodo == "OPTIONS":
            return respuesta_http({})

        # GET /data: historial del sistema pedido (por defecto, el de la imagen cargada)
        if metodo == "GET" and ruta.endswith("/data"):
            return respuesta_http(consultar_sistema(parametros.get("sistema")))

        # GET /latest: último día procesado del sistema pedido
        if metodo == "GET" and ruta.endswith("/latest"):
            registros = consultar_sistema(parametros.get("sistema"))["registros"]
            return respuesta_http(registros[-1] if registros else {})

        # POST /infer (o invocación directa con la solicitud como evento)
        if CLAVE_INFERENCIA:
            encabezados = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
            if not hmac.compare_digest(str(encabezados.get("x-api-key", "")).encode(), CLAVE_INFERENCIA.encode()):
                return respuesta_http({"error": "Falta la clave de inferencia o no es correcta (encabezado x-api-key)."},
                                      401)
        cuerpo = event
        if "body" in event:
            texto = event["body"] or "{}"
            if event.get("isBase64Encoded"):
                texto = base64.b64decode(texto).decode("utf-8")
            cuerpo = json.loads(texto)
        return respuesta_http(procesar_dia(cuerpo))

    except ErrorDeDatos as error:
        return respuesta_http({"error": str(error)}, 400)
    except Exception as error:
        return respuesta_http({"error": f"{type(error).__name__}: {error}"}, 500)
