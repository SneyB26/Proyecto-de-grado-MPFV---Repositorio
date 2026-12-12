#!/bin/bash
# Procesa los 105 días de USA en orden de fecha. Antes: imagen Modelo_usa cargada en la Lambda
# y los archivos en s3://modelo-fv-randomfores-barrios/Data/USA/
# Uso: CLAVE=tu_clave bash curl_usa.sh   (sin CLAVE si la Lambda no tiene CLAVE_INFERENCIA)
API="https://th4jwo005k.execute-api.us-east-2.amazonaws.com/prod/infer"
ENCABEZADO_CLAVE=()
[ -n "$CLAVE" ] && ENCABEZADO_CLAVE=(-H "x-api-key: $CLAVE")

procesar() {
  respuesta=$(curl -s -w "\n%{http_code} %{time_total}" -X POST "$API" -H "Content-Type: application/json" \
    "${ENCABEZADO_CLAVE[@]}" -d "{\"file\": \"$1\"}")
  codigo=$(tail -n1 <<< "$respuesta" | cut -d" " -f1)
  tiempo=$(tail -n1 <<< "$respuesta" | cut -d" " -f2)
  cuerpo=$(head -n -1 <<< "$respuesta")
  if [ "$codigo" != "200" ]; then
    echo "$1 -> error $codigo: $cuerpo"
    exit 1
  fi
  estado=$(grep -o '"estado": *"[^"]*"' <<< "$cuerpo" | head -1 | cut -d'"' -f4)
  echo "$1 -> 200 en ${tiempo} s | $estado"
}

procesar Data/USA/dia_2021-02-09.csv
procesar Data/USA/dia_2021-02-10.csv
procesar Data/USA/dia_2021-02-11.csv
procesar Data/USA/dia_2021-02-12.csv
procesar Data/USA/dia_2021-02-13.csv
procesar Data/USA/dia_2021-02-14.csv
procesar Data/USA/dia_2021-02-15.csv
procesar Data/USA/dia_2021-02-17.csv
procesar Data/USA/dia_2021-02-18.csv
procesar Data/USA/dia_2021-02-19.csv
procesar Data/USA/dia_2021-02-20.csv
procesar Data/USA/dia_2021-02-21.csv
procesar Data/USA/dia_2021-02-22.csv
procesar Data/USA/dia_2021-02-23.csv
procesar Data/USA/dia_2021-02-24.csv
procesar Data/USA/dia_2021-02-25.csv
procesar Data/USA/dia_2021-02-26.csv
procesar Data/USA/dia_2021-02-27.csv
procesar Data/USA/dia_2021-02-28.csv
procesar Data/USA/dia_2021-03-01.csv
procesar Data/USA/dia_2021-03-02.csv
procesar Data/USA/dia_2021-03-03.csv
procesar Data/USA/dia_2021-03-04.csv
procesar Data/USA/dia_2021-03-05.csv
procesar Data/USA/dia_2021-03-09.csv
procesar Data/USA/dia_2021-03-10.csv
procesar Data/USA/dia_2021-03-12.csv
procesar Data/USA/dia_2021-03-13.csv
procesar Data/USA/dia_2021-03-14.csv
procesar Data/USA/dia_2021-03-15.csv
procesar Data/USA/dia_2021-03-16.csv
procesar Data/USA/dia_2021-03-17.csv
procesar Data/USA/dia_2021-03-18.csv
procesar Data/USA/dia_2021-03-19.csv
procesar Data/USA/dia_2021-03-20.csv
procesar Data/USA/dia_2021-03-21.csv
procesar Data/USA/dia_2021-03-22.csv
procesar Data/USA/dia_2021-03-23.csv
procesar Data/USA/dia_2021-03-24.csv
procesar Data/USA/dia_2021-03-26.csv
procesar Data/USA/dia_2021-03-27.csv
procesar Data/USA/dia_2021-03-28.csv
procesar Data/USA/dia_2021-03-30.csv
procesar Data/USA/dia_2021-03-31.csv
procesar Data/USA/dia_2021-04-01.csv
procesar Data/USA/dia_2021-04-03.csv
procesar Data/USA/dia_2021-04-04.csv
procesar Data/USA/dia_2021-04-05.csv
procesar Data/USA/dia_2021-04-06.csv
procesar Data/USA/dia_2021-04-07.csv
procesar Data/USA/dia_2021-04-08.csv
procesar Data/USA/dia_2021-04-09.csv
procesar Data/USA/dia_2021-04-10.csv
procesar Data/USA/dia_2021-04-11.csv
procesar Data/USA/dia_2021-04-12.csv
procesar Data/USA/dia_2021-04-13.csv
procesar Data/USA/dia_2021-04-16.csv
procesar Data/USA/dia_2021-04-17.csv
procesar Data/USA/dia_2021-04-20.csv
procesar Data/USA/dia_2021-05-02.csv
procesar Data/USA/dia_2021-05-05.csv
procesar Data/USA/dia_2021-05-06.csv
procesar Data/USA/dia_2021-05-07.csv
procesar Data/USA/dia_2021-05-08.csv
procesar Data/USA/dia_2021-05-09.csv
procesar Data/USA/dia_2021-05-10.csv
procesar Data/USA/dia_2021-05-11.csv
procesar Data/USA/dia_2021-05-14.csv
procesar Data/USA/dia_2021-05-21.csv
procesar Data/USA/dia_2021-05-25.csv
procesar Data/USA/dia_2021-05-28.csv
procesar Data/USA/dia_2021-06-01.csv
procesar Data/USA/dia_2021-06-08.csv
procesar Data/USA/dia_2021-06-11.csv
procesar Data/USA/dia_2021-06-15.csv
procesar Data/USA/dia_2021-06-29.csv
procesar Data/USA/dia_2022-04-01.csv
procesar Data/USA/dia_2022-04-02.csv
procesar Data/USA/dia_2022-04-03.csv
procesar Data/USA/dia_2022-04-04.csv
procesar Data/USA/dia_2022-04-05.csv
procesar Data/USA/dia_2022-04-06.csv
procesar Data/USA/dia_2022-04-07.csv
procesar Data/USA/dia_2022-04-08.csv
procesar Data/USA/dia_2022-04-09.csv
procesar Data/USA/dia_2022-04-10.csv
procesar Data/USA/dia_2022-04-11.csv
procesar Data/USA/dia_2022-04-12.csv
procesar Data/USA/dia_2022-04-13.csv
procesar Data/USA/dia_2022-04-14.csv
procesar Data/USA/dia_2022-04-15.csv
procesar Data/USA/dia_2022-04-16.csv
procesar Data/USA/dia_2022-04-17.csv
procesar Data/USA/dia_2022-04-18.csv
procesar Data/USA/dia_2022-04-19.csv
procesar Data/USA/dia_2022-04-20.csv
procesar Data/USA/dia_2022-04-21.csv
procesar Data/USA/dia_2022-04-22.csv
procesar Data/USA/dia_2022-04-23.csv
procesar Data/USA/dia_2022-04-24.csv
procesar Data/USA/dia_2022-04-25.csv
procesar Data/USA/dia_2022-04-26.csv
procesar Data/USA/dia_2022-04-27.csv
procesar Data/USA/dia_2022-04-28.csv
procesar Data/USA/dia_2022-04-30.csv
echo "Listo: 105 días de USA"
