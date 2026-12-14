FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV LOTSE_DB=/daten/lotse.db LOTSE_REGELN=/daten/regeln.yaml
VOLUME /daten
EXPOSE 8000
CMD ["python", "-m", "lotse", "web", "--host", "0.0.0.0", "--port", "8000"]
