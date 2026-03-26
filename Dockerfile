FROM python:3.12

# чтобы  не было .pyc -> меньше места
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY src/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r /app/requirements.txt

COPY . /app

EXPOSE 80

CMD ["uvicorn", "main:app", "--app-dir", "src", "--host=0.0.0.0", "--port=80"]