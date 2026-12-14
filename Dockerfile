# Obraz interfejsu HTTP modułu reguł (lab. 7–8). Ten sam reguly.py co w Lambdzie przetwarzającej.
FROM python:3.12-slim
WORKDIR /app
COPY lambda/worker/reguly.py app/serwer.py ./
ARG GIT_SHA=local
ENV GIT_SHA=$GIT_SHA PYTHONUNBUFFERED=1
USER nobody
EXPOSE 8080
CMD ["python", "serwer.py"]
