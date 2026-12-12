#!/bin/bash
# Procesa los 7 días de India en orden de fecha. Antes: imagen Modelo_india cargada en la Lambda
# y los archivos en s3://modelo-fv-randomfores-barrios/Data/India/
# Uso: CLAVE=tu_clave bash curl_india.sh   (sin CLAVE si la Lambda no tiene CLAVE_INFERENCIA)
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

procesar Data/India/dia_2020-06-11.csv
procesar Data/India/dia_2020-06-12.csv
procesar Data/India/dia_2020-06-13.csv
procesar Data/India/dia_2020-06-14.csv
procesar Data/India/dia_2020-06-15.csv
procesar Data/India/dia_2020-06-16.csv
procesar Data/India/dia_2020-06-17.csv
echo "Listo: 7 días de India"
