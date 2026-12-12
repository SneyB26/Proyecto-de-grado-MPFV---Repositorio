# Guía de despliegue en AWS

La misma función Lambda sirve para los tres sistemas. Lo que cambia entre Barranquilla, Estados Unidos e India viene
en el paquete del modelo (`modelo_final_fv__sistema__.pkl`), que genera la celda 8 de cada notebook de modelado. Cada
sistema tiene su propia imagen de contenedor en Amazon ECR, y se procesa con la imagen de ese sistema cargada en la
función.

| Carpeta o archivo | Para qué sirve |
|---|---|
| `lambda/lambda_function.py` | Función Lambda; la misma para los tres sistemas |
| `lambda/Dockerfile`, `lambda/requirements.txt` | Construyen la imagen de cualquiera de los tres sistemas |
| `lambda/modelo_final_fv__*.pkl` | Paquetes finales de los tres sistemas |
| `Dias_para_S3/` | Archivos diarios que se procesan en AWS |
| `curl/` | Envían los días de cada sistema a la API, en orden de fecha |
| `colab/Envio_dias_AWS.ipynb` | Alternativa a `curl/` desde Colab; también descarga lo guardado en DynamoDB |
| `web/index.html` | Panel web publicado en Netlify |
| `esp32/Sis_FV.ino` | Interfaz embebida de la ESP32-2432S028R |

## Qué hace la función

- `POST /infer` recibe la ruta de un día en S3 (`{"file": "Data/Local/dia_2026-08-25.csv"}`) o las mediciones en el
  cuerpo (`{"datos": [...], "fecha": "AAAA-MM-DD"}`), calcula el pronóstico, la estimación y los indicadores, y guarda
  el resultado en DynamoDB.
- Si existe la variable de entorno `CLAVE_INFERENCIA`, `POST /infer` exige el mismo valor en el encabezado
  `x-api-key` y responde 401 sin él. `GET /data` y `GET /latest` quedan abiertas para la página y la ESP32.
- Cada día guarda el campo `uso` (`entrenamiento`, `prueba` o `referencia`, para días que no se usaron en el
  modelado, como abril de 2022 en Estados Unidos) y `dentro_del_entrenamiento`, que usa la página.
- Si llega un archivo de otro sistema, la función lo rechaza con error 400.

## 1. Construir y subir las tres imágenes

En la carpeta `lambda`:

```bash
CUENTA=TU_NUMERO_DE_CUENTA
REGION=us-east-2
REPO=$CUENTA.dkr.ecr.$REGION.amazonaws.com/fv-model

aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin $CUENTA.dkr.ecr.$REGION.amazonaws.com

for sistema in local usa india
do
  docker build --platform linux/amd64 --provenance=false \
    --build-arg PAQUETE=modelo_final_fv__${sistema}__.pkl -t $REPO:Modelo_${sistema} .
  docker push $REPO:Modelo_${sistema}
done
```

El `Dockerfile` copia el paquete en la imagen como `modelo_fv.pkl`.

## 2. Configurar la función

- Función `fv_lambda_docker`, tipo imagen de contenedor, x86_64, 1024 MB de memoria y 30 s de tiempo de espera.
- Variables de entorno opcionales: `BUCKET`, `TABLA_DYNAMODB` y `CLAVE_INFERENCIA`. La clave no se escribe en el
  código, en el repositorio ni en el documento.
- Permisos: leer el bucket de S3, escribir y consultar la tabla `fv_predictions` de DynamoDB y escribir en CloudWatch.
- API Gateway (HTTP API) con las rutas `POST /infer`, `GET /data` y `GET /latest` hacia la función.

## 3. Empezar el historial desde cero

La función usa los días anteriores guardados para las rachas de limpieza y mantenimiento y para comparar el
pronóstico. Antes de procesar un sistema desde cero, borra en DynamoDB (Explorar elementos) sus registros (`FV_LOCAL`,
`FV_USA` o `FV_INDIA`), incluido el de `date = SISTEMA`.

## 4. Días en S3

Sube cada carpeta de `Dias_para_S3` a la suya del bucket:

