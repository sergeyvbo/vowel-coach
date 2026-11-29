# Vowel Coach server image (used by the Hugging Face Space; also runs anywhere with Docker:
#   docker build -t vowel-coach . && docker run -p 7860:7860 vowel-coach   -> http://localhost:7860)
FROM python:3.12-slim

# Spaces run the container as user 1000
RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    HF_HOME=/home/user/hf-cache \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=2
WORKDIR /home/user/app

COPY requirements.txt .
# CPU-only torch: ~200 MB instead of ~2.5 GB of CUDA libraries
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements.txt

USER user
# bake the speech model (~360 MB) into the image so a cold start doesn't download it
RUN python -c "from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor as P; \
m='facebook/wav2vec2-base-960h'; P.from_pretrained(m); Wav2Vec2ForCTC.from_pretrained(m)"

COPY --chown=user app app
COPY --chown=user static static

EXPOSE 7860
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
