FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir paho-mqtt
COPY fog_sim.py .
CMD ["python", "-u", "fog_sim.py"]