```bash
aws s3 cp Dias_para_S3/Local/ s3://modelo-fv-randomfores-barrios/Data/Local/ --recursive
aws s3 cp Dias_para_S3/USA/   s3://modelo-fv-randomfores-barrios/Data/USA/   --recursive
aws s3 cp Dias_para_S3/India/ s3://modelo-fv-randomfores-barrios/Data/India/ --recursive
```

Con otro bucket, cambia el nombre aquí y en la variable `BUCKET` de la función.

| Sistema | Días, en orden | Cantidad |
|---|---|---|
| Barranquilla (`Modelo_local`) | 12 ago 2026 (último de entrenamiento) a 25 ago 2026 | 14 |
| India (`Modelo_india`) | 11 jun 2020 (último de entrenamiento) a 17 jun 2020 | 7 |
| Estados Unidos (`Modelo_usa`) | 9 feb 2021 a 29 jun 2021 y después 1 a 30 abr 2022 (sin el 29) | 105 |

## 5. Procesar los días

Para cada sistema:

1. Carga su imagen en la función (Imagen → Implementar nueva imagen → etiqueta del sistema → Guardar, o
   `aws lambda update-function-code --function-name fv_lambda_docker --image-uri $REPO:Modelo_usa`) y espera a que
   la actualización termine.
2. Ejecuta el script del sistema:

   ```bash
   CLAVE=tu_clave bash curl/curl_usa.sh
   ```

   Sin `bash` delante, la terminal responde `command not found`. Si la función no tiene `CLAVE_INFERENCIA`, se omite
   `CLAVE=...`. El script se detiene en el primer día que no responda 200.

Cada sistema se guarda aparte en DynamoDB, así que el orden entre sistemas no importa. Para comprobar la clave,
ejecuta un script sin `CLAVE`: debe responder error 401.

Pérdidas sintéticas: después de los días reales, puedes repetir un sistema con `PERDIDA_SINTETICA = 0.10` (en
`colab/Envio_dias_AWS.ipynb`) para ver las alertas en la página. Para volver a los datos reales, borra sus registros y
procésalo otra vez sin pérdida.

## 6. Página y ESP32

- Publica la carpeta `web` en Netlify; `API_URL` en `index.html` ya apunta a la API. La página acepta
  `?sistema=local`, `?sistema=usa` o `?sistema=india`; sin el parámetro muestra Barranquilla.
- En `esp32/Sis_FV.ino`, cambia `NOMBRE_DE_LA_RED` y `CLAVE_DE_LA_RED` por tu red Wi-Fi solo en tu copia local y
  cárgalo en la ESP32-2432S028R. El botón BOOT cambia de sistema.

## 7. Medir rendimiento y costo

Tamaño de las imágenes:

```bash
aws ecr describe-images --repository-name fv-model --query "imageDetails[].[imageTags[0],imageSizeInBytes]" --output table
```

En CloudWatch Logs Insights, grupo `/aws/lambda/fv_lambda_docker`, en el periodo en que se procesó cada sistema.
Inferencias con la función activa:

```
filter @type = "REPORT" and not ispresent(@initDuration)
| stats count(*) as n, min(@duration) as min_ms, pct(@duration, 50) as mediana_ms, max(@duration) as max_ms,
        max(@maxMemoryUsed / 1000 / 1000) as memoria_MB
```

Arranques en frío:

```
filter @type = "REPORT" and ispresent(@initDuration)
| stats count(*) as n, min(@initDuration) as min_ms, pct(@initDuration, 50) as mediana_ms, max(@initDuration) as max_ms
```

El costo por servicio (ECR, Lambda, API Gateway, S3 y DynamoDB) está en Billing → Cost Explorer.

## Errores frecuentes

| Mensaje | Causa |
|---|---|
| `401 Falta la clave de inferencia o no es correcta` | Está activa `CLAVE_INFERENCIA` y la solicitud no trae el mismo `x-api-key` |
| `El archivo ... no es del sistema cargado` | La imagen cargada es de otro sistema |
| `No existe el archivo s3://...` | La ruta o el nombre del archivo no coinciden con S3 |
| `Se esperaban N registros y llegaron M` | El día no está completo dentro de la ventana solar |
| Error 500 al cargar el paquete o `InconsistentVersionWarning` | Las versiones de `requirements.txt` no son las de Colab |
| La primera llamada tarda unos segundos | Arranque en frío: carga scikit-learn y el modelo |
