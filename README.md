# Modelo predictivo de generación fotovoltaica para monitoreo inteligente

Repositorio del trabajo de grado *Desarrollo de un modelo predictivo de generación fotovoltaica para monitoreo
inteligente basado en aprendizaje automático, modelado físico y computación en la nube* (Ingeniería Mecatrónica,
Universidad Autónoma del Caribe, 2026).

- Autores: Richard Sney Barrios De la Hoz y Juan José Barrios Mosquera.
- Asesores: Kelvin Beleño Sáenz (asesor disciplinar) y Carlos Díaz Sáenz (coasesor).
- Panel web: https://monitoreo-fv-uac.netlify.app

El trabajo compara estrategias de modelado en tres sistemas fotovoltaicos (Barranquilla, Estados Unidos e India) y
despliega en AWS dos modelos por sistema: un pronóstico de la curva de potencia del día siguiente y una estimación de
la potencia del mismo día con el clima medido, que alimenta los indicadores de monitoreo (índice de desempeño, límites
de control, alertas de limpieza y mantenimiento y vida útil estimada).

## Contenido

| Carpeta o archivo | Contenido |
|---|---|
| `1_Limpieza/` | Limpieza de los tres datasets (Colab, ejecutados) |
| `2_Modelado/` | Selección de variables, estrategias, algoritmos, estimación, límites de control, paquete para AWS y validación |
| `3_Transferencia/` | Transferencia de modelos de Estados Unidos a India y de India a Barranquilla |
| `Datos_crudos/` | Datos originales de los tres sistemas (ver *Fuentes de datos*) |
| `Datos_limpios/` | Datasets limpios a 30 min que producen los notebooks de limpieza |
| `Dias_para_S3/` | Archivos diarios que se procesaron en AWS (último día de entrenamiento, días de prueba y abril de 2022 en Estados Unidos) |
| `lambda/` | Función Lambda, `Dockerfile`, `requirements.txt` y paquetes finales de los tres sistemas (`.pkl`) |
| `curl/` | Envío de los días de cada sistema a la API, en orden de fecha |
| `colab/` | Alternativa a `curl/`: envía los días desde Colab y descarga el historial de DynamoDB |
| `web/` | Panel web publicado en Netlify |
| `esp32/` | Interfaz embebida para la ESP32-2432S028R |
| `GUIA_DESPLIEGUE.md` | Pasos para desplegar la arquitectura en AWS |
| `Documentos/` | Documento final del trabajo de grado y el Excel con el presupuesto y cronograma|

Los datos de Barranquilla, Estados Unidos e India vienen en archivos aparte porque cada sistema registra variables
distintas; los notebooks de cada sistema leen solo los suyos.

## Cómo reproducir los resultados

1. Abrir los notebooks en Google Colab, en este orden: `1_Limpieza`, `2_Modelado` y `3_Transferencia`.
2. Cada notebook pide subir sus archivos desde el computador en la primera celda: los datos crudos para la limpieza,
   el dataset limpio para el modelado y los paquetes `.pkl` para la transferencia.
3. Ejecutar las celdas en orden. Los notebooks fijan la semilla 42 y fueron ejecutados con Python 3.13,
   scikit-learn 1.6.1, NumPy 2.4.6 y pandas 2.2.3; con otras versiones los resultados pueden variar ligeramente y
   los paquetes `.pkl` pueden no cargar.
4. Los notebooks también guardan sus resultados en Google Drive (`GUARDAR_EN_DRIVE = True` en la primera celda). Para
   no conectar Drive, cambiar ese valor a `False`: los archivos se siguen descargando al computador.

## Fuentes de datos

- **Barranquilla:** sistema fotovoltaico de la Universidad Autónoma del Caribe y nodo de adquisición desarrollado por
  W. Arciniegas Rodríguez y L. Á. Lagos Arroyo. Registro del 19 de junio al 14 de noviembre de 2026; el modelado usa
  del 19 de junio al 25 de agosto de 2026.
- **Estados Unidos:** sistema SAS_SF2 (identificador 14201) de la plataforma PVDAQ del National Renewable Energy
  Laboratory (NREL), años 2020 a 2022.
- **India:** *Solar Power Generation Data*, planta 1, publicado en Kaggle por A. Kannal
  (https://www.kaggle.com/datasets/anikannal/solar-power-generation-data). Los dos archivos de la planta 1 se
  incluyen sin modificar, solo para reproducir este trabajo; su uso se rige por las condiciones de esa página.

## Despliegue en AWS

La arquitectura usa Amazon S3, API Gateway, AWS Lambda con imágenes de contenedor en Amazon ECR y DynamoDB.
`GUIA_DESPLIEGUE.md` explica cómo construir las imágenes, configurar la función y procesar los días. La ruta
`POST /infer` exige una clave en el encabezado `x-api-key`, que no se publica en este repositorio; las consultas
`GET /data` y `GET /latest` son abiertas. Con la imagen del sistema cargada en la Lambda, los días se procesan así:

```bash
CLAVE=tu_clave bash curl/curl_local.sh
```
