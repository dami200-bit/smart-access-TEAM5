FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir --retries 10 --timeout 120 paho-mqtt requests numpy
RUN pip install --no-cache-dir --retries 10 --timeout 120 onnxruntime
COPY inference_visage.py inference_visage_v2.py fog_sim.py ./
ENV FOG_MODELS_DIR=/data/modeles
CMD ["python", "-u", "fog_sim.py"]