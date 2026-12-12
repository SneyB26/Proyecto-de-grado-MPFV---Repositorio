# Imagen de la Lambda del monitoreo fotovoltaico. El mismo Dockerfile construye las tres
# imágenes; solo cambia el paquete del modelo que se copia (argumento PAQUETE).
FROM public.ecr.aws/lambda/python:3.13

COPY requirements.txt ${LAMBDA_TASK_ROOT}
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt --target "${LAMBDA_TASK_ROOT}"

COPY lambda_function.py ${LAMBDA_TASK_ROOT}

# El paquete se copia siempre con el nombre que espera la función: /var/task/modelo_fv.pkl
ARG PAQUETE=modelo_final_fv__local__.pkl
COPY ${PAQUETE} ${LAMBDA_TASK_ROOT}/modelo_fv.pkl

CMD ["lambda_function.lambda_handler"]
