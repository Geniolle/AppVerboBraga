FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# IA de semelhança do Adam (multilingual-e5-small, MIT). Versão e conteúdo fixos; só usada com
# ADAM_SIMILARITY_MODEL_DIR definido. Depois do build não há acesso à internet.
ADD --checksum=sha256:dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88 https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx/model_qint8_avx512_vnni.onnx /opt/adam-model/model.onnx
ADD --checksum=sha256:0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39 https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx/tokenizer.json /opt/adam-model/tokenizer.json

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir pip==26.2 \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY . .

RUN python scripts/operations/download_face_models.py /app/ml_models
ENV ATTENDANCE_MODELS_DIR=/app/ml_models

EXPOSE 8000

CMD ["python", "-m", "appgenesis.start_web"]
