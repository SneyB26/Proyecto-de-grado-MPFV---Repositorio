# Despliegue de la versión final (v7) en AWS

Un solo código para los tres sistemas. Lo que cambia entre local, USA e India viene en el paquete del modelo
(`modelo_final_fv__sistema__.pkl`, celda 8 de los notebooks de modelado). Los resultados de esta versión ya se
comprobaron con S3 y DynamoDB simulados: los 14 días de Barranquilla, los 7 de India y los 105 de Estados Unidos dan
los mismos valores que el historial de la celda 9.

| Carpeta o archivo | Para qué sirve |
|---|---|
| `lambda/lambda_function.py` | Función Lambda; la misma para los tres sistemas |
| `lambda/Dockerfile`, `lambda/requirements.txt` | Construyen la imagen de cualquiera de los tres sistemas |
| `lambda/modelo_final_fv__*.pkl` | Paquetes finales de los tres sistemas (los mismos de `Paquetes_AWS`) |
| `web/index.html` | Panel web para Netlify |
| `esp32/Sis_FV.ino` | Interfaz embebida de la ESP32-2432S028R |
| `colab/Envio_dias_AWS.ipynb` | Envía los días en orden y descarga lo guardado en DynamoDB |

## Cambios frente a la versión desplegada

- El paquete se copia en la imagen como `modelo_fv.pkl` (antes `modelo_rf_v5.pkl`); el `Dockerfile` ya lo hace.
- Cada día guarda el campo `uso`: `entrenamiento`, `prueba` o `referencia` (días no usados en el modelado, como abril
  de 2022 en Estados Unidos). Reemplaza a `dentro_del_entrenamiento`; la página entiende los dos.
- Clave opcional para `POST /infer`: si se crea la variable de entorno `CLAVE_INFERENCIA`, la solicitud debe traer el
  mismo valor en el encabezado `x-api-key`; sin la variable, todo funciona como antes. `GET /data` y `GET /latest`
  siguen abiertas para la página y la ESP32.
- `POST /infer` también acepta las mediciones en el cuerpo (`{"datos": [...], "fecha": "AAAA-MM-DD"}`), sin pasar por S3.
- ESP32: Estados Unidos se muestra en kW sin dividir (antes se dividía por 1000) y la red Wi-Fi quedó como
  `NOMBRE_DE_LA_RED` y `CLAVE_DE_LA_RED`: escribe las tuyas solo en tu copia local.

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

## 2. Configurar la función

- Memoria 1024 MB, tiempo de espera 30 s (sin cambios).
- Variables de entorno opcionales: `BUCKET`, `TABLA_DYNAMODB` y `CLAVE_INFERENCIA`. Si activas la clave, no la
  escribas en el documento ni en el repositorio.

## 3. Empezar el historial desde cero

La función usa los días anteriores guardados para las rachas de limpieza y mantenimiento y para comparar el
pronóstico. Antes de procesar, borra en DynamoDB (Explorar elementos) los registros de `FV_LOCAL`, `FV_USA` y
`FV_INDIA`, incluido el de `date = SISTEMA`, para que el historial solo tenga los días de esta versión.

## 4. Días en S3

Sube cada carpeta de `Dias_para_S3` a la suya del bucket:

```bash
aws s3 cp Dias_para_S3/Local/ s3://modelo-fv-randomfores-barrios/Data/Local/ --recursive
aws s3 cp Dias_para_S3/USA/   s3://modelo-fv-randomfores-barrios/Data/USA/   --recursive
aws s3 cp Dias_para_S3/India/ s3://modelo-fv-randomfores-barrios/Data/India/ --recursive
```

| Sistema | Días, en orden | Cantidad |
|---|---|---|
| Barranquilla (`Modelo_local`) | 12 ago 2026 (último de entrenamiento) a 25 ago 2026 | 14 |
| India (`Modelo_india`) | 11 jun 2020 (último de entrenamiento) a 17 jun 2020 | 7 |
| Estados Unidos (`Modelo_usa`) | 9 feb 2021 a 29 jun 2021 y después 1 a 30 abr 2022 (sin el 29) | 105 |

## 5. Procesar los días

Para cada sistema: carga su imagen en la función (Imagen → Implementar nueva imagen → etiqueta del sistema → Guardar,
o `aws lambda update-function-code --function-name fv_lambda_docker --image-uri $REPO:Modelo_usa`), espera a que la
actualización termine y ejecuta `colab/Envio_dias_AWS.ipynb` con ese sistema, subiendo su carpeta de días en un .zip.
La celda 3 descarga `historial_dynamodb__sistema__.csv`, que debe coincidir con `historial_simulacion` del notebook.

Pérdidas sintéticas: después de los días reales, puedes repetir un sistema con `PERDIDA_SINTETICA = 0.10` para
mostrar las alertas en la página. Para volver a los datos reales, borra sus registros y procésalo otra vez sin pérdida.

## 6. Página y ESP32

- Sube `web/index.html` a Netlify en lugar del anterior; `API_URL` ya apunta a la API.
- Carga `esp32/Sis_FV.ino` con tu red Wi-Fi. El botón BOOT cambia de sistema.

## 7. Lo que falta para terminar el documento (marcado en amarillo)

1. Capturas del panel web: Barranquilla el 25 ago 2026, Estados Unidos el 27 abr 2022 e India el 17 jun 2020.
2. Dos fotos de la ESP32: pantalla de curvas y pantalla de indicadores.
3. Tamaño de las tres imágenes:
   `aws ecr describe-images --repository-name fv-model --query "imageDetails[].[imageTags[0],imageSizeInBytes]" --output table`
4. Registros de CloudWatch Logs Insights del grupo `/aws/lambda/fv_lambda_docker`, en el periodo en que procesaste
   los días. Inferencias con la función activa:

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

   Si puedes, haz las consultas una vez por sistema (por las fechas en que tuvo su imagen cargada), porque la tabla
   del documento separa Barranquilla, Estados Unidos e India.
5. Costo del mes en Billing → Cost Explorer, por servicio (ECR, Lambda, API Gateway, S3 y DynamoDB).
6. Si activaste `CLAVE_INFERENCIA` (solo dime sí o no).
7. Los tres `historial_dynamodb__sistema__.csv` de la celda 3, para confirmar que coinciden con el documento.
8. Enlaces del repositorio de GitHub y de la página en Netlify.

## Errores frecuentes

| Mensaje | Causa |
|---|---|
| `401 Falta la clave de inferencia o no es correcta` | Está activa `CLAVE_INFERENCIA` y la solicitud no trae el mismo `x-api-key` |
| `El archivo ... no es del sistema cargado` | La imagen cargada es de otro sistema |
| `No existe el archivo s3://...` | La ruta o el nombre del archivo no coinciden con S3 |
| `Se esperaban N registros y llegaron M` | El día no está completo dentro de la ventana solar |
| Error 500 al cargar el paquete o `InconsistentVersionWarning` | Las versiones de `requirements.txt` no son las de Colab |
| La primera llamada tarda unos segundos | Arranque en frío: carga scikit-learn y el modelo |
